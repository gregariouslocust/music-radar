"""Collect new releases, reviews and buzz, merge them, score them, and write
site/data/releases.json for the web page.

Run:  python collector/collect.py
      python collector/collect.py --offline   (skip the network, just re-score saved data)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import feeds  # noqa: E402
import apple  # noqa: E402
import deezer  # noqa: E402
import lastfm  # noqa: E402
import wikipedia  # noqa: E402
import musicbrainz  # noqa: E402
import reviews  # noqa: E402
from genres import Taxonomy  # noqa: E402
from parse import extract_score, mentions, norm, pair_from_slug, release_from_headline, release_key, split_headline  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "site" / "data" / "releases.json"
STATUS = ROOT / "site" / "data" / "status.json"
PENDING = ROOT / "site" / "data" / "pending.json"   # blog-named albums waiting for release
PENDING_DAYS = 120
KEEP_DAYS = 120          # releases older than this drop off
KEEP_UNNOTED_DAYS = 31   # releases with no tags and no coverage drop off sooner
PRIOR_SCORE = 70.0       # our score leans toward this when there is only one review
PRIOR_WEIGHT = 0.5


def describe(exc: Exception) -> str:
    """Error text, with the start of the server's reply for HTTP errors."""
    text = str(exc)
    body = getattr(exc, "read", None)
    if body:
        try:
            text += " | " + body()[:300].decode("utf-8", "replace")
        except Exception:
            pass
    return text[:400]


LOOK_BACK = re.compile(r"\b(sunday review|album from the past|in-depth look at a significant album)", re.I)
RETROSPECTIVE = re.compile(r"\b(sunday review|album from the past|in-depth look at a significant album|classic album|revisit(?:s|ing)? (?:the|their|his|her)|years? later|turns \d+|at \d+:)", re.I)


def blurb(text: str, limit: int = 240) -> str:
    """A short excerpt of the outlet's own summary, cut at a sentence or word."""
    text = (text or "").strip()
    text = re.sub(r"\s*(The post .*? appeared first on .*|Read more.*|Continue reading.*)$", "", text)
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[: end + 1] if end > 80 else cut.rsplit(" ", 1)[0] + "…"


def collect_deezer_new(store: Store, cfg: dict, status: list, today: date) -> None:
    """New releases from Deezer's per-genre editorial lists (last few days only)."""
    if not cfg.get("new_releases", True):
        return
    try:
        found = deezer.editorial_releases()
        start = (today - timedelta(days=cfg.get("days_back", 7))).isoformat()
        kept = 0
        for rel in found:
            if not rel["date"] or not (start <= rel["date"] <= today.isoformat()):
                continue
            if rel["type"] == "Single" and not cfg.get("include_singles", False):
                continue
            r = store.upsert(rel["artist"], rel["title"], type=rel["type"], genre_hint=rel["genre_hint"])
            if not r.get("date") or r.get("date_source") != "release":
                r["date"], r["date_source"] = rel["date"], "release"
            for k in ("deezer_id", "deezer_url", "cover"):
                r.setdefault(k, rel[k])
            kept += 1
        status.append({"name": "Deezer new releases", "ok": True, "items": len(found), "used": kept})
    except Exception as exc:
        status.append({"name": "Deezer new releases", "ok": False, "error": describe(exc)})


def enrich_lastfm(store: Store, cfg: dict, status: list) -> None:
    """Last.fm listener counts, once per artist, if a key is set."""
    if not lastfm.key() or not cfg.get("enabled", True):
        return
    done: dict[str, int | None] = {}
    looked = 0
    try:
        for r in store.all():
            if "lastfm_listeners" in r or looked >= cfg.get("max_lookups", 150):
                continue
            name = norm(r["artist"])
            if name not in done:
                done[name] = lastfm.listeners(r["artist"])
                looked += 1
            r["lastfm_listeners"] = done[name]
        status.append({"name": "Last.fm listeners", "ok": True, "items": looked})
    except Exception as exc:
        status.append({"name": "Last.fm listeners", "ok": False, "items": looked, "error": describe(exc)})


def find_blog_releases(news: list[dict], pending: dict) -> int:
    """Remember albums named in blog headlines until they come out."""
    added = 0
    for n in news:
        hit = release_from_headline(n["title"])
        if not hit:
            continue
        artist, title, kind = hit
        key = release_key(artist, title)
        p = pending.setdefault(key, {"artist": artist, "title": title, "kind": kind, "first_seen": n["published"], "mentions": []})
        if kind == "named":
            p["kind"] = "named"
        if not any(m["url"] == n["url"] for m in p["mentions"]):
            p["mentions"].append({"source": n["source"], "url": n["url"], "title": n["title"], "published": n["published"]})
            added += 1
    return added


