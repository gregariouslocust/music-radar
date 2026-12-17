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


# ---- album names in blog headlines -------------------------------------

_Q = "[\"'\u2018\u201c]"
_QE = "[\"'\u2019\u201d]"
_KIND = r"(?:new\s+|debut\s+|sophomore\s+|first\s+|second\s+|third\s+|fourth\s+|fifth\s+|surprise\s+|upcoming\s+|forthcoming\s+|solo\s+|live\s+)*(?:album|lp|ep|record|mixtape)"
_ANNOUNCE = re.compile(
    rf"^(?P<artist>.+?)\s+(?:announces?|shares?|releases?|drops?|unveils?|details?|reveals?|streams?|returns with|readies|preps)\s+"
    rf"(?:(?:their|her|his|the|a)\s+)?{_KIND}\s*[,:]?\s*(?:{_Q}(?P<q>[^\"\u201d\u2019]{{1,80}}?){_QE}|(?P<bare>[A-Z0-9][^:,\u2013\u2014-]{{0,60}}?)(?=\s*(?:[:,\u2013\u2014-]|$)))",
    re.I,
)
_ANNOUNCE_QUOTED_FIRST = re.compile(
    rf"^(?P<artist>.+?)\s+(?:announces?|shares?|releases?|drops?|unveils?)\s+{_Q}(?P<q>[^\"\u201d\u2019]{{1,80}}?){_QE},?\s+(?:(?:their|her|his|a|the)\s+)?{_KIND}",
    re.I,
)
_FROM_ALBUM = re.compile(
    rf"from\s+(?:(?:their|her|his|the)\s+)?{_KIND}\s+(?:{_Q}(?P<q>[^\"\u201d\u2019]{{1,80}}?){_QE}"
    rf"|(?P<bare>[A-Z0-9][^,:;()\u2013\u2014]{{0,50}}?)(?=\s*(?:[,:;(\u2013\u2014-]|\s+(?:out|due|via|on|is)\b|$)))",
    re.I)
_LABELLED = re.compile(
    rf"^(?:album of the (?:day|week)|premature evaluation|best new (?:album|music)|full album stream|album stream)\s*:\s*(?P<artist>[^,\u201c\"\u2018]+?),?\s+{_Q}?(?P<q>[^\"\u201d\u2019]{{1,80}}?){_QE}?\s*$",
    re.I,
)
_NOT_AN_ARTIST = re.compile(r"\b(best|top|albums of|songs of|of the year|year in|in review|interview|podcast|tour|festival|photos?|video|mix|playlist|q&a)\b", re.I)


def release_from_headline(title: str) -> tuple[str, str, str] | None:
    """Find (artist, album, kind) in a news headline. kind is 'named' when the
    headline says it is an album/EP, or 'dash' for a bare 'Artist – Title'
    (which may be a single: we only keep it if Deezer says it's an album/EP)."""
    t = re.sub(r"\s+", " ", (title or "").strip())
    t = re.sub(r"^(?:listen to|stream|hear|watch|new)\s+", "", t, flags=re.I)
    for rx in (_LABELLED, _ANNOUNCE_QUOTED_FIRST, _ANNOUNCE):
        m = rx.search(t)
        if m:
            artist = _clean(m.group("artist"))
            bare = m.groupdict().get("bare")
            if bare and (not bare[0].isupper() and not bare[0].isdigit() or re.match(r"(?:share|hear|stream|unleash|watch|listen|in|with|and|plus)\b", bare, re.I)):
                continue
            album = _clean(m.groupdict().get("q") or bare or "")
            artist = re.sub(r"(?:\u2019s|'s)$", "", artist).strip()
            if artist and album and not _NOT_AN_ARTIST.search(artist) and len(artist.split()) <= 6:
                return artist, album, "named"
    m = _FROM_ALBUM.search(t)
    if m and m.group("bare") and not (m.group("bare")[0].isupper() or m.group("bare")[0].isdigit()):
        m = None
    if m:
        head = _HEADLINE_VERBS.split(t[: m.start()])[0]
        head = re.split(r"\s+(?:announces?|shares?|releases?|drops?|unveils?|turns?|shares)\b", head, flags=re.I)[0]
        artist, album = _clean(head), _clean(m.group("q") or m.group("bare") or "")
        if artist and album and not _NOT_AN_ARTIST.search(artist) and len(artist.split()) <= 6:
            return artist, album, "named"
    if _NOT_AN_ARTIST.search(t) or ":" in t.split(" \u2013 ")[0]:
        return None
    parts = re.split(r"\s+[\u2013\u2014-]\s+", t, maxsplit=1)
    # 'Artist – "Title"' in quotes is a song in blog style; albums go unquoted.
    if len(parts) == 2 and not re.match(rf"\s*{_Q}", parts[1]):
        artist, album = _clean(parts[0]), _clean(parts[1])
        if "/" in album or album.lower().startswith(("live", "video")):
            return None
        if artist and album and len(artist.split()) <= 6 and len(album) <= 80 and not artist.lower().startswith("various"):
            return artist, album, "dash"
    return None


_ROMAN = {"i": "1", "ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10"}
_FILLER = {"deluxe", "edition", "remastered", "remaster", "expanded", "version", "anniversary", "the", "a", "ep", "lp", "single"}


def _tokens(text: str) -> list[str]:
    text = norm(text.replace("$", "s"))
    return [_ROMAN.get(w, w) for w in text.split() if w not in _FILLER]


def title_match(a: str, b: str) -> bool:
    """Loose album-title match across catalogs ('VI' = '6', '$' = 's', extra
    words like 'Deluxe Edition' ignored)."""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return False
    if ta == tb:
        return True
    sa, sb = set(ta), set(tb)
    short, long_ = (sa, sb) if len(sa) <= len(sb) else (sb, sa)
    if len(short) >= 2 and short <= long_:
        return True
    return len(sa & sb) / len(sa | sb) >= 0.75


def artist_match(a: str, b: str) -> bool:
    a, b = norm(a.replace("$", "s")), norm(b.replace("$", "s"))
    return bool(a and b) and (a == b or a.startswith(b + " ") or b.startswith(a + " ") or f" {a} " in f" {b} ")


_SMALL = {"a", "an", "and", "as", "at", "but", "by", "for", "in", "of", "on", "or", "the", "to", "vs"}


def pair_from_slug(slug_words: str, headline: str) -> tuple[str, str] | None:
    """Split a review URL slug ('dominic fike how to quit smoking') into artist and
    album, using the headline to see where the artist's name ends."""
    words = slug_words.split()
    head = f" {norm(headline)} "
    cut = 0
    for i in range(1, len(words)):
        if f" {norm(' '.join(words[:i]))} " in head:
            cut = i
    if not cut or cut >= len(words):
        return None
    artist_norm = norm(" ".join(words[:cut]))
    # Keep the headline's own spelling of the artist when we can find it.
    artist = " ".join(words[:cut]).title()
    for m in re.finditer(r"[^\s]+(?:\s+[^\s]+){0,6}", headline):
        pass
    toks = headline.split()
    for i in range(len(toks)):
        for j in range(i + 1, min(len(toks), i + 8) + 1):
            if norm(" ".join(toks[i:j])) == artist_norm:
                artist = " ".join(toks[i:j]).rstrip(":,")
                break
        else:
            continue
        break
    rest = words[cut:]
    album = " ".join(w if i and w in _SMALL else w.capitalize() for i, w in enumerate(rest))
    return artist, album
