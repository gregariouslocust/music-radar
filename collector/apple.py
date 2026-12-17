"""Album covers and release dates from Apple's public iTunes Search API
(free, no key; about 20 requests a minute):
https://performance-partners.apple.com/search-api
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

from parse import artist_match, title_match

API = "https://itunes.apple.com/search"
USER_AGENT = "MusicRadar/0.3 (+https://github.com/gregariouslocust/music-radar)"


def _clean_title(t: str) -> str:
    # Apple adds " - EP" / " - Single" to titles.
    for suffix in (" - EP", " - Single"):
        if t.endswith(suffix):
            return t[: -len(suffix)]
    return t


def _search(params: dict) -> list[dict]:
    url = API + "?" + urllib.parse.urlencode({**params, "entity": "album", "media": "music"})
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read())
    time.sleep(3.1)
    return data.get("results", [])


def find_album(artist: str, title: str) -> dict | None:
    # Artist + title first; if that misses, list the artist's albums and match the title loosely.
    for params in ({"term": f"{artist} {title}", "limit": 10}, {"term": artist, "attribute": "artistTerm", "limit": 200}):
        for hit in _search(params):
            name = hit.get("collectionName", "")
            if artist_match(hit.get("artistName", ""), artist) and title_match(_clean_title(name), title):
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


def pair_from_slug(slug_words: str) -> tuple[str, str] | None:
    """Find (artist, album) for a review URL slug like 'fontaines-dc-romance-review':
    search Apple for the words and keep the album whose artist + title spell the slug."""
    from parse import norm
    target = norm(slug_words)
    if len(target) < 4:
        return None
    for hit in _search({"term": slug_words, "limit": 15}):
        artist, title = hit.get("artistName", ""), _clean_title(hit.get("collectionName", ""))
        combo = norm(f"{artist} {title}")
        a, t = norm(artist), norm(title)
        padded = f" {target} "
        if combo and a and t and (combo == target or (f" {a} " in padded and f" {t} " in padded)):
            return artist, title
    return None
