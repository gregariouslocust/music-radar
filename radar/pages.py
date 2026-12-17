"""What a review page says about itself for search engines and link previews:
schema.org JSON-LD, the og:title and the rating. Nothing else from the page is kept."""
from __future__ import annotations

import html
import json
import re

_LD = re.compile(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.I | re.S)
_META = re.compile(r'<meta\b[^>]*>', re.I)
_ATTR = re.compile(r'([\w:-]+)\s*=\s*(["\'])(.*?)\2', re.S)
_STAR_BLOCK = re.compile(r'class="[^"]*\b[\w-]*stars?\b[^"]*"', re.I)
_STAR = re.compile(r'class="[^"]*\b[\w-]*star(--active|--half|--full|--empty|-full|-half|-empty|-filled)?\b', re.I)
_STARS_TEXT = re.compile(r'(?<![\d.])([0-5](?:\.5)?)\s*(?:/|out of)\s*5\s*stars?', re.I)
_ARIA = re.compile(r'aria-label="(?:Rated\s+)?(\d+(?:\.\d+)?)\s+(?:out of|/)\s+(\d+)(?:\s+stars?)?"', re.I)


def _walk(node):
    if isinstance(node, list):
        for n in node:
            yield from _walk(n)
    elif isinstance(node, dict):
        yield node
        for k in ("@graph", "review", "mainEntity", "itemReviewed"):
            if k in node:
                yield from _walk(node[k])


def _types(node: dict) -> set[str]:
    t = node.get("@type", [])
    return {x.lower() for x in (t if isinstance(t, list) else [t]) if isinstance(x, str)}


def _name(v) -> str:
    if isinstance(v, list):
        return " & ".join(n for n in (_name(x) for x in v) if n)
    if isinstance(v, dict):
        return html.unescape(str(v.get("name", ""))).strip()
    return html.unescape(str(v or "")).strip()


def read(page: str, score_pattern: str | None = None, score_scale: float = 10) -> dict:
    out: dict = {"meta": {}}
    for tag in _META.findall(page):
        attrs = {k.lower(): html.unescape(v) for k, _, v in _ATTR.findall(tag)}
        key = attrs.get("property") or attrs.get("name")
        if key and "content" in attrs and key.lower() in ("og:title", "og:type", "article:section", "description", "og:description"):
            out["meta"].setdefault(key.lower(), attrs["content"].strip())
    for block in _LD.findall(page):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        for node in _walk(data):
            types = _types(node)
            if "review" in types or "reviewnewsarticle" in types:
                rating = node.get("reviewRating") or {}
                try:
                    value = float(rating.get("ratingValue"))
                    best = float(rating.get("bestRating") or (10 if value > 5 else 5))
                    worst = float(rating.get("worstRating") or 0)
                    if best > worst and worst <= value <= best and "score" not in out:
                        out["score"] = round((value - worst) / (best - worst) * 100, 1)
                        out["raw"] = f"{rating.get('ratingValue')}/{rating.get('bestRating') or int(best)}"
                except (TypeError, ValueError, AttributeError):
                    pass
                item = node.get("itemReviewed") or {}
                if isinstance(item, list):
                    item = item[0] if item else {}
                if isinstance(item, dict) and item.get("name") and "ld_title" not in out:
                    out["ld_title"] = _name(item)
                    out["ld_artist"] = _name(item.get("byArtist") or item.get("author") or "")
                    out["ld_type"] = " ".join(sorted(_types(item)))
            if "keywords" in node and "keywords" not in out:
                kw = node["keywords"]
                out["keywords"] = kw if isinstance(kw, list) else [k.strip() for k in str(kw).split(",")]
    if "score" not in out and score_pattern:
        m = re.search(score_pattern, page)
        if m:
            value = float(m.group(1))
            if 0 < value <= score_scale:
                out["score"], out["raw"] = round(value / score_scale * 100, 1), f"{m.group(1)}/{score_scale:g}"
    if "score" not in out:
        m = _ARIA.search(page)
        if m:
            value, best = float(m.group(1)), float(m.group(2))
            if 0 < best <= 100 and 0 <= value <= best:
                out["score"], out["raw"] = round(value / best * 100, 1), f"{m.group(1)}/{m.group(2)}"
    if "score" not in out:
        m = _STARS_TEXT.search(page)
        if m and 0 < float(m.group(1)) <= 5:
            out["score"], out["raw"] = round(float(m.group(1)) / 5 * 100, 1), f"{m.group(1)}/5"
    if "score" not in out:
        m = _STAR_BLOCK.search(page)
        if m:
            stars = _STAR.findall(page[m.end(): m.end() + 6000])[:5]
            if len(stars) == 5 and any(stars):
                full = sum(1 for s in stars if s.lower() in ("--active", "--full", "-full", "-filled"))
                half = sum(1 for s in stars if "half" in s.lower())
                v = full + 0.5 * half
                if v > 0:
                    out["score"], out["raw"] = round(v / 5 * 100, 1), f"{v:g}/5"
    return out
