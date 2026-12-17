"""Read a review's score and album from the structured data (schema.org
JSON-LD) that review pages publish for search engines. Only that metadata
is read; the review text itself is never stored."""
from __future__ import annotations

import html
import json
import re

from feeds import fetch

_LD = re.compile(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.I | re.S)


def _walk(node):
    if isinstance(node, list):
        for n in node:
            yield from _walk(n)
    elif isinstance(node, dict):
        yield node
        for key in ("@graph", "review", "mainEntity", "itemReviewed"):
            if key in node:
                yield from _walk(node[key])


def _types(node: dict) -> set[str]:
    t = node.get("@type", [])
    return {x.lower() for x in (t if isinstance(t, list) else [t]) if isinstance(x, str)}


def _name(value) -> str:
    if isinstance(value, list):
        return " & ".join(n for n in (_name(v) for v in value) if n)
    if isinstance(value, dict):
        return html.unescape(str(value.get("name", ""))).strip()
    return html.unescape(str(value or "")).strip()


_ARIA = re.compile(r'aria-label="(?:Rated\s+)?(\d+(?:\.\d+)?)\s+(?:out of|/)\s+(\d+)(?:\s+stars?)?"', re.I)
_STAR_BLOCK = re.compile(r'class="[^"]*\b[\w-]*stars\b[^"]*"', re.I)
_STAR = re.compile(r'class="[^"]*\b[\w-]*star(--active|--half|--full|--empty)?\b', re.I)


def score_from_markup(page: str, pattern: str | None = None, scale: float = 10.0) -> tuple[float, str] | None:
    """Scores shown on the page rather than in structured data."""
    if pattern:
        m = re.search(pattern, page)
        if m:
            value = float(m.group(1))
            if 0 < value <= scale:
                return round(value / scale * 100, 1), f"{m.group(1)}/{scale:g}"
    m = _ARIA.search(page)
    if m:
        value, best = float(m.group(1)), float(m.group(2))
        if 0 < best <= 100 and 0 <= value <= best:
            return round(value / best * 100, 1), f"{m.group(1)}/{m.group(2)}"
    m = _STAR_BLOCK.search(page)
    if m:
        window = page[m.end(): m.end() + 6000]
        stars = _STAR.findall(window)[:5]
        if len(stars) == 5 and any(stars):
            value = sum(1 for s in stars if s.lower() in ("--active", "--full")) + 0.5 * sum(1 for s in stars if s.lower() == "--half")
            return round(value / 5 * 100, 1), f"{value:g}/5"
    return None


_OG_IMAGE = re.compile(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', re.I)


def _image(page: str) -> str | None:
    """The album art the review page shows (schema.org image or og:image)."""
    for block in _LD.findall(page):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        for node in _walk(data):
            if "review" in _types(node):
                for key in ("thumbnailUrl", "image"):
                    v = node.get(key)
                    if isinstance(v, dict):
                        v = v.get("url")
                    if isinstance(v, list):
                        v = v[0] if v and isinstance(v[0], str) else None
                    if isinstance(v, str) and v.startswith("http"):
                        return v
    m = _OG_IMAGE.search(page)
    return html.unescape(m.group(1)) if m else None


def from_html(page: str, pattern: str | None = None, scale: float = 10.0) -> dict | None:
    """Return {score (0-100), raw, artist, title, image} or None."""
    out = _from_json_ld(page) or {}
    img = _image(page)
    if img:
        out["image"] = img
    if out.get("score") is None:
        found = score_from_markup(page, pattern, scale)
        if found:
            out["score"], out["raw"] = found
    if out.get("title") and not out.get("artist") and ": " in out["title"]:
        # Pitchfork names the item "Artist: Album".
        out["artist"], out["title"] = [x.strip() for x in out["title"].split(": ", 1)]
    return out if (out.get("score") is not None or out.get("artist") or out.get("image")) else None


def _from_json_ld(page: str) -> dict | None:
    for block in _LD.findall(page):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        for node in _walk(data):
            if "review" not in _types(node):
                continue
            out: dict = {}
            rating = node.get("reviewRating") or {}
            try:
                value = float(rating.get("ratingValue"))
                best = float(rating.get("bestRating") or (10 if value > 5 else 5))
                worst = float(rating.get("worstRating") or 0)
                if best > worst and worst <= value <= best:
                    out["score"] = round((value - worst) / (best - worst) * 100, 1)
                    out["raw"] = f"{rating.get('ratingValue')}/{rating.get('bestRating') or int(best)}"
            except (TypeError, ValueError, AttributeError):
                pass
            item = node.get("itemReviewed") or {}
            if isinstance(item, list):
                item = item[0] if item else {}
            if isinstance(item, dict):
                out["title"] = _name(item)
                out["artist"] = _name(item.get("byArtist") or item.get("author") or "")
            if out.get("score") is not None or out.get("artist") or out.get("title"):
                return out
    return None


def read(url: str, pattern: str | None = None, scale: float = 10.0) -> dict | None:
    return from_html(fetch(url, "text/html").decode("utf-8", "replace"), pattern, scale)
