"""Recent releases from the MusicBrainz search API (free, no key needed).

MusicBrainz asks clients to send a descriptive User-Agent and make at most
one request per second: https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta

API = "https://musicbrainz.org/ws/2/release-group/"
ARTIST_API = "https://musicbrainz.org/ws/2/artist/"
USER_AGENT = "MusicRadar/0.2 ( https://github.com/gregariouslocust/music-radar )"
SKIP_SECONDARY = {"compilation", "dj-mix", "live", "remix", "demo", "spokenword", "audiobook", "interview"}


def _get(params: dict, tries: int = 8, api: str = API) -> dict:
    url = api + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            # 503 means "slow down" at MusicBrainz: wait and try again.
            if exc.code != 503 or attempt == tries - 1:
                raise
            time.sleep(5 + 5 * attempt)
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            if attempt == tries - 1:
                raise
            time.sleep(5 + 5 * attempt)
    return {}


def recent_release_groups(days_back: int = 3, max_pages: int = 8, types: list[str] | None = None, today: date | None = None) -> list[dict]:
    """One small search per day: MusicBrainz often answers a wide date-range
    search with 503 "busy", but single-day searches get through."""
    today = today or date.today()
    types = types or ["album", "ep"]
    type_q = " OR ".join(f"primarytype:{t}" for t in types)
    pages = max(1, min(max_pages, 5))  # the search API stops at 500 results
    out: list[dict] = []
    failed: list[str] = []
    for back in range(days_back + 1):
        day = (today - timedelta(days=back)).isoformat()
        for page in range(pages):
            try:
                data = _get({"query": f'firstreleasedate:"{day}" AND ({type_q})', "fmt": "json", "limit": 100, "offset": page * 100})
            except Exception:
                failed.append(day)  # one busy day shouldn't lose the others
                break
            groups = data.get("release-groups", [])
            # The search also matches releases dated only by year: keep exact days.
            out.extend(to_release(g) for g in groups if g.get("first-release-date") == day)
            time.sleep(2)
            if len(groups) < 100:
                break
    recent_release_groups.failed_days = failed
    return [r for r in out if r]


def to_release(group: dict) -> dict | None:
    secondary = {s.lower() for s in group.get("secondary-types", [])}
    if secondary & SKIP_SECONDARY:
        return None
    credits = group.get("artist-credit", [])
    artist = "".join((c.get("name") or c.get("artist", {}).get("name", "")) + c.get("joinphrase", "") for c in credits).strip()
    title = (group.get("title") or "").strip()
    if not artist or not title or artist.lower() in {"various artists", "[unknown]"}:
        return None
    tags = [t["name"] for t in sorted(group.get("tags", []), key=lambda t: -t.get("count", 0))]
    return {
        "artist": artist,
        "title": title,
        "type": (group.get("primary-type") or "Album"),
        "date": group.get("first-release-date") or None,
        "tags": tags,
        "musicbrainz_id": group.get("id"),
    }


def artist_tags(name: str) -> list[str]:
    """Genre tags for an artist, best match only, most-voted first."""
    safe = name.replace('"', " ")
    data = _get({"query": f'artist:"{safe}"', "fmt": "json", "limit": 1}, api=ARTIST_API)
    artists = data.get("artists", [])
    if not artists or int(artists[0].get("score", 0)) < 90:
        return []
    tags = sorted(artists[0].get("tags", []), key=lambda t: -t.get("count", 0))
    return [t["name"] for t in tags if t.get("count", 0) >= 0][:10]


def find_release_group(artist: str, title: str) -> dict | None:
    """Exact-ish lookup of one album by artist and title."""
    a, t = artist.replace('"', " "), title.replace('"', " ")
    data = _get({"query": f'releasegroup:"{t}" AND artist:"{a}"', "fmt": "json", "limit": 5})
    from parse import norm
    for g in data.get("release-groups", []):
        rel = to_release(g)
        if rel and norm(rel["title"]) == norm(title) and norm(artist) in norm(rel["artist"]):
            return rel
    return None
