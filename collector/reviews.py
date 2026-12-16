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


def from_html(page: str) -> dict | None:
    """Return {score (0-100), raw, artist, title} or None."""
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
            if out.get("score") is not None or out.get("artist"):
                return out
    return None


def read(url: str) -> dict | None:
    return from_html(fetch(url, "text/html").decode("utf-8", "replace"))