def confirm_pending(store: Store, pending: dict, cfg: dict, status: list, today: date) -> None:
    """Look up blog-named albums on Deezer; once one is out, add it as a release."""
    budget = cfg.get("max_pending_lookups", 120)
    apple_budget = cfg.get("max_pending_apple_lookups", 30)
    looked = confirmed = upcoming = 0
    cutoff = (today - timedelta(days=PENDING_DAYS)).isoformat()
    for key in list(pending):
        p = pending[key]
        if p["first_seen"][:10] < cutoff:
            del pending[key]
            continue
        if key in store.by_key:
            r = store.by_key[key]
            for m in p["mentions"]:
                add_once(r["buzz"], m)
            del pending[key]
            continue
        # Re-check named albums daily (they may come out later); bare 'Artist – Title' only once.
        if p.get("checked") == today.isoformat() or (p["kind"] == "dash" and p.get("checked")) or looked >= budget:
            continue
        looked += 1
        info = None
        try:
            info = deezer.find_album(p["artist"], p["title"])
            source = "deezer"
        except Exception:
            # Deezer sometimes blocks GitHub's servers: fall back to MusicBrainz.
            try:
                mb = musicbrainz.find_release_group(p["artist"], p["title"])
                time.sleep(1.2)
            except Exception:
                continue  # both down: try again next run
            source = "musicbrainz"
            if mb:
                info = {"record_type": mb["type"].lower(), "release_date": mb["date"], "musicbrainz_id": mb["musicbrainz_id"], "genres": mb["tags"]}
        if not info and p["kind"] == "named" and apple_budget > 0:
            # Pre-orders: Apple often lists albums before release, with the date.
            apple_budget -= 1
            try:
                info = apple.find_album(p["artist"], p["title"])
                source = "apple"
            except Exception:
                info = None
        p["checked"] = today.isoformat()
        if not info or info.get("record_type") in ("single", "compile", "compilation"):
            continue
        rd = info.get("release_date") or ""
        if len(rd) != 10:
            continue
        if rd > today.isoformat():
            if p["kind"] == "named":
                p["upcoming"] = {k: info.get(k) for k in ("cover", "deezer_url", "apple_url", "fans", "label") if info.get(k) is not None}
                p["upcoming"]["date"] = rd
                p["upcoming"]["type"] = "EP" if info.get("record_type") == "ep" else "Album"
                upcoming += 1
            continue
        r = store.upsert(p["artist"], p["title"], type="EP" if info.get("record_type") == "ep" else "Album")
        r["date"], r["date_source"] = rd, "release"
        r["deezer_checked"] = source == "deezer"
        for k in ("cover", "cover_small", "deezer_url", "deezer_id", "apple_url", "label", "fans", "musicbrainz_id"):
            if info.get(k) is not None:
                r[k] = info[k]
        for g in info.get("genres", []):
            if g.lower() not in {t.lower() for t in r["tags"]}:
                r["tags"].append(g)
        for m in p["mentions"]:
            add_once(r["buzz"], m)
        del pending[key]
        confirmed += 1
    status.append({"name": "Blog-named albums", "ok": True, "items": looked, "used": confirmed, "upcoming": upcoming, "waiting": len(pending)})


def upcoming_list(pending: dict, today: date) -> list[dict]:
    """Announced albums with a known future release date, soonest first."""
    out = []
    for p in pending.values():
        u = p.get("upcoming")
        mentions = [m for m in p["mentions"] if outlet_of(m["source"])]
        if u and u.get("date", "") >= today.isoformat() and mentions:
            out.append({"artist": p["artist"], "title": p["title"], **u,
                        "mentions": mentions[:5], "announced": p["first_seen"][:10],
                        "outlets": sorted({outlet_of(m["source"]) for m in mentions})})
    return sorted(out, key=lambda x: x["date"])


def _apply(r: dict, info: dict, keys: tuple) -> None:
    if r.get("cover_source") == "review" and info.get("cover"):
        r.pop("cover", None)  # a store's real album art beats an image from a review page
        r["cover_source"] = "store"
    for k in keys:
        if info.get(k) is not None and not r.get(k):
            r[k] = info[k]
    rd = info.get("release_date")
    if rd and len(rd) == 10 and rd != "0000-00-00" and (r.get("date_source") != "release" or not r.get("musicbrainz_id")):
        r["date"], r["date_source"] = rd, "release"
    for g in info.get("genres", []):
        if g.lower() not in {t.lower() for t in r["tags"]}:
            r["tags"].append(g)


