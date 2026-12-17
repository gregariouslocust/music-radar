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


def test_review_page_metadata():
    import reviews
    page = '''<html><head><script type="application/ld+json">{"@context":"https://schema.org","@graph":[
      {"@type":"WebPage"},{"@type":"Review","reviewRating":{"@type":"Rating","ratingValue":"8.4","bestRating":"10"},
       "itemReviewed":{"@type":"MusicAlbum","name":"Moisturizer","byArtist":{"@type":"MusicGroup","name":"Wet Leg"}}}]}
    </script></head></html>'''
    assert reviews.from_html(page) == {"score": 84.0, "raw": "8.4/10", "title": "Moisturizer", "artist": "Wet Leg"}
    stars = '<script type="application/ld+json">{"@type":"Review","reviewRating":{"ratingValue":4}}</script>'
    assert reviews.from_html(stars)["score"] == 80.0
    assert reviews.from_html("<html>no data</html>") is None


def test_headline_verbs_and_known_match():
    assert split_headline("Willi Carlisle Says Life Is a Joke on the Brilliant ‘Universal Bubba’") == ("Willi Carlisle", "Universal Bubba")
    assert split_headline("‘Some Score: The Album’ Is All Over the Place") is None
    store = collect.Store([])
    store.upsert("U2", "Carnaval de Luz", musicbrainz_id="x", date="2026-12-12")
    assert collect.match_known(store, "U2 Sound Revitalized on ‘Carnaval de Luz’")["artist"] == "U2"


def test_broken_xml_is_repaired():
    items = feeds.parse(b"<rss><channel><item><title>Rock & Roll &nbsp;&mdash; yes</title><link>u</link></item></channel></rss>")
    assert items[0]["title"] == "Rock & Roll — yes"


def test_scores_from_page_markup():
    import reviews
    nme = '<div aria-label="Rated 4 out of 5" class="x" role="img"><svg class="lucide-star"></svg></div>'
    assert reviews.from_html(nme)["score"] == 80.0
    star = '<div class="c-svg article-review__star--active"></div>'
    rs = ('<div class="article-review article-review__stars lrv-u-flex">' + star * 3 +
          '<div class="c-svg article-review__star--half"></div><div class="c-svg article-review__star"></div></div>')
    assert reviews.from_html(rs)["score"] == 70.0
    pf = ('<script type="application/ld+json">{"@type":"Review","itemReviewed":{"@type":"MusicRecording","name":"Don Toliver: NITROUS"}}</script>'
          '<script>window.x={"rating":5.7,"recircs":[]}</script>')
    got = reviews.from_html(pf, r'"rating":\s*([0-9]+(?:\.[0-9])?)\b', 10)
    assert got == {"title": "NITROUS", "artist": "Don Toliver", "score": 57.0, "raw": "5.7/10"}


def test_deezer_enrichment(monkeypatch):
    import deezer
    store = collect.Store([])
    r = store.upsert("Wet Leg", "Moisturizer", date=None)
    r["date"], r["date_source"] = "2026-12-16", "review"
    monkeypatch.setattr(deezer, "find_album", lambda a, t, i=None: {
        "cover": "https://x/cover.jpg", "release_date": "2026-12-11", "record_type": "album",
        "genres": ["Alternative"], "fans": 12000, "deezer_url": "https://deezer/a"})
    status = []
    collect.enrich_deezer(store, {}, status)
    assert r["date"] == "2026-12-11" and r["date_source"] == "release"
    assert r["cover"] and r["fans"] == 12000 and "Alternative" in r["tags"]
    assert status[0]["used"] == 1


def test_blurb():
    long = "First sentence here that is long enough to count as a real sentence for us. " * 5
    b = collect.blurb(long)
    assert len(b) <= 240 and b.endswith(".")
    assert collect.blurb("Short dek. The post X appeared first on Y.") == "Short dek."


def test_headline_releases_and_pending(monkeypatch):
    from parse import release_from_headline as f
    assert f("Hot Joy Announce Debut Album Passing Day: Hear “Mean Again”")[:2] == ("Hot Joy", "Passing Day")
    assert f("Fontaines D.C. announce new album ‘Dopamine Chamber,’ share ‘Marianne’")[1] == "Dopamine Chamber"
    assert f("Oren Ambarchi – Prophetic Perfect Tense") == ("Oren Ambarchi", "Prophetic Perfect Tense", "dash")
    assert f("2hollis – “Bounce”") is None
    assert f("The 10 Best Country Albums Of 2026") is None
    import deezer
    from datetime import date
    store = collect.Store([])
    pending = {}
    news = [{"title": "Oren Ambarchi – Prophetic Perfect Tense", "url": "u1", "source": "The Quietus", "published": "2026-12-15T00:00:00+00:00"},
            {"title": "Fine – Sometimes i rush", "url": "u2", "source": "GvB", "published": "2026-12-15T00:00:00+00:00"}]
    assert collect.find_blog_releases(news, pending) == 2
    answers = {"Prophetic Perfect Tense": {"record_type": "album", "release_date": "2026-12-12", "fans": 3000, "cover": "c", "genres": []},
               "Sometimes i rush": {"record_type": "single", "release_date": "2026-12-12"}}
    monkeypatch.setattr(deezer, "find_album", lambda a, t, i=None: answers.get(t))
    status = []
    collect.confirm_pending(store, pending, {}, status, date(2026, 12, 16))
    r = store.by_key[collect.release_key("Oren Ambarchi", "Prophetic Perfect Tense")]
    assert r["date"] == "2026-12-12" and r["buzz"][0]["source"] == "The Quietus"
    assert len(store.all()) == 1 and status[0]["used"] == 1


