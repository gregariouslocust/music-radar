"""Short album descriptions and listener numbers.

- Wikipedia's public API (text is CC BY-SA; we link back to the article).
- Last.fm's API (free for non-commercial use; needs LASTFM_API_KEY): album listeners,
  the album wiki summary, and artist tags for genres.
"""
from __future__ import annotations

import os
import re
import urllib.parse

import net
from text import first_sentences, norm

WIKI_API = "https://en.wikipedia.org/w/api.php"
WIKI_SUMMARY = "https://en.wikipedia.org/api/rest_v1/page/summary/"
LASTFM = "https://ws.audioscrobbler.com/2.0/"


def wikipedia(artist: str, title: str) -> dict | None:
    data = net.get_json(WIKI_API, {"action": "query", "list": "search", "srsearch": f'"{title}" {artist} album',
                                   "srlimit": 5, "format": "json"})
    a, t = norm(artist), norm(title)
    for hit in data.get("query", {}).get("search", []):
        page = hit.get("title", "")
        if t not in norm(page):
            continue
        summ = net.get_json(WIKI_SUMMARY + urllib.parse.quote(page.replace(" ", "_")))
        extract = summ.get("extract") or ""
        low = norm(extract)
        if summ.get("type") == "disambiguation" or not extract:
            continue
        if a in low and re.search(r"\b(?:album|ep|mixtape|record|soundtrack)\b", low):
            return {"text": first_sentences(extract, 320), "source": "Wikipedia",
                    "url": summ.get("content_urls", {}).get("desktop", {}).get("page")}
    return None


def lastfm_key() -> str | None:
    return os.environ.get("LASTFM_API_KEY") or None


def _lastfm(method: str, **params) -> dict:
    return net.get_json(LASTFM, {"method": method, "api_key": lastfm_key(), "format": "json", "autocorrect": 1, **params})


def lastfm_album(artist: str, title: str) -> dict | None:
    if not lastfm_key():
        return None
    data = _lastfm("album.getinfo", artist=artist, album=title).get("album")
    if not data:
        return None
    out = {"listeners": int(data.get("listeners") or 0), "playcount": int(data.get("playcount") or 0),
           "url": data.get("url"), "tags": [t["name"] for t in (data.get("tags") or {}).get("tag", []) if isinstance(t, dict)]}
    wiki = re.sub(r"\s*<a href.*$", "", (data.get("wiki") or {}).get("summary") or "", flags=re.S).strip()
    if len(wiki) > 60:
        out["wiki"] = first_sentences(wiki, 320)
    return out


def lastfm_artist_tags(artist: str) -> list[str]:
    if not lastfm_key():
        return []
    data = _lastfm("artist.gettoptags", artist=artist)
    tags = (data.get("toptags") or {}).get("tag", [])
    return [t["name"] for t in tags if isinstance(t, dict) and int(t.get("count", 0)) >= 10][:8]