def enrich_deezer(store: Store, cfg: dict, status: list, today: date | None = None) -> None:
    """Cover art, real release date, genres and artist audience. Deezer first,
    then Apple's catalog for covers and dates Deezer doesn't have. Misses are
    retried weekly."""
    if not cfg.get("enabled", True):
        return
    today = today or date.today()
    retry_before = (today - timedelta(days=7)).isoformat()
    budget, apple_budget = cfg.get("max_lookups", 300), cfg.get("max_apple_lookups", 60)

    def due(r):
        if r.get("cover_source") == "review" and not r.get("art_rechecked"):
            return True  # look once for real album art to replace a review-page image
        if not r.get("cover") and not r.get("deezer_checked"):
            return True  # never searched on Deezer yet: look for album art now
        if r.get("cover") and r.get("deezer_checked") and r.get("cover_source") != "review":
            return False
        last = r.get("enrich_checked_on")
        return not last or last <= retry_before
    # Only albums an outlet reviewed or picked: the site is built around reviews.
    todo = [r for r in store.all() if due(r) and (not cfg.get("reviewed_only") or r["reviews"] or r.get("picks") or r["buzz"])]
    # Reviewed and talked-about releases first, then the newest.
    todo.sort(key=lambda r: r.get("date") or "", reverse=True)
    todo.sort(key=lambda r: len(r["reviews"]) + len(r["buzz"]), reverse=True)
    looked = found = apple_found = 0
    deezer_ok, error, apple_error = True, None, None
    for r in todo[:budget]:
        looked += 1
        r["art_rechecked"] = True
        info = None
        if deezer_ok:
            try:
                info = deezer.find_album(r["artist"], r["title"], r.get("deezer_id"))
                r["deezer_checked"] = True
            except Exception as exc:  # blocked: stop asking Deezer this run
                deezer_ok, error = False, describe(exc)
        if info:
            found += 1
            _apply(r, info, ("cover", "cover_small", "deezer_url", "deezer_id", "label", "fans"))
            if info.get("record_type") in ("ep", "single") and r.get("type") == "Album" and not r.get("musicbrainz_id"):
                r["type"] = "EP" if info["record_type"] == "ep" else "Single"
        if not r.get("cover") and apple_budget > 0:
            apple_budget -= 1
            try:
                ainfo = apple.find_album(r["artist"], r["title"])
            except Exception as exc:
                ainfo = None
                apple_error = apple_error or describe(exc)
            if ainfo:
                apple_found += 1
                _apply(r, ainfo, ("cover", "cover_small", "apple_url"))
        if r.get("cover") or deezer_ok:
            r["enrich_checked_on"] = today.isoformat()
    entry = {"name": "Deezer + Apple (covers, dates, audience)", "ok": deezer_ok, "items": looked, "used": found, "apple_covers": apple_found}
    if error:
        entry["error"] = error
    if apple_error:
        entry["apple_error"] = apple_error
    status.append(entry)


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Store:
    def __init__(self, releases: list[dict]):
        self.by_key: dict[str, dict] = {}
        self.by_artist: dict[str, list[dict]] = {}
        for r in releases:
            self._index(r)

    def _index(self, r: dict) -> None:
        self.by_key[release_key(r["artist"], r["title"])] = r
        self.by_artist.setdefault(norm(r["artist"]), []).append(r)

    def upsert(self, artist: str, title: str, **fields) -> dict:
        key = release_key(artist, title)
        r = self.by_key.get(key)
        if r is None:
            r = {
                "id": hashlib.sha1(key.encode()).hexdigest()[:12],
                "artist": artist,
                "title": title,
                "type": fields.get("type") or "Album",
                "date": fields.get("date"),
                "first_seen": fields.get("first_seen") or now_iso(),
                "tags": [],
                "reviews": [],
                "buzz": [],
            }
            self._index(r)
        if fields.get("musicbrainz_id"):
            # MusicBrainz is the authority on release date and type.
            r["musicbrainz_id"] = fields["musicbrainz_id"]
            if fields.get("date"):
                r["date"], r["date_source"] = fields["date"], "release"
            r["type"] = fields.get("type") or r["type"]
        elif fields.get("date") and not r.get("date"):
            r["date"] = fields["date"]
        for tag in fields.get("tags", []):
            if tag and tag.lower() not in {t.lower() for t in r["tags"]}:
                r["tags"].append(tag)
        if fields.get("genre_hint") and fields["genre_hint"] not in r.setdefault("hints", []):
            r["hints"].append(fields["genre_hint"])
        return r

    def all(self) -> list[dict]:
        return list(self.by_key.values())


def add_once(items: list[dict], entry: dict) -> None:
    if not any(i["url"] == entry["url"] for i in items):
        items.append(entry)


