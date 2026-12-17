"""Name normalisation and matching shared by every part of the collector."""
from __future__ import annotations

import re
import unicodedata

_ROMAN = {"i": "1", "ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10"}
_FILLER = {"deluxe", "edition", "remastered", "remaster", "expanded", "version", "anniversary", "the", "a", "ep", "lp", "single"}
_EDITION = re.compile(r"\s*[\(\[][^\)\]]*\b(?:deluxe|edition|remaster|remastered|expanded|anniversary|version|bonus)\b[^\)\]]*[\)\]]", re.I)


def norm(text: str) -> str:
    """Lowercase, strip accents and punctuation so names compare across sites."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = text.replace("&", " and ").replace("$", "s")
    text = re.sub(r"\(.*?\)|\[.*?\]", " ", text)
    text = re.sub(r"[’'`]", "", text)
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    text = re.sub(r"^the\s+", "", text.strip())
    text = re.sub(r"\s+", " ", text).strip()
    # "d c" -> "dc", "r e m" -> "rem": initials written with dots or spaces
    return re.sub(r"\b(?:[a-z0-9] )+[a-z0-9]\b", lambda m: m.group(0).replace(" ", ""), text)


def clean_title(title: str) -> str:
    """Drop store suffixes like ' - EP', ' - Single' and '(Deluxe Edition)'."""
    t = re.sub(r"\s+-\s+(?:EP|Single)$", "", (title or "").strip())
    return _EDITION.sub("", t).strip()


def key(artist: str, title: str) -> str:
    return f"{norm(artist)}::{' '.join(_tokens(title))}"


def _tokens(text: str) -> list[str]:
    return [_ROMAN.get(w, w) for w in norm(text).split() if w not in _FILLER]


def title_match(a: str, b: str) -> bool:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return norm(a) == norm(b) and bool(norm(a))
    if ta == tb:
        return True
    sa, sb = set(ta), set(tb)
    small, big = (sa, sb) if len(sa) <= len(sb) else (sb, sa)
    if len(small) >= 2 and small <= big and len(big) - len(small) <= 2:
        return True
    return len(sa & sb) / len(sa | sb) >= 0.8


def artist_match(a: str, b: str) -> bool:
    a, b = norm(a), norm(b)
    if not a or not b:
        return False
    if a == b:
        return True
    # "Artist & Guest" vs "Artist", "Artist feat. X" vs "Artist"
    pa, pb = f" {a} ", f" {b} "
    return (pb.startswith(pa) or pa.startswith(pb)) and min(len(a), len(b)) >= 3


def contains(text_norm: str, phrase: str) -> bool:
    p = norm(phrase)
    return bool(p) and f" {p} " in f" {text_norm} "


_SCORE_PATTERNS = [
    (re.compile(r"(?<![\d.])(\d{1,2}(?:\.\d)?)\s*(?:/|out of)\s*10\b", re.I), 10.0),
    (re.compile(r"(?<![\d.])([0-5](?:\.\d)?)\s*(?:/|out of)\s*5\b(?!\d)", re.I), 5.0),
    (re.compile(r"(?<![\d.])(\d{1,3})\s*(?:/|out of)\s*100\b", re.I), 100.0),
]
_STARS = re.compile(r"([★✭⭐]{1,5})(½)?")


def score_in_text(*texts: str) -> tuple[float, str] | None:
    """A review score written in text ('8/10', '4 out of 5', '★★★★'), as 0-100."""
    for text in texts:
        if not text:
            continue
        for pattern, scale in _SCORE_PATTERNS:
            m = pattern.search(text)
            if m:
                value = float(m.group(1))
                if 0 < value <= scale:
                    return round(value / scale * 100, 1), m.group(0).strip()
        m = _STARS.search(text)
        if m:
            stars = len(m.group(1)) + (0.5 if m.group(2) else 0)
            return round(stars / 5 * 100, 1), m.group(0)
    return None


def first_sentences(text: str, limit: int = 220) -> str:
    text = re.sub(r"\s+", " ", text or "").strip().lstrip("\"'“” ")
    text = re.sub(r"\s*(?:The post .*? appeared first on .*|Continue reading.*|Read more.*|\[…\]|\[\.\.\.\])$", "", text).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[: end + 1] if end > 60 else cut.rsplit(" ", 1)[0] + "…"
