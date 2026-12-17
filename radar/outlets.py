"""The outlets we read, and how to tell which album each review is about.

Every review has to name one album. We find it, in order of trust:
1. the page's own structured data (schema.org itemReviewed), or the outlet's fixed
   headline format ("Artist – Album", "Artist: Album review – ...", ...);
2. the review's web address, which nearly always spells "artist-album";
and then confirm the pair in Deezer or Apple Music. Posts that are not about one
album (round-ups, interviews, live reviews, lists) are dropped before any of that.
"""
from __future__ import annotations

import re
import urllib.parse

from text import norm

Q_OPEN = "[\"'\u2018\u201c]"
Q_CLOSE = "[\"'\u2019\u201d]"
DASH = r"\s+[\u2013\u2014-]\s+"

# Headline grammars. Each yields (artist, title). Applied to the feed title and og:title.
G_DASH = re.compile(rf"^(?P<a>.+?){DASH}{Q_OPEN}?(?P<t>.+?){Q_CLOSE}?$")
G_NME = re.compile(rf"^(?P<a>.+?){DASH}{Q_OPEN}(?P<t>.+?){Q_CLOSE}\s*(?:EP\s+|album\s+)?review\b", re.I)
G_COLON_REVIEW = re.compile(r"^(?P<a>[^:]{1,80}?):\s+(?P<t>.+?)\s+(?:album\s+|EP\s+)?review\b", re.I)
G_COLON = re.compile(r"^(?P<a>[^:]{1,80}?):\s+(?P<t>.+?)$")
G_COLONS = re.compile(r"^(?P<a>.+?)\s+::\s+(?P<t>.+)$")
G_QUOTED_AFTER = re.compile(rf"^(?P<a>[^\u201c\"]+?)\s+[\u201c\"](?P<t>.+?)[\u201d\"]\s*$")

# A headline that is about one album: anything else is skipped.
NOT_ONE_ALBUM = re.compile(
    r"\b(?:round-?ups?|roundtable|interview|in conversation|q\s?&\s?a|premiere|playlist|podcast|best (?:albums|songs|music|of)|"
    r"albums? of the (?:year|month|week|decade)|songs? of the|the year in|of 20\d\d$|we missed|five we|top \d+|\d+ best|"
    r"live review|concert|festival|tour (?:review|diary)|in photos|gig gallery|obituary|remembered|dies|dead at|announces?|"
    r"reissue roundup|box set|book review|film review|tv review|documentary|essay)\b", re.I)

REVIEW_OUTLETS = [
    # name, feed, how to name the album, url path a review must contain, score options
    {"name": "Pitchfork", "feed": "https://pitchfork.com/feed/feed-album-reviews/rss", "path": "/reviews/albums/",
     "grammar": ["og_colon"], "title_is_album": True, "score_pattern": r'"rating":\s*([0-9]+(?:\.[0-9])?)\b', "score_scale": 10, "weight": 1.5},
    {"name": "Pitchfork", "feed": "https://pitchfork.com/feed/reviews/best/albums/rss", "path": "/reviews/albums/", "badge": "Best New Music",
     "grammar": ["og_colon"], "title_is_album": True, "score_pattern": r'"rating":\s*([0-9]+(?:\.[0-9])?)\b', "score_scale": 10, "weight": 1.5},
    {"name": "The Guardian", "feed": "https://www.theguardian.com/music+tone/albumreview/rss", "path": "/music/",
     "grammar": ["colon_review"], "score_pattern": r'"starRating"\s*:\s*([1-5])\b', "score_scale": 5, "weight": 1.3},
    {"name": "Rolling Stone", "feed": "https://www.rollingstone.com/music/music-album-reviews/feed/", "path": "/music-album-reviews/",
     "grammar": ["quoted_plus_category"], "weight": 1.3, "pages": 2},
    {"name": "NME", "feed": "https://www.nme.com/reviews/album/feed", "path": "/reviews/album/", "grammar": ["nme"], "weight": 1.2},
    {"name": "Stereogum", "feed": "https://www.stereogum.com/category/album-of-the-week/feed/", "path": "/album-of-the-week",
     "grammar": ["prefix_category"], "prefix": r"^Album Of The Week:\s*", "badge": "Album of the Week", "weight": 1.2},
    {"name": "Stereogum", "feed": "https://www.stereogum.com/category/reviews/premature-evaluation/feed/", "path": "/premature-evaluation",
     "grammar": ["prefix_category"], "prefix": r"^Premature Evaluation:\s*", "weight": 1.2},
    {"name": "Clash", "feed": "https://www.clashmusic.com/reviews/feed/", "path": "/reviews/", "grammar": ["dash"], "weight": 1.1},
    {"name": "The Quietus", "feed": "https://thequietus.com/feed", "path": "/quietus-reviews/", "grammar": ["dash"], "weight": 1.1, "pages": 2},
    {"name": "DIY", "feed": "https://diymag.com/feed", "path": "/review/album/", "grammar": ["dash"], "weight": 1.0},
    {"name": "Beats Per Minute", "feed": "https://beatsperminute.com/category/reviews/album-reviews/feed/", "path": "/album-review-",
     "grammar": ["dash"], "prefix": r"^Album Review:\s*", "weight": 1.0, "pages": 2},
    {"name": "PopMatters", "feed": "https://www.popmatters.com/category/music-reviews/feed", "path": "popmatters.com/",
     "grammar": ["slug_headline"], "weight": 1.0},
    {"name": "Angry Metal Guy", "feed": "https://www.angrymetalguy.com/feed/", "path": "-review/", "grammar": ["dash"],
     "suffix": r"\s+Review$", "score_from_category": 5, "weight": 0.9, "pages": 2},
    {"name": "RapReviews", "feed": "https://www.rapreviews.com/feed/", "path": "/20", "grammar": ["colons"], "require_category": "LP", "weight": 0.9},
    {"name": "Americana UK", "feed": "https://americana-uk.com/category/reviews/feed", "path": "americana-uk.com/",
     "grammar": ["quoted_after"], "require_category": "Album Reviews", "weight": 0.9},
    {"name": "musicOMH", "feed": "https://www.musicomh.com/reviews/albums/feed", "path": "/reviews/albums/", "grammar": ["dash"], "weight": 1.0},
    {"name": "Atwood Magazine", "feed": "https://atwoodmagazine.com/feed/", "path": "-album-review", "grammar": ["slug_headline"], "weight": 0.8},
    {"name": "Bandcamp Daily", "feed": "https://daily.bandcamp.com/feed", "path": "/album-of-the-day/", "grammar": ["dash", "quoted_after"],
     "badge": "Album of the Day", "weight": 0.8},
]