def collect_musicbrainz(store: Store, cfg: dict, status: list) -> None:
    if not cfg.get("enabled", True):
        return
    try:
        found = musicbrainz.recent_release_groups(cfg.get("days_back", 3), cfg.get("max_pages", 5), cfg.get("types"))
        for rel in found:
            store.upsert(rel["artist"], rel["title"], type=rel["type"], date=rel["date"], tags=rel["tags"], musicbrainz_id=rel["musicbrainz_id"])
        failed = getattr(musicbrainz.recent_release_groups, "failed_days", [])
        status.append({"name": "MusicBrainz", "ok": True, "items": len(found), **({"busy_days": failed} if failed else {})})
    except Exception as exc:  # keep going if one source fails
        status.append({"name": "MusicBrainz", "ok": False, "error": describe(exc)})


def load_feed(src: dict, status_entry: dict) -> list[dict]:
    """Fetch a feed. If its address has moved, look for the feed the site
    advertises on its home page and note the new address in the status."""
    try:
        return feeds.parse(feeds.fetch(src["url"]))
    except Exception as exc:
        if not src.get("site"):
            raise
        first_error = exc
    for url in feeds.discover(src["site"]):
        if url == src["url"]:
            continue
        try:
            items = feeds.parse(feeds.fetch(url))
        except Exception:
            continue
        if items:
            status_entry["moved_to"] = url
            return items
    raise first_error


def match_known(store: Store, text: str) -> dict | None:
    """Find a release we already know whose artist and album both appear in text."""
    t = norm(text)
    padded = f" {t} "
    best = None
    for artist_norm, releases in store.by_artist.items():
        if len(artist_norm) < 2 or f" {artist_norm} " not in padded:
            continue
        for r in releases:
            if mentions(t, r["artist"], r["title"]):
                if best is None or len(norm(r["title"])) > len(norm(best["title"])):
                    best = r
    return best


_REVIEW_WORD = re.compile(r"\breview(?:ed)?\b|^\s*(?:album|ep|lp)\s+review|premature evaluation", re.I)
_NOT_ALBUM_REVIEW = re.compile(
    r"\b(?:live|gig|concert|show|tour|festival|track|song|single|film|movie|book|tv|series|game|theatre|theater|musical|"
    r"opera|podcast|documentary|memoir|roundtable|interview|premiere|playlist|we missed|the year in|best albums|round-?up|year in review|in review|reviews? of the year|review round-?up|reissue|box set)\b", re.I)
_REVIEW_CATS = re.compile(r"^(?:album reviews?|reviews?|ep reviews?|record reviews?|premature evaluation|album of the week)$", re.I)


_NOT_AN_ALBUM = re.compile(r"\b(?:roundtable|discussion|interview|premiere|playlist|we missed|the year in|best albums|round-?up|concert \d{4}|month[’']s best|year[’']s best|grand theft auto)\b", re.I)


def looks_like_review(it: dict) -> bool:
    """Is a news-feed item an album review? (Most outlets mix reviews into their main feed.)"""
    title = it.get("title") or ""
    cats = it.get("categories") or []
    by_cat = any(_REVIEW_CATS.match(c.strip()) for c in cats)
    by_title = bool(_REVIEW_WORD.search(title))
    if not (by_cat or by_title):
        return False
    if _NOT_ALBUM_REVIEW.search(title) or any(re.search(r"\b(?:live|concert|film|tv|book|game)", c, re.I) for c in cats):
        return False
    return True


