"""Offline tests for the parts of the collector that decide which album a review is about."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import outlets  # noqa: E402
import pages  # noqa: E402
from text import artist_match, key, norm, score_in_text, title_match  # noqa: E402

SRC = {s["name"] + ("/" + s["badge"] if s.get("badge") else ""): s for s in outlets.REVIEW_OUTLETS}


def pairs(src, title, link="https://example.com/x", cats=(), og=None):
    page = {"meta": {"og:title": og}} if og else {}
    return [(a, t) for a, t, _ in outlets.candidates(src, {"title": title, "link": link, "categories": list(cats)}, page)]


def test_norm_and_match():
    assert norm("Fontaines D.C.") == norm("Fontaines DC")
    assert artist_match("Fontaines D.C.", "fontaines dc")
    assert title_match("VI", "6") and title_match("The Universal Bubba", "Universal Bubba")
    assert not title_match("Romance", "Skinty Fia")
    assert key("Beyoncé", "Cowboy Carter (Deluxe Edition)") == key("Beyonce", "Cowboy Carter")


def test_headline_formats():
    assert ("Justice", "Grand Theft Auto 6: Original Score") in pairs(SRC["NME"], "Justice – ‘Grand Theft Auto 6: Original Score’ review: vibey escapism")
    assert ("Slayyyter", "Worst Man in America") in pairs(SRC["The Guardian"], "Slayyyter: Worst Man in America review – a breakout")
    assert ("Ween", "Boognish Provides") in pairs(SRC["Pitchfork"], "Boognish Provides", "https://pitchfork.com/reviews/albums/ween-boognish-provides/", og="Ween: Boognish Provides")
    assert ("King Gizzard & The Lizard Wizard", "Entropy") in pairs(SRC["Stereogum/Album of the Week"], "Album Of The Week: King Gizzard & The Lizard Wizard Entropy",
                                                                    cats=["Album Of The Week", "King Gizzard & The Lizard Wizard"])
    assert ("Willi Carlisle", "Universal Bubba") in pairs(SRC["Rolling Stone"], "Willi Carlisle Says Life Is a Joke on the Brilliant ‘Universal Bubba’",
                                                         "https://www.rollingstone.com/music/music-album-reviews/willi-carlisle-the-universal-bubba-1235653832/",
                                                         ["Album Reviews", "Music", "Willi Carlisle"])
    assert ("Party Dozen", "21 Bum Salute") in pairs(SRC["Beats Per Minute"], "Album Review: Party Dozen – 21 Bum Salute")
    assert ("Offset", "GMFU") in pairs(SRC["RapReviews"], "Offset :: GMFU")
    assert ("Seid", "Dystopolis") in pairs(SRC["Angry Metal Guy"], "Seid – Dystopolis Review")


def test_slug_words():
    assert outlets.slug_words("https://www.theguardian.com/music/2026/dec/04/king-gizzard-and-the-lizard-wizard-entropy-review") == "king gizzard and the lizard wizard entropy"
    assert outlets.slug_words("https://www.rollingstone.com/music/music-album-reviews/slayyyter-worst-man-in-america-album-review-1235669767/") == "slayyyter worst man in america"


def test_skips_non_album_posts():
    skip = lambda title, link="https://x.com/reviews/albums/a", cats=(): outlets.skip_reason({"path": ""}, {"title": title, "link": link, "categories": list(cats)})
    assert skip("Roundtable Discussion: A Review of Ariana Grande’s ‘petal’")
    assert skip("Five we missed: A circumcision mass, a toy piano and a can of worms")
    assert skip("DIY’s Albums of the Year 2026")
    assert skip("Pretty Lights Get Lit", "https://www.popmatters.com/pretty-lights-concert-2026", ["Music", "Events"])
    assert skip("Fontaines D.C. prove they’re only just getting started", "https://diymag.com/review/live/fontaines-dc-the-o2-london", ["Reviews", "Live Reviews"])
    assert not skip("Keo Reimagine Back-to-Basics Alt Rock on Debut LP", "https://www.popmatters.com/keo-put-a-smile-on-for-me", ["Music Reviews"])


def test_scores():
    assert score_in_text("Rating: ★★★★☆")[0] == 80
    assert score_in_text("8.1/10")[0] == 81
    page = '<script type="application/ld+json">{"@type":"Review","reviewRating":{"ratingValue":"4","bestRating":"5"},"itemReviewed":{"@type":"MusicAlbum","name":"Romance","byArtist":{"name":"Fontaines D.C."}}}</script>'
    got = pages.read(page)
    assert got["score"] == 80 and got["ld_artist"] == "Fontaines D.C." and got["ld_title"] == "Romance"
    assert pages.read('x "rating": 7.6, y', r'"rating":\s*([0-9]+(?:\.[0-9])?)\b', 10)["score"] == 76
