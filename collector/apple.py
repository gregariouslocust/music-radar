"""Album covers and release dates from Apple's public iTunes Search API
(free, no key; about 20 requests a minute):
https://performance-partners.apple.com/search-api
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

from parse import norm

API = "https://itunes.apple.com/search"
USER_AGENT = "MusicRadar/0.3 (+https://github.com/gregariouslocust/music-radar)"


def _same(a: str, b: str) -> bool:
    a, b = norm(a), norm(b)
    return bool(a and b) and (a == b or a.startswith(b + " ") or b.startswith(a + " "))


def _clean_title(t: str) -> str:
    # Apple adds " - EP" / " - Single" to titles.
    for suffix in (" - EP", " - Single"):
        if t.endswith(suffix):
            return t[: -len(suffix)]
    return t


def find_album(artist: str, title: str) -> dict | None:
    url = API + "?" + urllib.parse.urlencode({"term": f"{artist} {title}", "entity": "album", "limit": 10, "media": "music"})
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read())
    time.sleep(3.1)
    for hit in data.get("results", []):
        name = hit.get("collectionName", "")
        if _same(hit.get("artistName", ""), artist) and _same(_clean_title(name), title):
            art = hit.get("artworkUrl100") or ""
            return {
                "cover": art.replace("100x100bb", "600x600bb") if art else None,
                "cover_small": art.replace("100x100bb", "300x300bb") if art else None,
                "release_date": (hit.get("releaseDate") or "")[:10] or None,
                "record_type": "single" if name.endswith(" - Single") else "ep" if name.endswith(" - EP") else "album",
                "apple_url": hit.get("collectionViewUrl"),
                "genres": [hit["primaryGenreName"]] if hit.get("primaryGenreName") else [],
            }
    return None