def test_apple_fallback_for_covers(monkeypatch):
    import apple
    import deezer
    from datetime import date
    store = collect.Store([])
    r = store.upsert("Tom Mudd", "Cord Collisions")
    r["deezer_checked"] = True  # an old miss: should be retried
    monkeypatch.setattr(deezer, "find_album", lambda a, t, i=None: None)
    monkeypatch.setattr(apple, "find_album", lambda a, t: {"cover": "https://a/600x600bb.jpg", "release_date": "2026-12-05", "genres": ["Electronic"], "apple_url": "https://music.apple.com/x"})
    status = []
    collect.enrich_deezer(store, {}, status, date(2026, 12, 16))
    assert r["cover"].endswith("600x600bb.jpg") and r["date"] == "2026-12-05" and r["apple_url"]
    assert status[0]["apple_covers"] == 1


def test_loose_title_match():
    from parse import artist_match, title_match
    assert title_match("Grand Theft Auto VI: Original Score", "Grand Theft Auto 6: Original Score")
    assert title_match("WOR$T MAN IN AMERICA", "Wor$t Man In America")
    assert title_match("Moisturizer (Deluxe Edition)", "Moisturizer")
    assert not title_match("Computer World (Remastered)", "Ralf & Florian")
    assert not title_match("Live", "Alive in Paris")
    assert artist_match("Slayyyter", "Slayyyter") and not artist_match("Michael Hunter", "Justice")


def test_retrospective_skipped_and_review_art():
    import reviews
    page = ('<meta property="og:image" content="https://img/cover.jpg">'
            '<script type="application/ld+json">{"@type":"Review","thumbnailUrl":"https://img/thumb.jpg",'
            '"itemReviewed":{"@type":"MusicRecording","name":"Wet Leg: Moisturizer"}}</script>')
    assert reviews.from_html(page)["image"] == "https://img/thumb.jpg"
    store = collect.Store([])
    items = [{"title": "Kraftwerk: Ralf & Florian", "link": "u1", "categories": [], "published": None,
              "summary": "Each Sunday, Pitchfork takes an in-depth look at a significant album from the past."},
             {"title": "Wet Leg – Moisturizer", "link": "u2", "categories": [], "published": None, "summary": "Great."}]
    collect.collect_feed(store, {"name": "P", "kind": "review"}, [], [], items=items)
    assert [r["artist"] for r in store.all()] == ["Wet Leg"]


def test_picks_and_upcoming(monkeypatch):
    from datetime import date
    import apple
    import deezer
    store = collect.Store([])
    items = [{"title": "Album Of The Week: Gilla Band Pugnello", "link": "s1", "summary": "Loud.", "published": None,
              "categories": ["Album Of The Week", "Reviews", "Gilla Band"]}]
    collect.collect_picks(store, {"name": "SG AOTW", "outlet": "Stereogum", "badge": "Album of the Week", "is_review": True}, [], items=items)
    r = store.by_key[collect.release_key("Gilla Band", "Pugnello")]
    assert r["picks"][0]["badge"] == "Album of the Week" and r["reviews"][0]["source"] == "Stereogum"
    assert collect.rank_points(r) > collect.rank_points({"reviews": [{"score": 80}], "buzz": []})
    pending = {}
    collect.find_blog_releases([{"title": "Allison Lorenzen Announces New Album Vessyl: Hear “Half Life”", "url": "n1",
                                 "source": "Stereogum", "published": "2026-12-15T00:00:00+00:00"}], pending)
    monkeypatch.setattr(deezer, "find_album", lambda a, t, i=None: None)
    monkeypatch.setattr(apple, "find_album", lambda a, t: {"record_type": "album", "release_date": "2027-03-05", "cover": "c", "apple_url": "u"})
    collect.confirm_pending(store, pending, {}, [], date(2026, 12, 16))
    up = collect.upcoming_list(pending, date(2026, 12, 16))
    assert up[0]["title"] == "Vessyl" and up[0]["date"] == "2027-03-05"


def test_outlet_headlines_and_coverage():
    from parse import release_from_headline as f
    assert f("Wednesday share new song \u201cElderberry Wine\u201d from new album Bleeds") == ("Wednesday", "Bleeds", "named")
    assert f("Ros\u00eda unveils third album, Lux")[1] == "Lux"
    assert f("Song from the album of the year") is None
    import collect
    collect.OUTLETS.clear()
    collect.OUTLETS.update({"Pitchfork": "Pitchfork", "Pitchfork news": "Pitchfork", "Stereogum": "Stereogum"})
    try:
        r = {"picks": [{"outlet": "Pitchfork", "url": "p"}], "reviews": [{"source": "Pitchfork", "url": "r"}],
             "buzz": [{"source": "Pitchfork news", "url": "n"}, {"source": "Stereogum", "url": "s"}, {"source": "Brooklyn Vegan", "url": "b"}]}
        names = [o["name"] for o in collect.outlet_list(r)]
        assert names == ["Pitchfork", "Stereogum"]
    finally:
        collect.OUTLETS.clear()


def test_looks_like_review():
    f = collect.looks_like_review
    assert f({"title": "King Gizzard and the Lizard Wizard: Entropy review \u2013 wild ride", "categories": []})
    assert f({"title": "Big Thief \u2013 Double Infinity", "categories": ["Album Review"]})
    assert not f({"title": "Olivia Rodrigo live review \u2013 Wembley", "categories": []})
    assert not f({"title": "Wicked: For Good review \u2013 a musical", "categories": []})
    assert not f({"title": "Artist announces new album", "categories": ["News"]})
