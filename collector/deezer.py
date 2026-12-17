"""Album covers, release dates, genres and artist audience size from Deezer's
free public API (no key needed): https://developers.deezer.com/api

Deezer allows 50 requests per 5 seconds; we stay well under that.
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

from parse import artist_match, norm, title_match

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


def find_album(artist: str, title: str, album_id: int | None = None) -> dict | None:
    """Best Deezer match for artist + album, with details, or None."""
    if album_id:
        return album_details(album_id)
    queries = [f'artist:"{artist}" album:"{title}"', f"{artist} {title}"]
    for q in queries:
        data = _get("/search/album", {"q": q, "limit": 10})
        for hit in data.get("data", []):
            if artist_match(hit.get("artist", {}).get("name", ""), artist) and title_match(hit.get("title", ""), title):
                return album_details(hit["id"])
    # Fall back to the artist's own album list and match the title loosely.
    data = _get("/search/artist", {"q": artist, "limit": 3})
    for art in data.get("data", []):
        if not artist_match(art.get("name", ""), artist):
            continue
        albums = _get(f"/artist/{art['id']}/albums", {"limit": 100})
        for alb in albums.get("data", []):
            if title_match(alb.get("title", ""), title):
                return album_details(alb["id"])
        break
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


# Deezer's editorial "new releases" lists, one per genre.
GENRES = {0: None, 132: "Pop", 116: "Hip-Hop", 152: "Rock", 113: "Electronic", 106: "Electronic",
          165: "R&B / Soul", 85: "Rock", 466: "Country / Folk", 144: "Global / Afro", 129: "Jazz",
          84: "Country / Folk", 98: "Classical", 197: "Latin", 464: "Metal", 169: "R&B / Soul",
          2: "Global / Afro", 153: "Country / Folk"}


def editorial_releases(limit: int = 100) -> list[dict]:
    out, seen = [], set()
    for gid, hint in GENRES.items():
        try:
            data = _get(f"/editorial/{gid}/releases", {"limit": limit})
        except Exception:
            continue
        for a in data.get("data", []):
            if a.get("id") in seen or not a.get("artist"):
                continue
            seen.add(a["id"])
            out.append({
                "artist": a["artist"].get("name", ""),
                "title": a.get("title", ""),
                "date": a.get("release_date"),
                "type": {"ep": "EP", "single": "Single"}.get(a.get("record_type"), "Album"),
                "deezer_id": a["id"],
                "deezer_url": a.get("link"),
                "cover": a.get("cover_big") or a.get("cover_medium"),
                "genre_hint": hint,
            })
    return out