# The blogs and news sites you picked. They don't review with scores; a post that
# names a release counts as coverage ("also covered by") and as a radar signal.
BLOG_OUTLETS = {
    "NME": "https://www.nme.com/news/music/feed",
    "The FADER": "https://www.thefader.com/feed",
    "FACT": "https://www.factmag.com/feed/",
    "The Guardian Music Blog": "https://www.theguardian.com/music/musicblog/rss",
    "Rolling Stone": "https://www.rollingstone.com/music/feed/",
    "Billboard": "https://www.billboard.com/c/music/feed/",
    "Pitchfork": "https://pitchfork.com/feed/feed-news/rss",
    "uDiscover Music": "https://www.udiscovermusic.com/feed/",
    "Stereogum": "https://www.stereogum.com/feed/",
    "Nialler9": "https://www.nialler9.com/feed/",
    "Aquarium Drunkard": "https://aquariumdrunkard.com/feed/",
    "Gorilla vs. Bear": "https://www.gorillavsbear.net/feed/",
    "Obscure Sound": "https://www.obscuresound.com/feed/",
    "Drowned in Sound": "https://drownedinsound.substack.com/feed",
    "Stereofox": "https://www.stereofox.com/feed/",
    "New Music Buff": "https://newmusicbuff.com/feed/",
    "HighClouds": "https://highclouds.org/feed/",
    "We All Want Someone to Shout For": "https://weallwantsomeone.org/feed/",
    "Indie Music Filter": "https://www.indiemusicfilter.com/feed/",
    "Atwood Magazine": "https://atwoodmagazine.com/feed/",
    "Bandcamp Daily": "https://daily.bandcamp.com/feed",
    "The Quietus": "https://thequietus.com/feed",
    "DIY": "https://diymag.com/feed",
    "XLR8R": "https://xlr8r.com/feed/",
}


def slug_words(url: str) -> str:
    """'https://x.com/reviews/albums/ween-boognish-provides/' -> 'ween boognish provides'."""
    path = urllib.parse.urlsplit(url).path.rstrip("/")
    parts = [p for p in path.split("/") if p and not re.fullmatch(r"\d+|reviews?|albums?|music|quietus-reviews|music-album-reviews|album-of-the-week|premature-evaluation|album-of-the-day|20\d\d|\w{3}|\d\d", p)]
    slug = max(parts, key=len) if parts else ""
    slug = re.sub(r"^(?:album-review|review|album-of-the-week|premature-evaluation)-", "", slug)
    slug = re.sub(r"-(?:new-)?(?:album-|ep-)?review(?:-.*)?$", "", slug)
    slug = re.sub(r"-months?-best-.*$|-\d{6,}$|-music-feature$", "", slug)
    return slug.replace("-", " ").strip()


def _clean(s: str) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    s = s.strip(" .,:;|").strip("\"'\u2018\u2019\u201c\u201d").strip()
    return s


def _apply(rx: re.Pattern, text: str) -> tuple[str, str] | None:
    m = rx.search(text or "")
    if not m:
        return None
    a, t = _clean(m.group("a")), _clean(m.group("t"))
    if a and t and len(a) <= 80 and len(t) <= 150:
        return a, t
    return None


