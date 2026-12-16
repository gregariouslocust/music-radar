"""Collect new releases, reviews and buzz, merge them, score them, and write
site/data/releases.json for the web page.

Run:  python collector/collect.py
      python collector/collect.py --offline   (skip the network, just re-score saved data)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import feeds  # noqa: E402
import musicbrainz  # noqa: E402
from genres import Taxonomy  # noqa: E402
from parse import extract_score, mentions, norm, release_key, split_headline  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "site" / "data" / "releases.json"
STATUS = ROOT / "site" / "data" / "status.json"
KEEP_DAYS = 120          # releases older than this drop off
KEEP_UNNOTED_DAYS = 31   # releases with no tags and no coverage drop off sooner
PRIOR_SCORE = 70.0       # our score leans toward this when there is only one review
PRIOR_WEIGHT = 0.5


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
            r["date"] = fields.get("date") or r.get("date")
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
        status.append({"name": "MusicBrainz", "ok": True, "items": len(found)})
    except Exception as exc:  # keep going if one source fails
        status.append({"name": "MusicBrainz", "ok": False, "error": str(exc)[:200]})


def collect_feed(store: Store, src: dict, news: list, status: list, items: list[dict] | None = None) -> None:
    try:
        if items is None:
            items = feeds.parse(feeds.fetch(src["url"]))
    except Exception as exc:
        status.append({"name": src["name"], "ok": False, "error": str(exc)[:200]})
        return
    matched = 0
    for it in items:
        published = (it["published"] or datetime.now(timezone.utc)).replace(microsecond=0).isoformat()
        if src["kind"] == "review":
            pair = split_headline(it["title"])
            if not pair:
                continue
            artist, title = pair
            r = store.upsert(artist, title, date=None, first_seen=published, tags=it["categories"], genre_hint=src.get("genre"))
            if not r.get("date"):
                r["date"] = published[:10]
            score = extract_score(it["title"], it["summary"])
            add_once(r["reviews"], {
                "source": src["name"],
                "url": it["link"],
                "published": published,
                "score": score[0] if score else None,
                "raw": score[1] if score else None,
                "weight": src.get("weight", 1.0),
            })
            matched += 1
        else:
            news.append({"source": src["name"], "url": it["link"], "title": it["title"], "published": published,
                         "text": norm(it["title"] + " " + it["summary"]), "tags": it["categories"], "genre": src.get("genre")})
            matched += 1
    status.append({"name": src["name"], "ok": True, "items": len(items), "used": matched})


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
        if d < cutoff:
            continue
        noted = r["tags"] or r["reviews"] or r["buzz"]
        if not noted and d < cutoff_unnoted:
            continue
        hint = (r.get("hints") or [None])[0]
        r["genres"], r["subgenres"] = taxonomy.classify(r["tags"], hint)
        r["score"] = our_score(r["reviews"])
        r["review_count"] = sum(1 for x in r["reviews"] if x.get("score") is not None)
        r["coverage"] = len(r["reviews"]) + len(r["buzz"])
        r["tags"] = r["tags"][:12]
        out.append(r)
    out.sort(key=lambda r: ((r.get("date") or r["first_seen"])[:10], r["coverage"]), reverse=True)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="skip the network and only re-score saved data")
    args = ap.parse_args()

    sources = json.loads((ROOT / "config" / "sources.json").read_text())
    taxonomy = Taxonomy(ROOT / "config" / "genres.json")
    old = json.loads(DATA.read_text()).get("releases", []) if DATA.exists() else []
    store = Store(old)
    status: list[dict] = []
    news: list[dict] = []

    if not args.offline:
        collect_musicbrainz(store, sources.get("musicbrainz", {}), status)
        for src in sources["feeds"]:
            if src.get("enabled", True):
                collect_feed(store, src, news, status)
    buzz_hits = attach_buzz(store, news)
    releases = finalize(store, taxonomy, date.today())

    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text(json.dumps({
        "generated_at": now_iso(),
        "genres": taxonomy.tree,
        "releases": releases,
    }, separators=(",", ":"), ensure_ascii=False))
    STATUS.write_text(json.dumps({"generated_at": now_iso(), "buzz_matches": buzz_hits, "sources": status}, indent=2))
    ok = sum(1 for s in status if s["ok"])
    print(f"{len(releases)} releases saved; {ok}/{len(status)} sources OK; {buzz_hits} buzz matches")
    for s in status:
        if not s["ok"]:
            print(f"  ! {s['name']}: {s['error']}")


if __name__ == "__main__":
    main()
