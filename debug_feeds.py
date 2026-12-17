import sys
sys.path.insert(0, "collector")
import feeds
URLS = """https://consequence.net/category/reviews/album-reviews/feed/
https://consequence.net/feed/
https://www.thelineofbestfit.com/feeds/reviews
https://www.clashmusic.com/feed/
https://diymag.com/feed
https://thequietus.com/feed
https://thequietus.com/reviews/feed/
https://www.independent.co.uk/arts-entertainment/music/reviews/rss
https://www.popmatters.com/category/music-reviews/feed
https://www.popmatters.com/feed
https://www.musicomh.com/reviews/albums/feed
https://www.musicomh.com/feed
https://beatsperminute.com/category/reviews/album-reviews/feed/
https://www.theskinny.co.uk/music/reviews/albums/rss
https://www.loudandquiet.com/feed/
https://www.slantmagazine.com/music/feed/
https://exclaim.ca/music/reviews/rss
https://www.pastemagazine.com/music/reviews/rss
https://www.spin.com/feed/
https://www.undertheradarmag.com/reviews/rss
https://www.brooklynvegan.com/feed/
https://www.npr.org/rss/rss.php?id=1039
https://www.nytimes.com/svc/collections/v1/publish/https://www.nytimes.com/section/arts/music/rss.xml
https://rss.nytimes.com/services/xml/rss/nyt/Music.xml
https://www.theguardian.com/music+tone/albumreview/rss
https://www.uncut.co.uk/reviews/album/feed/
https://www.loudersound.com/feeds/all
https://www.kerrang.com/feed.rss
https://www.thefader.com/feed
https://hiphopdx.com/rss
https://www.hotnewhiphop.com/rss/reviews.xml
https://www.xxlmag.com/feed/
https://www.allmusic.com/rss
https://www.factmag.com/feed/
https://www.residentadvisor.net/xml/review-albums.xml
https://ra.co/xml/review-albums.xml
https://www.treblezine.com/feed/
https://www.tinymixtapes.com/rss
https://www.avclub.com/rss
https://www.vulture.com/rss/music/index.xml
https://pitchfork.com/feed/feed-album-reviews/rss""".split()
for u in URLS:
    try:
        raw = feeds.fetch(u, "application/rss+xml, application/atom+xml, application/xml, text/xml")
        items = feeds.parse(raw)
        rv = [i["title"] for i in items if "review" in (i["title"] + " " + " ".join(i["categories"])).lower()]
        print(f"OK {u} items={len(items)} reviewish={len(rv)}")
        for t in (rv or [i["title"] for i in items])[:4]:
            print("    ", t[:100])
    except Exception as e:
        print(f"FAIL {u} {str(e)[:100]}")