def candidates(src: dict, item: dict, page: dict) -> list[tuple[str, str, str]]:
    """Possible (artist, album, how) pairs for one review, best first."""
    out: list[tuple[str, str, str]] = []
    titles = [item.get("title", "")]
    og = (page.get("meta") or {}).get("og:title", "")
    if og:
        og = re.sub(r"\s*(?:\||»|&raquo;)\s*[^|»]+$", "", og)  # " | Site name"
        titles.append(og)
    if src.get("prefix"):
        titles = [re.sub(src["prefix"], "", t, flags=re.I) for t in titles]
    if src.get("suffix"):
        titles = [re.sub(src["suffix"], "", t, flags=re.I) for t in titles]
    if page.get("ld_title"):
        a, t = page.get("ld_artist", ""), page["ld_title"]
        if not a and ": " in t:
            a, t = t.split(": ", 1)
        if a:
            out.append((_clean(a), _clean(t), "page data"))
    for g in src.get("grammar", []):
        for text in titles:
            pair = None
            if g == "dash":
                pair = _apply(G_DASH, text)
            elif g == "nme":
                pair = _apply(G_NME, text)
            elif g == "colon_review":
                pair = _apply(G_COLON_REVIEW, text)
            elif g == "og_colon" and text == og:
                pair = _apply(G_COLON, text)
            elif g == "colons":
                pair = _apply(G_COLONS, text)
            elif g == "quoted_after":
                pair = _apply(G_QUOTED_AFTER, text)
            elif g == "prefix_category":
                pair = _by_category(text, item.get("categories", []))
            elif g == "quoted_plus_category":
                pair = _quoted_plus_category(text, item)
            elif g == "slug_headline":
                pair = _slug_headline(item)
            if pair:
                out.append((pair[0], pair[1], "headline"))
    if src.get("title_is_album") and item.get("title"):
        words = slug_words(item.get("link", ""))
        t = norm(item["title"])
        if t and words.endswith(t) and len(words) > len(t):
            out.append((words[: -len(t)].strip().title(), item["title"].strip(), "address"))
    seen, uniq = set(), []
    for a, t, how in out:
        k = (norm(a), norm(t))
        if k not in seen and all(k):
            seen.add(k)
            uniq.append((a, t, how))
    return uniq


def _by_category(text: str, cats: list[str]) -> tuple[str, str] | None:
    """'Roc Marciano Mount Marci II' with category 'Roc Marciano' -> split."""
    quoted = re.search(rf"^(?P<a>.+?)\s+{Q_OPEN}(?P<t>.+){Q_CLOSE}$", text)
    if quoted:
        return _clean(quoted.group("a")), _clean(quoted.group("t"))
    for c in sorted(cats, key=len, reverse=True):
        if c and text.lower().startswith(c.lower() + " "):
            return c, _clean(text[len(c):])
    return None


def _quoted_plus_category(text: str, item: dict) -> tuple[str, str] | None:
    m = re.search(rf"{Q_OPEN}(?P<t>[^\u2019\u201d\"]{{1,120}}){Q_CLOSE}", text)
    if not m:
        return None
    album = _clean(m.group("t"))
    slug = f" {slug_words(item.get('link', ''))} "
    for c in item.get("categories", []):
        n = norm(c)
        if n and n not in ("album reviews", "music", "reviews") and slug.startswith(f" {n} "):
            return c, album
    return None


def _slug_headline(item: dict) -> tuple[str, str] | None:
    """Split 'keo put a smile on for me' using the headline to find where the artist ends."""
    words = slug_words(item.get("link", "")).split()
    head = f" {norm(item.get('title', ''))} "
    cut = 0
    for i in range(1, len(words)):
        if f" {norm(' '.join(words[:i]))} " in head:
            cut = i
    if not cut or cut >= len(words):
        return None
    return " ".join(words[:cut]), " ".join(words[cut:])


def skip_reason(src: dict, item: dict) -> str | None:
    link, title = item.get("link", ""), item.get("title", "")
    if src.get("path") and src["path"] not in link:
        return "not a review page"
    if src.get("require_category") and src["require_category"] not in item.get("categories", []):
        return "not an album review"
    cats = " ".join(item.get("categories", [])).lower()
    if re.search(r"\b(?:live reviews?|live|concert reviews?|events?|event review|gig gallery|books?|film|tv|interviews?|features?|news|lists?|editorials?|columns?)\b", cats) \
            and not re.search(r"\balbum reviews?\b|\breviews / albums\b", cats):
        return "not an album review"
    if re.search(r"(?:^|-)(?:concert|live-review|tour|festival|interview|roundtable|playlist|best-of|year-in)(?:-|$)", urllib.parse.urlsplit(link).path.replace("/", "-")):
        return "not about one album"
    if NOT_ONE_ALBUM.search(title) and not re.match(r"^(?:Album Of The Week|Premature Evaluation)", title):
        return "not about one album"
    if re.search(r"\blive\b\s*$|\blive (?:at|in|from)\b", title, re.I) and "/reviews/albums/" not in link:
        return "live show"
    return None


def category_score(item: dict, scale: float) -> tuple[float, str] | None:
    for c in item.get("categories", []):
        if re.fullmatch(r"[0-5](?:\.[05])?", c.strip()):
            v = float(c)
            if 0 < v <= scale:
                return round(v / scale * 100, 1), f"{c}/{scale:g}"
    return None