def collect_feed(store: Store, src: dict, news: list, status: list, items: list[dict] | None = None,
                 read_pages: bool = False, page_budget: int = 15) -> None:
    entry = {"name": src["name"], "ok": True}
    try:
        if items is None:
            items = load_feed(src, entry)
    except Exception as exc:
        status.append({"name": src["name"], "ok": False, "error": describe(exc)})
        return
    used = scored = 0
    known_urls = {x["url"]: x for r in store.all() for x in r["reviews"]} if read_pages else {}
    for it in items:
        published = (it["published"] or datetime.now(timezone.utc)).replace(microsecond=0).isoformat()
        if src["kind"] != "review" and not looks_like_review(it):
            news.append({"source": src["name"], "url": it["link"], "title": it["title"], "published": published,
                         "text": norm(it["title"] + " " + it["summary"]), "tags": it["categories"], "genre": src.get("genre")})
            used += 1
            continue

        if LOOK_BACK.search(it["title"] + " " + it["summary"][:400]):
            entry.setdefault("skipped", []).append(f"retrospective: {it['title'][:80]}")
            continue  # a look back at an old album, not a new release
        if it["link"] in known_urls and known_urls[it["link"]].get("checked") and known_urls[it["link"]].get("image_tried", True):
            if not known_urls[it["link"]].get("blurb"):
                known_urls[it["link"]]["blurb"] = blurb(it["summary"])
            continue  # already read on an earlier run

        page = None
        if read_pages and page_budget > 0 and it["link"]:
            page_budget -= 1
            entry["page_reads"] = entry.get("page_reads", 0) + 1
            try:
                page = reviews.read(it["link"], src.get("score_pattern"), src.get("score_scale", 10.0))
                if page:
                    entry["page_hits"] = entry.get("page_hits", 0) + 1
                else:
                    entry.setdefault("page_miss_example", it["link"])
            except Exception as exc:
                page = None
                entry.setdefault("page_error", f"{it['link']}: {describe(exc)}")
            time.sleep(1)

        guessed = False
        headline = split_headline(it["title"]) if src.get("trust_headline") else None
        if headline:
            artist, title = headline  # outlets whose page metadata names the article, not the album
        elif page and page.get("artist") and page.get("title"):
            artist, title = page["artist"], page["title"]
        else:
            known = match_known(store, it["title"])
            pair = (known["artist"], known["title"]) if known else split_headline(it["title"])
            if not pair and src.get("slug_lookup") and it["link"]:
                # Headlines like "Fontaines D.C. Make Dystopian Rock...": the URL slug names artist + album.
                slug = re.sub(r"-\d{5,}$", "", it["link"].rstrip("/").rsplit("/", 1)[-1])
                slug = re.split(r"-(?:album-)?review(?:-|$)|-(?:months|years)-best-", slug)[0].replace("-", " ")
                slug = re.sub(r"\b(?:album|review|new|lp)\b", " ", slug)
                pair = pair_from_slug(slug, it["title"])
            if not pair:
                entry.setdefault("skipped", []).append(f"no artist/album: {it['title'][:80]} <{it['link']}>")
                continue
            artist, title = pair
            guessed = bool(not known and src.get("slug_lookup") and not split_headline(it["title"]))
        r = store.upsert(artist, title, date=None, first_seen=published, tags=it["categories"], genre_hint=src.get("genre"))
        if not r.get("date"):
            r["date"], r["date_source"] = published[:10], "review"
        score = (page["score"], page["raw"]) if page and page.get("score") is not None else extract_score(it["title"], it["summary"])
        add_once(r["reviews"], {
            "source": src.get("outlet", src["name"]),
            "url": it["link"],
            "published": published,
            "score": score[0] if score else None,
            "raw": score[1] if score else None,
            "weight": src.get("weight", 1.0),
            "checked": page is not None or not read_pages,
            "blurb": blurb(it["summary"]),
            "image_tried": page is not None or not read_pages,
            **({"guessed": True} if guessed else {}),
        })
        if page and page.get("image") and not r.get("cover"):
            # Only some outlets lead with the album cover (Pitchfork); others use press photos.
            if src.get("page_image_is_cover"):
                r["cover"], r["cover_source"] = page["image"], "review"
        for x in r["reviews"]:
            if x["url"] == it["link"] and page is not None:
                x["image_tried"] = True
        for x in r["reviews"]:  # fill in quotes on reviews saved before we kept them
            if x["url"] == it["link"] and not x.get("blurb"):
                x["blurb"] = blurb(it["summary"])
        used += 1
        scored += 1 if score else 0
    entry.update({"items": len(items), "used": used, "scored": scored})
    status.append(entry)


def _pick_pair(store: Store, src: dict, it: dict, known_urls: dict, read_pages: bool) -> tuple[str, str] | None:
    """Artist and album for a critics'-pick feed item."""
    if it["link"] in known_urls:
        return known_urls[it["link"]]
    title = re.sub(r"^\s*(?:album of the (?:week|day)|best new (?:music|album)|premature evaluation)\s*:\s*", "", it["title"], flags=re.I).strip()
    # Stereogum style: "Album Of The Week: Artist Album" -- the artist is one of the post's categories.
    for cat in sorted(it["categories"], key=len, reverse=True):
        c = norm(cat)
        if c and norm(title).startswith(c + " ") and len(norm(title)) > len(c) + 1:
            words = len(cat.split())
            return cat, " ".join(title.split()[words:]).strip(" :,–-")
    hit = release_from_headline(title)
    if hit and hit[2] == "named":
        return hit[0], hit[1]
    pair = split_headline(title)
    if pair:
        return pair
    if read_pages and it["link"]:
        try:
            page = reviews.read(it["link"], src.get("score_pattern"), src.get("score_scale", 10.0))
            time.sleep(1)
        except Exception:
            page = None
        if page and page.get("artist") and page.get("title"):
            return page["artist"], page["title"]
    known = match_known(store, title)
    return (known["artist"], known["title"]) if known else None


