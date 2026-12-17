"""Short album descriptions from Wikipedia's public API (text is CC BY-SA;
we show it with a link back to the article)."""
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request

from parse import norm

API = "https://en.wikipedia.org/w/api.php"
SUMMARY = "https://en.wikipedia.org/api/rest_v1/page/summary/"
USER_AGENT = "MusicRadar/0.4 (https://github.com/gregariouslocust/music-radar)"


def _get(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read())


def short(text: str, limit: int = 280) -> str:
    """First sentence or two, cut at a sentence end under the limit."""
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[: end + 1] if end > 60 else cut.rsplit(" ", 1)[0] + "…"


def album_summary(artist: str, title: str) -> dict | None:
    """{description, url} for the album's Wikipedia article, or None."""
    q = f'"{title}" {artist} album'
    data = _get(API + "?" + urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": q, "srlimit": 5, "format": "json"}))
    time.sleep(0.5)
    a, t = norm(artist), norm(title)
    for hit in data.get("query", {}).get("search", []):
        page = hit.get("title", "")
        if t not in norm(page):
            continue
        summ = _get(SUMMARY + urllib.parse.quote(page.replace(" ", "_")))
        time.sleep(0.5)
        extract = summ.get("extract") or ""
        low = norm(extract)
        if summ.get("type") == "disambiguation" or not extract:
            continue
        if a in low and re.search(r"\b(album|ep|mixtape|record)\b", low):
            return {"description": short(extract), "url": summ.get("content_urls", {}).get("desktop", {}).get("page")}
    return None
