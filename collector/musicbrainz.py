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
USER_AGENT = "MusicRadar/0.2 ( https://github.com/gregariouslocust/music-radar )"
SKIP_SECONDARY = {"compilation", "dj-mix", "live", "remix", "demo", "spokenword", "audiobook", "interview"}


def _get(params: dict, tries: int = 4) -> dict:
    url = API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            # 503 means "slow down" at MusicBrainz: wait and try again.
            if exc.code != 503 or attempt == tries - 1:
                raise
            time.sleep(3 * (attempt + 1))
    return {}


def recent_release_groups(days_back: int = 3, max_pages: int = 8, types: list[str] | None = None, today: date | None = None) -> list[dict]:
    today = today or date.today()
    start = today - timedelta(days=days_back)
    types = types or ["album", "ep"]
    type_q = " OR ".join(f"primarytype:{t}" for t in types)
    query = f"firstreleasedate:[{start.isoformat()} TO {today.isoformat()}] AND ({type_q})"

    out: list[dict] = []
    for page in range(max_pages):
        data = _get({"query": query, "fmt": "json", "limit": 100, "offset": page * 100})
        groups = data.get("release-groups", [])
        out.extend(to_release(g) for g in groups)
        if len(groups) < 100:
            break
        time.sleep(1.1)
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
