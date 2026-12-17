"""HTTP helpers: one polite client for every source (User-Agent, per-host pacing, retries)."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = "MusicRadar/1.0 (+https://github.com/gregariouslocust/music-radar)"
# Minimum seconds between requests to one host, from each service's published limits.
PACE = {
    "musicbrainz.org": 1.1,
    "itunes.apple.com": 3.1,
    "api.deezer.com": 0.12,
    "ws.audioscrobbler.com": 0.25,
    "en.wikipedia.org": 0.2,
}
DEFAULT_PACE = 0.5
_last: dict[str, float] = {}
calls: dict[str, int] = {}
failures: dict[str, int] = {}


class Blocked(Exception):
    """A host refused us (403/429) often enough that we stop asking it this run."""


_blocked: set[str] = set()
HARD_DEADLINE: float | None = None  # monotonic time after which no request is made at all


class OutOfTime(Exception):
    pass


def get(url: str, accept: str = "*/*", tries: int = 3, timeout: int = 25) -> bytes:
    host = urllib.parse.urlsplit(url).hostname or ""
    if host in _blocked:
        raise Blocked(host)
    if HARD_DEADLINE and time.monotonic() > HARD_DEADLINE:
        raise OutOfTime(host)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    for attempt in range(tries):
        wait = PACE.get(host, DEFAULT_PACE) - (time.monotonic() - _last.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        _last[host] = time.monotonic()
        calls[host] = calls.get(host, 0) + 1
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 503) and attempt < tries - 1:
                time.sleep(5 * (attempt + 1))
                continue
            failures[host] = failures.get(host, 0) + 1
            if exc.code in (403, 429) and failures[host] >= 5:
                _blocked.add(host)
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == tries - 1:
                failures[host] = failures.get(host, 0) + 1
                raise
            time.sleep(3 * (attempt + 1))
    raise RuntimeError("unreachable")


def get_json(url: str, params: dict | None = None, **kw) -> dict:
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    return json.loads(get(url, "application/json", **kw))


def get_text(url: str, **kw) -> str:
    return get(url, "text/html,application/xhtml+xml", **kw).decode("utf-8", "replace")