def collect_picks(store: Store, src: dict, status: list, items: list[dict] | None = None, read_pages: bool = False) -> None:
    """Critics' picks (Best New Music, Album of the Week...) become badges."""
    entry = {"name": src["name"], "ok": True}
    try:
        if items is None:
            items = load_feed(src, entry)
    except Exception as exc:
        status.append({"name": src["name"], "ok": False, "error": describe(exc)})
        return
    known_urls = {x["url"]: (r["artist"], r["title"]) for r in store.all() for x in r["reviews"]}
    known_picks = {x["url"]: (r["artist"], r["title"]) for r in store.all() for x in r.get("picks", [])}
    used = reads = 0
    for it in items:
        published = (it["published"] or datetime.now(timezone.utc)).replace(microsecond=0).isoformat()
        if RETROSPECTIVE.search(it["title"] + " " + it["summary"][:400]):
            continue
        pair = known_picks.get(it["link"]) or _pick_pair(store, src, it, known_urls, read_pages and reads < 30)
        if it["link"] not in known_urls and it["link"] not in known_picks:
            reads += 1
        if not pair:
            continue
        r = store.upsert(pair[0], pair[1], first_seen=published, tags=it["categories"], genre_hint=src.get("genre"))
        if not r.get("date"):
            r["date"], r["date_source"] = published[:10], "review"
        r.setdefault("picks", [])
        if not any(x["url"] == it["link"] for x in r["picks"]):
            r["picks"].append({"outlet": src.get("outlet", src["name"]), "badge": src["badge"], "url": it["link"],
                               "published": published, "weight": src.get("weight", 1.0)})
        if src.get("is_review") and not any(x["url"] == it["link"] for x in r["reviews"]):
            r["reviews"].append({"source": src.get("outlet", src["name"]), "url": it["link"], "published": published,
                                 "score": None, "raw": None, "weight": src.get("weight", 1.0), "checked": True,
                                 "blurb": blurb(it["summary"]), "image_tried": True})
        used += 1
    entry.update({"items": len(items), "used": used})
    status.append(entry)


DROPPED: list[str] = []  # reviewed albums left off the site, and why (see status.json)
OUTLETS: dict[str, str] = {}  # feed name -> outlet name, for the outlets the site follows


def outlet_of(source: str) -> str | None:
    """The outlet a feed belongs to, or None if the site no longer follows it.
    With no outlet list loaded (tests), every source counts as its own outlet."""
    if not OUTLETS:
        return source
    return OUTLETS.get(source) or (source if source in OUTLETS.values() else None)


def outlet_list(r: dict) -> list[dict]:
    """Each followed outlet that covered a release once, with a link to its piece.
    Reviews and picks come before plain mentions."""
    seen: dict[str, dict] = {}
    for kind, items in (("pick", r.get("picks", [])), ("review", r["reviews"]), ("mention", r["buzz"])):
        for x in items:
            name = x.get("outlet") or outlet_of(x.get("source", ""))
            if name and name not in seen:
                seen[name] = {"name": name, "url": x.get("url"), "kind": kind}
    return list(seen.values())


def rank_points(r: dict) -> float:
    """How strongly critics back a release: picks count most, then good
    reviews, then any review, then blog mentions."""
    pts = 3.0 * len(outlet_list(r))  # how many of the followed outlets covered it counts most
    for p in r.get("picks", []):
        pts += 4 * p.get("weight", 1.0)
    for x in r["reviews"]:
        w = x.get("weight", 1.0)
        sc = x.get("score")
        pts += w * (1.0 if sc is None else 3.0 if sc >= 85 else 2.0 if sc >= 75 else 1.0 if sc >= 65 else 0.25)
    pts += min(len(r["buzz"]), 6) * 0.5
    return round(pts, 2)


def fill_artist_genres(store: Store, taxonomy: Taxonomy, cfg: dict, status: list) -> None:
    """Releases from critics and blogs often carry no genre: look up the
    artist's tags on MusicBrainz (once per artist, a few dozen a day)."""
    if not cfg.get("enabled", True):
        return
    budget, looked, found = cfg.get("max_lookups", 40), 0, 0
    todo = [r for r in store.all() if not r.get("artist_checked") and (r["reviews"] or r["buzz"])
            and not taxonomy.classify(r["tags"], (r.get("hints") or [None])[0])[0]]
    try:
        for r in todo[:budget]:
            looked += 1
            first_artist = re.split(r"\s+(?:&|and|x|feat\.?|with|/)\s+|,\s*", r["artist"])[0]
            tags = musicbrainz.artist_tags(first_artist)
            for rel in store.by_artist.get(norm(r["artist"]), [r]):
                rel["artist_checked"] = True
                for t in tags:
                    if t.lower() not in {x.lower() for x in rel["tags"]}:
                        rel["tags"].append(t)
            found += 1 if tags else 0
            time.sleep(1.2)
        status.append({"name": "MusicBrainz artist genres", "ok": True, "items": looked, "used": found})
    except Exception as exc:
        status.append({"name": "MusicBrainz artist genres", "ok": False, "items": looked, "used": found, "error": describe(exc)})


