"""Read artist, album and score out of review headlines and text."""
from __future__ import annotations

import re
import unicodedata

QUOTES = "\"'‘’“”«»"
_QUOTED = re.compile(r"(?<![A-Za-z0-9])[\"“‘«']([^\"”’»]{1,120}?)[\"”’»'](?=\s|$|[:,.!?\-–—])")
_REVIEW_WORDS = re.compile(r"\b(album|ep|lp|record)?\s*reviews?\b\s*[:\-–—|]?\s*", re.I)
_SEP = re.compile(r"\s+[–—-]\s+|\s*:\s+")
_TRAILING_JUNK = re.compile(r"\s*[\(\[](?:album|ep|lp|review|deluxe[^\)\]]*)[\)\]]\s*$", re.I)


def norm(text: str) -> str:
    """Lowercase, strip accents and punctuation so names compare across sites."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = text.replace("&", " and ")
    text = re.sub(r"\(.*?\)|\[.*?\]", " ", text)
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    text = re.sub(r"^the\s+", "", text.strip())
    return re.sub(r"\s+", " ", text).strip()


def release_key(artist: str, title: str) -> str:
    return f"{norm(artist)}::{norm(title)}"


def _clean(part: str) -> str:
    part = part.strip().strip(QUOTES).strip()
    part = _TRAILING_JUNK.sub("", part)
    return part.strip(" .,:;|").strip(QUOTES).strip()


# Words that end the artist name in headlines like "Willi Carlisle Says ... 'Album'".
_HEADLINE_VERBS = re.compile(
    r"\s+(?:says|drops|is|are|gets|returns|delivers|shares|makes|finds|goes|keeps|takes|turns|offers|"
    r"proves|plays|brings|embraces|explores|reaches|reinvents|channels|sounds|stays|steps|leans|"
    r"cuts|hits|aims|tries|lets|puts|gives|digs|looks|comes|faces|wrestles|wraps|blends|charts|"
    r"sound|revitalized|revisits|reckons|rediscovers|refines|shines|soars|struggles|tackles)\b.*$",
    re.I,
)


def split_headline(title: str) -> tuple[str, str] | None:
    """Guess (artist, album) from a review headline. Returns None when unsure."""
    if not title:
        return None
    t = title.strip()
    # Drop a leading "Album Review:" / "Review:" label and a trailing "review".
    t = re.sub(r"^(?:album|ep|lp|record)?\s*reviews?\s*[:\-–—|]\s*", "", t, flags=re.I)
    t = re.sub(r"\s*[\-–—|:,]?\s*(?:album|ep|lp)?\s*review\b.*$", "", t, flags=re.I)

    # "Artist's 'Album' Is a Triumph" / "Artist – 'Album'" / "Artist, 'Album'"
    m = _QUOTED.search(t)
    if m:
        album = _clean(m.group(1))
        before = t[: m.start()].strip()
        before = re.sub(r"[\s\u2013\u2014:,|-]+$", "", before)
        before = re.sub(r"(?:’s|'s)\s*$", "", before)
        before = re.sub(r"\b(?:on|with|returns?|delivers?|shares?|new album|album|ep)\s*$", "", before, flags=re.I)
        artist = _clean(re.split(r"\s+[–—-]\s+|:\s+|,\s*$", before)[0] if before else "")
        artist = _HEADLINE_VERBS.split(artist)[0].strip().rstrip(",").strip()
        if artist and album and len(artist.split()) <= 6:
            return artist, album
        # A quoted album with no clear artist in front: don't guess.
        return None

    # "Artist – Album" or "Artist: Album"
    parts = _SEP.split(t, maxsplit=1)
    if len(parts) == 2:
        artist, album = _clean(parts[0]), _clean(parts[1])
        # "Artist: An Indie-Pop Leading Light Gets Very Real" is a sentence, not an album.
        if _HEADLINE_VERBS.search(" " + album) and len(album.split()) >= 4:
            return None
        if artist and album and len(artist) <= 80 and len(album) <= 120:
            return artist, album
    return None


# ---- scores -------------------------------------------------------------

_SCORE_PATTERNS = [
    # 8.1/10, 8 out of 10
    (re.compile(r"(?<![\d.])(\d{1,2}(?:\.\d)?)\s*(?:/|out of)\s*10\b", re.I), 10.0),
    # 4/5, 3.5 out of 5
    (re.compile(r"(?<![\d.])([0-5](?:\.\d)?)\s*(?:/|out of)\s*5\b(?!\d)", re.I), 5.0),
    # 82/100
    (re.compile(r"(?<![\d.])(\d{1,3})\s*(?:/|out of)\s*100\b", re.I), 100.0),
    # Rating: 8.1 / Score: 7  (assume out of 10)
    (re.compile(r"\b(?:rating|score|verdict)\s*[:\-]\s*(\d{1,2}(?:\.\d)?)\b(?!\s*/)", re.I), 10.0),
]
_STARS = re.compile(r"([★✭⭐]{1,5})(½)?")


def extract_score(*texts: str) -> tuple[float, str] | None:
    """Find a review score and return it on a 0-100 scale with the raw text."""
    for text in texts:
        if not text:
            continue
        for pattern, scale in _SCORE_PATTERNS:
            m = pattern.search(text)
            if m:
                value = float(m.group(1))
                if 0 <= value <= scale:
                    return round(value / scale * 100, 1), m.group(0).strip()
        m = _STARS.search(text)
        if m:
            stars = len(m.group(1)) + (0.5 if m.group(2) else 0)
            return round(stars / 5 * 100, 1), m.group(0)
    return None


def mentions(text_norm: str, artist: str, title: str) -> bool:
    """Does an already-normalized text mention both the artist and the album?"""
    a, t = norm(artist), norm(title)
    if len(a) < 2 or len(t) < 2:
        return False
    padded = f" {text_norm} "
    return f" {a} " in padded and f" {t} " in padded
