"""Music Radar collector.

Builds one list of albums from three kinds of evidence and writes it for the page:
- releases: albums and EPs out in the last month (MusicBrainz, confirmed in Deezer or
  Apple Music, plus albums charting on Apple Music and Deezer);
- reviews: album reviews from critic outlets, each tied to one store-confirmed album;
- signals: chart positions, Last.fm listeners, Deezer fans, blog write-ups and
  Bandcamp's Album of the Day, used for the "On the radar" view.

State is kept in radar/state/ between runs so reviews build up over the month and
lookups aren't repeated. Run:  python radar/build.py --out site/data
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import time
import traceback
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import catalog  # noqa: E402
import describe  # noqa: E402
import feeds  # noqa: E402
import net  # noqa: E402
import outlets  # noqa: E402
import pages  # noqa: E402
from genres import Taxonomy  # noqa: E402
from text import contains, first_sentences, key, norm, score_in_text, title_match  # noqa: E402

ROOT = HERE.parent
STATE = HERE / "state"
WINDOW_DAYS = 35          # how far back releases and reviews are shown
REVIEW_KEEP_DAYS = 70     # how long review records are kept
MB_REFRESH_DAYS = 10      # MusicBrainz fills in late: re-read the newest days every run
REISSUE_DAYS = 180        # reviewed album released this long before the review = reissue
CLASSIC_DAYS = 365        # ...and this long before = a look back at an old album: left out
LIMITS = {"deezer_lookups": 2500, "apple_lookups": 120, "page_reads": 300, "wikipedia": 120, "lastfm": 1200}
RUN_MINUTES = 18          # stop new review/release lookups after this; the next run carries on
ENRICH_MINUTES = 7        # then this long for genres, descriptions and listener numbers

log_lines: list[str] = []


def log(msg: str) -> None:
    print(msg, flush=True)
    log_lines.append(msg)


def load(name: str, default):
    p = STATE / name
    if p.exists():
        try:
            return json.loads(p.read_text())
        except ValueError:
            pass
    return default


def save(name: str, data) -> None:
    STATE.mkdir(exist_ok=True)
    (STATE / name).write_text(json.dumps(data, ensure_ascii=False, indent=0, sort_keys=True))


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso_day(dt: str | None) -> str | None:
    return (dt or "")[:10] or None


class Budget:
    def __init__(self):
        self.used = {k: 0 for k in LIMITS}
        self.deadline = time.monotonic() + RUN_MINUTES * 60

    def take(self, k: str) -> bool:
        if self.used[k] >= LIMITS[k] or time.monotonic() > self.deadline:
            return False
        self.used[k] += 1
        return True


# ---------------------------------------------------------------- albums

class Albums:
    """Every album we know about, keyed by normalised artist + title."""

    def __init__(self):
        self.data: dict[str, dict] = load("albums.json", {})
        self.lookups: dict[str, dict] = load("lookups.json", {})  # "artist::title" -> {key|None, on}
        self.by_deezer = {str(a["deezer_id"]): k for k, a in self.data.items() if a.get("deezer_id")}

    def add(self, info: dict, **extra) -> str:
        k = key(info["artist"], info["title"])
        if info.get("deezer_id") and str(info["deezer_id"]) in self.by_deezer:
            k = self.by_deezer[str(info["deezer_id"])]
        cur = self.data.setdefault(k, {"artist": info["artist"], "title": info["title"], "first_seen": now().isoformat()})
        for f, v in {**info, **extra}.items():
            if v in (None, "", []):
                continue
            if f == "release_date" and cur.get("release_date") and cur.get("date_from") == "store" and extra.get("date_from") != "store":
                continue
            if f in ("tags", "store_genres"):
                cur[f] = list(dict.fromkeys((cur.get(f) or []) + list(v)))
            elif f not in cur or f in ("cover", "deezer_id", "deezer_url", "apple_url", "album_fans", "chart", "release_date", "date_from", "type", "label", "tracks"):
                cur[f] = v
        if cur.get("deezer_id"):
            self.by_deezer[str(cur["deezer_id"])] = k
        return k

    def confirm(self, artist: str, title: str, budget: Budget, retry_days: int = 4, apple: bool = True) -> str | None:
        """Album key for this pair once found in a store; cached, misses retried after a few days."""
        lk = key(artist, title)
        hit = self.lookups.get(lk)
        if hit and (hit.get("key") or (date.today() - date.fromisoformat(hit["on"])).days < retry_days):
            return hit.get("key")
        if lk in self.data and self.data[lk].get("cover"):
            return lk
        if not budget.take("deezer_lookups"):
            return None
        info = catalog.find(artist, title, apple=False)
        if not info and apple and budget.take("apple_lookups"):
            try:
                info = catalog.apple_find(artist, title)
            except Exception:  # noqa: BLE001
                info = None
        k = self.add(info, date_from="store", confirmed=True) if info else None
        self.lookups[lk] = {"key": k, "on": date.today().isoformat()}
        return k

    def save(self):
        save("albums.json", self.data)
        save("lookups.json", self.lookups)


# ---------------------------------------------------------------- reviews

def feed_items(url: str, pages_n: int = 1) -> list[dict]:
    items: list[dict] = []
    seen = set()
    for p in range(1, pages_n + 1):
        u = url if p == 1 else url + ("&" if "?" in url else "?") + f"paged={p}"
        try:
            got = feeds.parse(net.get(u, feeds.FEED_ACCEPT))
        except Exception as exc:  # noqa: BLE001
            if p == 1:
                raise
            log(f"  page {p} of {url}: {exc!r}"[:200])
            break
        new = [i for i in got if i.get("link") and i["link"] not in seen]
        if not new:
            break
        for i in new:
            seen.add(i["link"])
        items.extend(new)
    return items


def collect_reviews(albums: Albums, budget: Budget, status: list) -> dict:
    reviews: dict[str, dict] = load("reviews.json", {})
    cutoff = now() - timedelta(days=REVIEW_KEEP_DAYS)
    reviews = {u: r for u, r in reviews.items() if (r.get("date") or "9") >= cutoff.isoformat()[:10]}
    work: list[tuple[dict, dict]] = []
    for src in outlets.REVIEW_OUTLETS:
        t0 = time.monotonic()
        st = {"outlet": src["name"], "feed": src["feed"], "ok": False}
        try:
            items = feed_items(src["feed"], src.get("pages", 1))
            st.update(ok=True, items=len(items))
        except Exception as exc:  # noqa: BLE001
            st["error"] = repr(exc)[:200]
            status.append(st)
            log(f"feed failed: {src['name']}: {exc!r}"[:200])
            continue
        status.append(st)
        log(f"feed {src['name']}: {len(items)} items, {time.monotonic() - t0:.0f}s")
        for it in items:
            pub = it.get("published")
            if pub and pub < now() - timedelta(days=WINDOW_DAYS + 5):
                continue
            work.append((src, it))
    # Seed from the previous site's data once, so the month starts full.
    seed = ROOT / "site" / "data" / "releases.json"
    if not load("seeded.json", None) and seed.exists():
        by_name = {}
        for s in outlets.REVIEW_OUTLETS:
            by_name.setdefault(s["name"], s)
        alias = {"The Guardian Music": "The Guardian", "The Guardian album reviews": "The Guardian"}
        n = 0
        for rel in json.loads(seed.read_text()).get("releases", []):
            for r in rel.get("reviews", []):
                src = by_name.get(alias.get(r.get("source"), r.get("source")))
                if src and r.get("url") and r["url"] not in reviews:
                    pub = datetime.fromisoformat(r["published"]) if r.get("published") else None
                    work.append((src, {"title": "", "link": r["url"], "summary": r.get("blurb") or "", "published": pub, "categories": [], "seed": True}))
                    n += 1
        log(f"seeding {n} reviews from the previous site")
        save("seeded.json", {"on": date.today().isoformat()})

    counts: dict[str, dict] = {}
    for src, it in work:
        url = it["link"].split("#")[0]
        c = counts.setdefault(src["name"], {"new": 0, "matched": 0, "skipped": 0, "unconfirmed": 0})
        rec = reviews.get(url)
        if rec and (rec.get("album") or rec.get("reason") in ("not a review page", "not about one album", "not an album review", "live show")):
            if src.get("badge") and rec.get("album"):
                rec["badge"] = src["badge"]
            continue
        if rec and rec.get("tries", 0) >= 3:
            continue
        if time.monotonic() > budget.deadline:
            c["left_for_next_run"] = c.get("left_for_next_run", 0) + 1
            continue
        c["new"] += 1
        rec = rec or {"outlet": src["name"], "url": url, "weight": src.get("weight", 1.0)}
        rec["date"] = (it.get("published") or now()).isoformat()
        rec["headline"] = it.get("title") or rec.get("headline", "")
        if it.get("summary"):
            rec["quote"] = first_sentences(it["summary"], 240)
        if src.get("badge"):
            rec["badge"] = src["badge"]
        rec["tries"] = rec.get("tries", 0) + 1
        reviews[url] = rec
        why = outlets.skip_reason(src, it) if not it.get("seed") else None
        if why:
            rec["reason"] = why
            c["skipped"] += 1
            continue
        page = {}
        if budget.take("page_reads"):
            try:
                page = pages.read(net.get_text(url, tries=1, timeout=15), src.get("score_pattern"), src.get("score_scale", 10))
            except Exception as exc:  # noqa: BLE001
                page = {}
                rec["page_error"] = repr(exc)[:120]
        if not rec["headline"]:
            rec["headline"] = (page.get("meta") or {}).get("og:title", "")
            it["title"] = rec["headline"]
            if outlets.NOT_ONE_ALBUM.search(rec["headline"] or ""):
                rec["reason"] = "not about one album"
                continue
        if not rec.get("quote"):
            desc = (page.get("meta") or {}).get("description") or (page.get("meta") or {}).get("og:description")
            if desc:
                rec["quote"] = first_sentences(desc, 240)
        score = None
        if page.get("score") is not None:
            score = (page["score"], page["raw"])
        elif src.get("score_from_category"):
            score = outlets.category_score(it, src["score_from_category"])
        if not score:
            score = score_in_text(it.get("title", ""), it.get("summary", "")[:400])
        if score:
            rec["score"], rec["raw"] = score
        keywords = " ".join(page.get("keywords") or []).lower()
        pub = it.get("published")
        if "sunday review" in keywords or (src["name"] == "Pitchfork" and pub and (pub - timedelta(hours=5)).weekday() == 6):
            rec["sunday"] = True  # Pitchfork's Sunday Review looks back at a classic
        cands = outlets.candidates(src, it, page)
        found = None
        for i, (a, t, how) in enumerate(cands):
            k = albums.confirm(a, t, budget, apple=(i == 0))
            if k:
                found, rec["how"] = k, how
                break
        if not found:
            words = outlets.slug_words(url)
            lk = "slug::" + words
            hit = albums.lookups.get(lk)
            if hit and hit.get("key"):
                found = hit["key"]
            elif words and (not hit or (date.today() - date.fromisoformat(hit["on"])).days >= 4) and budget.take("deezer_lookups"):
                info = catalog.find_by_words(words, apple=budget.take("apple_lookups"))
                found = albums.add(info, date_from="store", confirmed=True) if info else None
                albums.lookups[lk] = {"key": found, "on": date.today().isoformat()}
            if found:
                rec["how"] = "address"
        major = src["name"] in ("Pitchfork", "The Guardian", "Rolling Stone", "NME", "Stereogum")
        if not found and major and cands and cands[0][2] in ("page data", "headline") and clean_pair(*cands[0][:2]):
            a, t, _ = cands[0]
            found = albums.add({"artist": a, "title": t}, confirmed=False)
            rec["how"] = "unconfirmed"
            c["unconfirmed"] += 1
        if found:
            rec["album"] = found
            rec.pop("reason", None)
            c["matched"] += 1
            albums.data[found].setdefault("review_tags", [])
            albums.data[found]["review_tags"] = list(dict.fromkeys(albums.data[found]["review_tags"] + [x for x in it.get("categories", []) if len(x) < 30]))
        else:
            rec["reason"] = "album not identified"
    for name, c in counts.items():
        log(f"reviews {name}: {c}")
    log(f"calls so far: {net.calls}")
    save("reviews.json", reviews)
    return reviews


def clean_pair(artist: str, title: str) -> bool:
    """Is this a believable artist and album name (used only when no store has the album)?"""
    if ":" in artist or len(norm(title)) < 2 or norm(title) in {"the", "a", "album", "review", "live"}:
        return False
    return not re.search(r"\b(?:story|book|film|documentary|soundtrack to|grand theft auto|tour|live at)\b", f"{artist} {title}", re.I)


# ---------------------------------------------------------------- releases

def collect_releases(albums: Albums, budget: Budget, status: list, today: date) -> None:
    days = load("mb_days.json", {})
    try:
        fresh = catalog.listenbrainz_fresh(WINDOW_DAYS)
        status.append({"source": "ListenBrainz fresh releases", "ok": True, "releases": len(fresh)})
        log(f"ListenBrainz: {len(fresh)} releases")
        lb: dict[str, list] = {}
        for r in fresh:
            if r["release_date"]:
                lb.setdefault(r["release_date"], []).append(r)
        for ds, rows in lb.items():
            have = {key(x["artist"], x["title"]): x for x in days.get(ds, [])}
            for r in rows:
                have[key(r["artist"], r["title"])] = {**have.get(key(r["artist"], r["title"]), {}), **r}
            days[ds] = list(have.values())
    except Exception as exc:  # noqa: BLE001
        status.append({"source": "ListenBrainz fresh releases", "ok": False, "error": repr(exc)[:150]})
        log(f"ListenBrainz failed: {exc!r}"[:200])
    mb_fail = 0
    for d in catalog.recent_days(today, 4):
        ds = d.isoformat()
        if mb_fail >= 2:
            break
        t0 = time.monotonic()
        try:
            have = {key(x["artist"], x["title"]): x for x in days.get(ds, [])}
            for r in catalog.musicbrainz_day(d):
                have.setdefault(key(r["artist"], r["title"]), r)
            days[ds] = list(have.values())
        except Exception as exc:  # noqa: BLE001
            mb_fail += 1
            log(f"MusicBrainz {ds}: {exc!r}"[:160])
        log(f"MusicBrainz {ds}: {len(days.get(ds, []))} releases, {time.monotonic() - t0:.0f}s")
    oldest = (today - timedelta(days=WINDOW_DAYS + 2)).isoformat()
    days = {d: v for d, v in days.items() if d >= oldest}
    save("mb_days.json", days)
    total = sum(len(v) for v in days.values())
    status.append({"source": "MusicBrainz", "ok": True, "releases": total})
    # Newest first, so a capped run still covers this week.
    confirmed = 0
    for ds in sorted(days, reverse=True):
        if time.monotonic() > budget.deadline:
            log(f"releases: time limit reached at {ds}; the next run carries on")
            break
        for r in sorted(days[ds], key=lambda x: -(x.get("listens") or 0)):
            k = albums.confirm(r["artist"], r["title"], budget, retry_days=3, apple=False)
            if not k and (r.get("listens") or 0) >= 25:
                # Not in Deezer yet, but people are already playing it: keep it with its archive cover.
                k = albums.add({"artist": r["artist"], "title": r["title"], "type": r["type"], "cover": r.get("caa_cover")},
                               date_from="musicbrainz", release_date=ds)
            if k:
                if r.get("listens"):
                    albums.data[k]["listens"] = r["listens"]
                confirmed += 1
                a = albums.data[k]
                a.setdefault("mbid", r.get("mbid"))
                a["tags"] = list(dict.fromkeys((a.get("tags") or []) + r.get("tags", [])))
                # MusicBrainz's day is the real first release; a store date far off means another edition.
                sd = a.get("release_date")
                if not sd or abs((date.fromisoformat(sd) - date.fromisoformat(ds)).days) > 3:
                    a["release_date"], a["date_from"] = ds, "musicbrainz"
                a["in_releases"] = True
    log(f"releases: {total} from ListenBrainz/MusicBrainz, {confirmed} kept")


def collect_charts(albums: Albums, status: list, today: date) -> None:
    for name, fn in (("Apple Music US", lambda: catalog.apple_chart("us")), ("Apple Music UK", lambda: catalog.apple_chart("gb")),
                     ("Deezer", catalog.deezer_chart)):
        try:
            rows = fn()
        except Exception as exc:  # noqa: BLE001
            status.append({"source": f"{name} chart", "ok": False, "error": repr(exc)[:150]})
            continue
        status.append({"source": f"{name} chart", "ok": True, "items": len(rows)})
        for r in rows:
            rd = r.get("release_date") or ""
            if len(rd) < 10 or (today - date.fromisoformat(rd[:10])).days > WINDOW_DAYS:
                continue
            pos = r.pop("chart_pos")
            k = albums.add(r, date_from="store", confirmed=True)
            a = albums.data[k]
            a["in_releases"] = True
            a.setdefault("signals", {})[f"chart:{name}"] = {"pos": pos, "on": today.isoformat()}


def collect_blogs(albums: Albums, status: list, today: date) -> dict[str, list]:
    """Posts from your blogs that name an album we know. Matched by artist and title both appearing."""
    known = []
    for k, a in albums.data.items():
        rd = a.get("release_date")
        if not rd or rd > (today + timedelta(days=60)).isoformat() or rd < (today - timedelta(days=WINDOW_DAYS + 30)).isoformat():
            continue
        t = norm(a["title"])
        if len(t) < 4 or t in {"live", "demo", "ep", "untitled", "home", "love", "intro"}:
            continue
        known.append((k, norm(a["artist"]), t))
    hits: dict[str, list] = {}
    for name, url in outlets.BLOG_OUTLETS.items():
        try:
            items = feed_items(url)
        except Exception as exc:  # noqa: BLE001
            status.append({"blog": name, "ok": False, "error": repr(exc)[:150]})
            continue
        status.append({"blog": name, "ok": True, "items": len(items)})
        for it in items:
            pub = it.get("published")
            if pub and pub < now() - timedelta(days=WINDOW_DAYS):
                continue
            text = norm(f"{it.get('title', '')} {it.get('summary', '')[:600]}")
            head = norm(it.get("title", ""))
            for k, a, t in known:
                if a and f" {a} " in f" {head} " and f" {t} " in f" {text} ":
                    hits.setdefault(k, []).append({"outlet": name, "url": it["link"], "headline": it.get("title", ""),
                                                   "date": (pub or now()).isoformat()})
    return hits


# ---------------------------------------------------------------- enrich

def enrich(albums: Albums, keys: list[str], budget: Budget, taxonomy: Taxonomy, today: date) -> None:
    lastfm_on = bool(describe.lastfm_key())
    artist_tags = load("artist_tags.json", {})
    for k in keys:
        a = albums.data[k]
        recent = a.get("release_date") and (today - date.fromisoformat(a["release_date"])).days <= 14
        stale = not a.get("lastfm_on") or (recent and a.get("lastfm_on") != today.isoformat())
        if lastfm_on and stale and budget.take("lastfm"):
            try:
                lf = describe.lastfm_album(a["artist"], a["title"])
                a["lastfm_on"] = today.isoformat()
                if lf:
                    a["lastfm"] = {x: lf[x] for x in ("listeners", "playcount", "url") if lf.get(x) is not None}
                    a["tags"] = list(dict.fromkeys((a.get("tags") or []) + lf.get("tags", [])))
                    if lf.get("wiki") and not a.get("description"):
                        a["description"] = {"text": lf["wiki"], "source": "Last.fm", "url": lf.get("url")}
            except Exception:  # noqa: BLE001
                pass
        an = norm(a["artist"])
        if lastfm_on and an not in artist_tags and budget.take("lastfm"):
            try:
                artist_tags[an] = describe.lastfm_artist_tags(a["artist"])
            except Exception:  # noqa: BLE001
                artist_tags[an] = []
        if a.get("deezer_id") and a.get("album_fans") is None and a.get("confirmed") and budget.take("deezer_lookups"):
            try:
                info = catalog._deezer_album({"id": a["deezer_id"]})
                for f in ("album_fans", "label", "tracks", "store_genres", "cover", "artist_id"):
                    if info.get(f) is not None:
                        a[f] = info[f] if f != "store_genres" else list(dict.fromkeys((a.get(f) or []) + info[f]))
            except Exception:  # noqa: BLE001
                pass
        if a.get("artist_id") and "artist_fans" not in a and budget.take("deezer_lookups"):
            a["artist_fans"] = catalog.deezer_artist_fans(a["artist_id"])
        tags = (a.get("store_genres") or []) + (a.get("tags") or []) + artist_tags.get(an, []) + (a.get("review_tags") or [])
        a["genres"], a["subgenres"] = taxonomy.classify(tags)
    save("artist_tags.json", artist_tags)


def add_descriptions(albums: Albums, keys: list[str], budget: Budget) -> None:
    for k in keys:
        a = albums.data[k]
        if a.get("description") or a.get("wiki_tried") or not budget.take("wikipedia"):
            continue
        a["wiki_tried"] = date.today().isoformat()
        try:
            d = describe.wikipedia(a["artist"], a["title"])
        except Exception:  # noqa: BLE001
            d = None
        if d:
            a["description"] = d


# ---------------------------------------------------------------- output

def our_score(revs: list[dict]) -> float | None:
    scored = [r for r in revs if r.get("score") is not None]
    if not scored:
        return None
    total = sum(r["score"] * r.get("weight", 1) for r in scored)
    weight = sum(r.get("weight", 1) for r in scored)
    # Pull gently toward 70 so one rave can't top the chart on its own.
    prior = 0.6
    return round((total + 70 * prior) / (weight + prior))


def radar_signals(a: dict, blogs: list[dict], picks: list[dict]) -> tuple[float, list[str]]:
    pts, why = 0.0, []
    for name, s in (a.get("signals") or {}).items():
        if name.startswith("chart:"):
            pts += 30 + 40 * (1 - s["pos"] / 100)
            why.append(f"#{s['pos']} on {name[6:]} top albums")
    lf = (a.get("lastfm") or {}).get("listeners") or 0
    if lf >= 2000:
        pts += min(45, 12 * math.log10(lf / 1000))
        why.append(f"{lf:,} Last.fm listeners")
    lb = a.get("listens") or 0
    if lb >= 25:
        pts += min(40, 14 * math.log10(lb / 10))
        why.append(f"{lb:,} plays on ListenBrainz")
    fans = a.get("album_fans") or 0
    if fans >= 50:
        pts += min(30, 10 * math.log10(fans / 10))
        why.append(f"{fans:,} Deezer saves")
    af = a.get("artist_fans") or 0
    if af >= 20000:
        pts += min(20, 6 * math.log10(af / 5000))
    outlets_seen = sorted({b["outlet"] for b in blogs})
    if outlets_seen:
        pts += 18 * len(outlets_seen)
        why.append("Written up by " + ", ".join(outlets_seen[:3]) + ("…" if len(outlets_seen) > 3 else ""))
    for p in picks:
        pts += 30
        why.append(f"{p['badge']} ({p['outlet']})")
    return round(pts, 1), why


def album_id(k: str) -> str:
    return hashlib.sha1(k.encode()).hexdigest()[:10]


def build_output(albums: Albums, reviews: dict, blogs: dict, today: date) -> dict:
    by_album: dict[str, list] = {}
    for r in reviews.values():
        if r.get("album"):
            by_album.setdefault(r["album"], []).append(r)
    start = (today - timedelta(days=WINDOW_DAYS)).isoformat()
    out = []
    for k, a in albums.data.items():
        revs = sorted(by_album.get(k, []), key=lambda r: r["date"])
        rd = a.get("release_date")
        reissue = bool(rd and revs and (date.fromisoformat(revs[0]["date"][:10]) - date.fromisoformat(rd)).days > REISSUE_DAYS)
        if revs and all(r.get("sunday") for r in revs) and (reissue or not rd):
            continue  # Pitchfork's Sunday Review looks back at a classic
        if rd and revs and (date.fromisoformat(revs[0]["date"][:10]) - date.fromisoformat(rd)).days > CLASSIC_DAYS:
            continue  # an old album, not new music
        major = [r for r in revs if r["outlet"] != "Bandcamp Daily"]
        picks = [{"badge": r["badge"], "outlet": r["outlet"], "url": r["url"]} for r in revs if r.get("badge")]
        recent_review = any(r["date"][:10] >= start for r in major)
        recent_release = bool(rd and start <= rd <= (today + timedelta(days=1)).isoformat())
        if not (recent_review or (recent_release and (a.get("confirmed") or a.get("listens")))):
            continue
        a_blogs = blogs.get(k, [])
        radar, why = radar_signals(a, a_blogs, [p for p in picks if p["outlet"] == "Bandcamp Daily"])
        if not major and not a_blogs and radar < 1 and not a.get("in_releases"):
            continue
        desc = a.get("description")
        if not desc:
            first = next((r for r in major if r.get("quote") and len(r["quote"]) > 60), None)
            if first:
                desc = {"text": first["quote"], "source": first["outlet"], "url": first["url"], "from_review": True}
        out.append({
            "id": album_id(k),
            "artist": a["artist"], "title": a["title"], "type": a.get("type") or "Album",
            "release_date": rd, "reissue": reissue,
            "cover": a.get("cover"), "label": a.get("label"),
            "links": {x: a.get(y) for x, y in (("apple", "apple_url"), ("deezer", "deezer_url"), ("lastfm", None)) if y and a.get(y)} | (
                {"lastfm": a["lastfm"]["url"]} if (a.get("lastfm") or {}).get("url") else {}),
            "genres": a.get("genres") or [], "subgenres": a.get("subgenres") or [],
            "description": desc,
            "score": our_score(major),
            "reviews": [{f: r.get(f) for f in ("outlet", "url", "date", "score", "raw", "quote", "badge", "headline")} for r in major],
            "blogs": a_blogs,
            "radar": radar, "radar_why": why,
            "first_review": major[0]["date"] if major else None,
            "confirmed": bool(a.get("confirmed") or a.get("listens")),
            "on_streaming": bool(a.get("confirmed")),
            "listeners": (a.get("lastfm") or {}).get("listeners"),
        })
    out.sort(key=lambda x: (x["release_date"] or "", x["radar"]), reverse=True)
    return {"generated_at": now().isoformat(), "window_days": WINDOW_DAYS, "albums": out,
            "outlets": sorted({s["name"] for s in outlets.REVIEW_OUTLETS}), "blogs": sorted(outlets.BLOG_OUTLETS)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "site" / "data"))
    args = ap.parse_args()
    started = time.monotonic()
    net.HARD_DEADLINE = started + (RUN_MINUTES + ENRICH_MINUTES + 6) * 60
    today = now().date()
    status: list = []
    budget = Budget()
    albums = Albums()
    taxonomy = Taxonomy(ROOT / "config" / "genres.json")
    steps = [
        ("reviews", lambda: collect_reviews(albums, budget, status)),
        ("charts", lambda: collect_charts(albums, status, today)),
        ("releases", lambda: collect_releases(albums, budget, status, today)),
    ]
    results = {}
    for name, fn in steps:
        t0 = time.monotonic()
        try:
            results[name] = fn()
        except Exception:  # noqa: BLE001
            log(f"step {name} failed:\n{traceback.format_exc()}")
        log(f"step {name}: {time.monotonic() - t0:.0f}s")
        albums.save()
    reviews = results.get("reviews") or load("reviews.json", {})
    blogs = {}
    try:
        blogs = collect_blogs(albums, status, today)
    except Exception:  # noqa: BLE001
        log(f"blogs failed:\n{traceback.format_exc()}")
    data = build_output(albums, reviews, blogs, today)
    keys = [k for k in albums.data if album_id(k) in {x["id"] for x in data["albums"]}]
    # Reviewed and charting albums first, so a capped run spends its budget where it shows.
    reviewed = {r["album"] for r in reviews.values() if r.get("album")}
    keys.sort(key=lambda k: albums.data[k].get("release_date") or "", reverse=True)
    keys.sort(key=lambda k: (k not in reviewed, not albums.data[k].get("signals")))
    t0 = time.monotonic()
    budget.deadline = max(budget.deadline, t0) + ENRICH_MINUTES * 60 if t0 > budget.deadline else budget.deadline + ENRICH_MINUTES * 60
    enrich(albums, keys, budget, taxonomy, today)
    add_descriptions(albums, [k for k in keys if k in reviewed or albums.data[k].get("signals")], budget)
    log(f"step enrich: {time.monotonic() - t0:.0f}s")
    albums.save()
    data = build_output(albums, reviews, blogs, today)
    data["genres"] = taxonomy.tree
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "radar.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    summary = {
        "generated_at": data["generated_at"], "seconds": round(time.monotonic() - started),
        "albums": len(data["albums"]), "reviewed": sum(1 for a in data["albums"] if a["reviews"]),
        "with_cover": sum(1 for a in data["albums"] if a["cover"]),
        "budget": budget.used, "calls": net.calls, "failures": net.failures, "sources": status, "log": log_lines[-200:],
        "lastfm": bool(describe.lastfm_key()),
    }
    (out / "status.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    log(json.dumps({k: v for k, v in summary.items() if k not in ("sources", "log")}))


if __name__ == "__main__":
    main()