def add_descriptions(store: Store, cfg: dict, status: list, today: date | None = None) -> None:
    """A short description for each reviewed album, from Wikipedia when it has an
    article. Misses are retried weekly (new albums get articles after a while)."""
    if not cfg.get("enabled", True):
        return
    today = today or date.today()
    retry_before = (today - timedelta(days=7)).isoformat()
    todo = [r for r in store.all() if (r["reviews"] or r.get("picks")) and not r.get("description")
            and (not r.get("wiki_checked") or r["wiki_checked"] <= retry_before)]
    todo.sort(key=lambda r: max([x.get("published") or "" for x in r["reviews"]] or [""]), reverse=True)
    looked = found = 0
    try:
        for r in todo[: cfg.get("max_lookups", 80)]:
            looked += 1
            info = wikipedia.album_summary(r["artist"], r["title"])
            r["wiki_checked"] = today.isoformat()
            if info:
                found += 1
                r["description"], r["description_url"], r["description_source"] = info["description"], info["url"], "Wikipedia"
        status.append({"name": "Wikipedia descriptions", "ok": True, "items": looked, "used": found})
    except Exception as exc:
        status.append({"name": "Wikipedia descriptions", "ok": False, "items": looked, "used": found, "error": describe(exc)})


def attach_buzz(store: Store, news: list[dict]) -> int:
    hits = 0
    for n in news:
        padded = f" {n['text']} "
        for artist_norm, releases in store.by_artist.items():
            if len(artist_norm) < 3 or f" {artist_norm} " not in padded:
                continue
            for r in releases:
                if mentions(n["text"], r["artist"], r["title"]):
                    add_once(r["buzz"], {"source": n["source"], "url": n["url"], "title": n["title"], "published": n["published"]})
                    for tag in n["tags"]:
                        if tag.lower() not in {t.lower() for t in r["tags"]}:
                            r["tags"].append(tag)
                    if n.get("genre") and n["genre"] not in r.setdefault("hints", []):
                        r["hints"].append(n["genre"])
                    hits += 1
    return hits


def our_score(reviews: list[dict]) -> float | None:
    """Weighted average of normalized critic scores, pulled gently toward
    PRIOR_SCORE so that one lone review can't make a 10/10."""
    scored = [r for r in reviews if r.get("score") is not None]
    if not scored:
        return None
    total_w = sum(r.get("weight", 1.0) for r in scored)
    weighted = sum(r["score"] * r.get("weight", 1.0) for r in scored)
    value = (weighted + PRIOR_SCORE * PRIOR_WEIGHT) / (total_w + PRIOR_WEIGHT)
    return round(value, 1)


