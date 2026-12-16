"""Album covers, release dates, genres and artist audience size from Deezer's
free public API (no key needed): https://developers.deezer.com/api

Deezer allows 50 requests per 5 seconds; we stay well under that.
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

from parse import norm

API = "https://api.deezer.com"
USER_AGENT = "MusicRadar/0.3 (+https://github.com/gregariouslocust/music-radar)"
PAUSE = 0.15


def _get(path: str, params: dict | None = None) -> dict:
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    for attempt in range(4):
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read())
        time.sleep(PAUSE)
        err = data.get("error") if isinstance(data, dict) else None
        if err and err.get("code") == 4:  # quota exceeded: wait and retry
            time.sleep(5)
            continue
        return data
    return {}


def _same(a: str, b: str) -> bool:
    a, b = norm(a), norm(b)
    return bool(a and b) and (a == b or a.startswith(b + " ") or b.startswith(a + " "))


def find_album(artist: str, title: str) -> dict | None:
    """Best Deezer match for artist + album, with details, or None."""
    queries = [f'artist:"{artist}" album:"{title}"', f"{artist} {title}"]
    for q in queries:
        data = _get("/search/album", {"q": q, "limit": 10})
        for hit in data.get("data", []):
            if _same(hit.get("artist", {}).get("name", ""), artist) and _same(hit.get("title", ""), title):
                return album_details(hit["id"])
    return None


def album_details(album_id: int) -> dict | None:
    alb = _get(f"/album/{album_id}")
    if not alb or alb.get("error"):
        return None
    artist = alb.get("artist") or {}
    fans = None
    if artist.get("id"):
        art = _get(f"/artist/{artist['id']}")
        fans = art.get("nb_fan")
    return {
        "deezer_id": alb.get("id"),
        "deezer_url": alb.get("link"),
        "cover": alb.get("cover_big") or alb.get("cover_medium"),
        "cover_small": alb.get("cover_medium"),
        "release_date": alb.get("release_date"),
        "record_type": alb.get("record_type"),
        "label": alb.get("label"),
        "genres": [g.get("name") for g in (alb.get("genres") or {}).get("data", []) if g.get("name")],
        "fans": fans,
    }
