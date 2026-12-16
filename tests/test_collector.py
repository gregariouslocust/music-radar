import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "collector"))

import collect  # noqa: E402
import feeds  # noqa: E402
from genres import Taxonomy  # noqa: E402
from musicbrainz import to_release  # noqa: E402
from parse import extract_score, split_headline  # noqa: E402

FIX = ROOT / "tests" / "fixtures"


def test_split_headline_variants():
    assert split_headline("Album Review: Wet Leg – Moisturizer") == ("Wet Leg", "Moisturizer")
    assert split_headline("Turnstile's 'Never Enough' Is a Hardcore Triumph") == ("Turnstile", "Never Enough")
    assert split_headline("Bon Iver: SABLE, fABLE") == ("Bon Iver", "SABLE, fABLE")
    assert split_headline("Clipse – ‘Let God Sort Em Out’ review: a stunning return") == ("Clipse", "Let God Sort Em Out")
    assert split_headline("Some general opinion column") is None


def test_extract_score():
    assert extract_score("Rating: 8/10") == (80.0, "8/10")
    assert extract_score("3.5 out of 5") == (70.0, "3.5 out of 5")
    assert extract_score("★★★★½ Big riffs")[0] == 90.0
    assert extract_score("Score: 7.4")[0] == 74.0
    assert extract_score("released in 2026, 12 tracks") is None


def test_taxonomy():
    tax = Taxonomy(ROOT / "config" / "genres.json")
    assert tax.classify(["atmospheric black metal"]) == (["Metal"], ["Black Metal"])
    assert tax.classify(["deep house", "ambient"]) == (["Electronic"], ["House", "Ambient"])
    assert tax.classify(["hip hop"]) == (["Hip-Hop"], [])
    assert tax.classify([], hint="Jazz") == (["Jazz"], [])


def test_musicbrainz_mapping():
    group = {"id": "abc", "title": "Moisturizer", "primary-type": "Album", "first-release-date": "2026-12-11",
             "artist-credit": [{"name": "Wet Leg", "joinphrase": ""}], "tags": [{"name": "indie rock", "count": 3}]}
    assert to_release(group)["artist"] == "Wet Leg"
    assert to_release({**group, "secondary-types": ["Compilation"]}) is None


def test_end_to_end_merge_and_score():
    store = collect.Store([])
    store.upsert("Wet Leg", "Moisturizer", type="Album", date="2026-12-11", tags=["indie rock"], musicbrainz_id="abc")
    status, news = [], []
    collect.collect_feed(store, {"name": "Reviews", "kind": "review", "weight": 1.5}, news, status,
                         items=feeds.parse((FIX / "reviews.xml").read_bytes()))
    collect.collect_feed(store, {"name": "News", "kind": "news"}, news, status,
                         items=feeds.parse((FIX / "news.xml").read_bytes()))
    assert collect.attach_buzz(store, news) == 1
    out = collect.finalize(store, Taxonomy(ROOT / "config" / "genres.json"), date(2026, 12, 16))
    wl = next(r for r in out if r["artist"] == "Wet Leg")
    assert wl["date"] == "2026-12-11"           # MusicBrainz date kept
    assert wl["genres"] == ["Rock"] and "Indie Rock" in wl["subgenres"]
    assert wl["review_count"] == 1 and len(wl["buzz"]) == 1
    assert 70 < wl["score"] < 80                # 80 pulled slightly toward the prior
    ts = next(r for r in out if r["artist"] == "Turnstile")
    assert ts["genres"] == ["Rock"] and ts["subgenres"] == ["Punk"]
    assert len(out) == 2