def finalize(store: Store, taxonomy: Taxonomy, today: date) -> list[dict]:
    out = []
    cutoff = today - timedelta(days=KEEP_DAYS)
    cutoff_unnoted = today - timedelta(days=KEEP_UNNOTED_DAYS)
    for r in store.all():
        day = (r.get("date") or r["first_seen"])[:10]
        try:
            d = date.fromisoformat(day if len(day) == 10 else f"{day[:4]}-01-01" if len(day) == 4 else f"{day}-01")
        except ValueError:
            d = today
        # Features misread as albums ("Roundtable Discussion – A", interviews, playlists).
        if _NOT_AN_ALBUM.search(f"{r['artist']} {r['title']}") or not norm(r["title"]) \
                or len(r["artist"].split()) > 7 or len(r["title"].split()) > 14:  # a sentence, not a name
            DROPPED.append(f"not an album: {r['artist']} - {r['title']}")
            continue
        # Names read from a URL slug are guesses: show them only once a store confirms the album exists.
        if r["reviews"] and all(x.get("guessed") for x in r["reviews"]) and r.get("deezer_checked") \
                and not (r.get("deezer_url") or r.get("apple_url")):
            DROPPED.append(f"unconfirmed name: {r['artist']} - {r['title']}")
            continue
        recent_review = any((x.get("published") or "")[:10] >= cutoff.isoformat() for x in r["reviews"])
        if d < cutoff and not recent_review:
            continue
        noted = r["tags"] or r["reviews"] or r["buzz"]
        if not noted and d < cutoff_unnoted:
            continue
        if r["reviews"] and all(LOOK_BACK.search(x.get("blurb") or "") for x in r["reviews"]) and not r.get("musicbrainz_id"):
            DROPPED.append(f"look-back review: {r['artist']} - {r['title']}")
            continue
        if r["reviews"] and all(RETROSPECTIVE.search(x.get("blurb") or "") for x in r["reviews"]):
            r["reissue"] = True
        first_review = min((x.get("published") or "9999")[:10] for x in r["reviews"]) if r["reviews"] else None
        if first_review and r.get("date_source") == "release" and r.get("date") and len(r["date"]) == 10 \
                and r["date"] < (date.fromisoformat(first_review) - timedelta(days=365)).isoformat():
            r["reissue"] = True  # reviewed long after release: show it, marked as a reissue
        if not r.get("date_source"):
            r["date_source"] = "release" if r.get("musicbrainz_id") else "review"
        # Keep only coverage from the outlets the site follows; skip anything none of them covered.
        r["reviews"] = [x for x in r["reviews"] if outlet_of(x.get("source", ""))]
        r["buzz"] = [x for x in r["buzz"] if outlet_of(x.get("source", ""))]
        r["picks"] = [x for x in r.get("picks", []) if x.get("outlet") and (not OUTLETS or x["outlet"] in OUTLETS.values())]
        r["outlets"] = outlet_list(r)
        if not r["outlets"] and not (r.get("musicbrainz_id") and r.get("date_source", "release") == "release"
                                     and (r.get("deezer_url") or r.get("apple_url"))):
            continue  # not covered by a followed outlet, and not a confirmed new release on a store
        hint = (r.get("hints") or [None])[0]
        r["genres"], r["subgenres"] = taxonomy.classify(r["tags"], hint)
        r["score"] = our_score(r["reviews"])
        r["review_count"] = sum(1 for x in r["reviews"] if x.get("score") is not None)
        r["coverage"] = len(r["reviews"]) + len(r["buzz"]) + len(r.get("picks", []))
        r["rank"] = rank_points(r)
        r["tags"] = r["tags"][:12]
        out.append(r)
    out.sort(key=lambda r: ((r.get("date") or r["first_seen"])[:10], r["coverage"]), reverse=True)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="skip the network and only re-score saved data")
    args = ap.parse_args()

    sources = json.loads((ROOT / "config" / "sources.json").read_text())
    OUTLETS.clear()
    OUTLETS.update({f["name"]: f.get("outlet", f["name"]) for f in sources["feeds"] if f.get("enabled", True)})
    taxonomy = Taxonomy(ROOT / "config" / "genres.json")
    old = json.loads(DATA.read_text()).get("releases", []) if DATA.exists() else []
    store = Store(old)
    status: list[dict] = []
    news: list[dict] = []

    if not args.offline:
        collect_musicbrainz(store, sources.get("musicbrainz", {}), status)
        for src in sources["feeds"]:
            if src.get("enabled", True) and src["kind"] != "pick":
                collect_feed(store, src, news, status, read_pages=sources.get("read_review_pages", False))
        for src in sources["feeds"]:
            if src.get("enabled", True) and src["kind"] == "pick":
                collect_picks(store, src, status, read_pages=sources.get("read_review_pages", False))
        collect_deezer_new(store, sources.get("deezer", {}), status, date.today())
        pending = json.loads(PENDING.read_text()) if PENDING.exists() else {}
        globals()["_PENDING"] = pending
        find_blog_releases(news, pending)
        confirm_pending(store, pending, sources.get("deezer", {}), status, date.today())
        PENDING.write_text(json.dumps(pending, ensure_ascii=False, indent=0))
        enrich_deezer(store, sources.get("deezer", {}), status)
        fill_artist_genres(store, taxonomy, sources.get("artist_genres", {}), status)
        add_descriptions(store, sources.get("descriptions", {}), status)
    buzz_hits = attach_buzz(store, news)
    releases = finalize(store, taxonomy, date.today())

    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text(json.dumps({
        "generated_at": now_iso(),
        "genres": taxonomy.tree,
        "outlets": sorted({outlet_of(f["name"]) for f in sources["feeds"] if f.get("enabled", True)}),
        "unavailable": sources.get("unavailable", []),
        "upcoming": upcoming_list(globals().get("_PENDING") or (json.loads(PENDING.read_text()) if PENDING.exists() else {}), date.today()),
        "releases": releases,
    }, separators=(",", ":"), ensure_ascii=False))
    STATUS.write_text(json.dumps({"generated_at": now_iso(), "buzz_matches": buzz_hits, "dropped_reviewed": DROPPED[:200], "sources": status}, indent=2))
    ok = sum(1 for s in status if s["ok"])
    print(f"{len(releases)} releases saved; {ok}/{len(status)} sources OK; {buzz_hits} buzz matches")
    for s in status:
        if not s["ok"]:
            print(f"  ! {s['name']}: {s['error']}")


if __name__ == "__main__":
    main()
