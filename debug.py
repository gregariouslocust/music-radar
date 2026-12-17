import json, re, sys, time, urllib.request, urllib.parse
sys.path.insert(0, "collector")
import feeds
for name, url in [("BC", "https://daily.bandcamp.com/feed"), ("PF", "https://pitchfork.com/feed/feed-album-reviews/rss"), ("SG", "https://www.stereogum.com/category/album-of-the-week/feed/"), ("PFBNM", "https://pitchfork.com/feed/reviews/best/albums/rss")]:
    try:
        items = feeds.parse(feeds.fetch(url))
        for it in items[:40]:
            print(name, "|", it["title"], "|", it["categories"][:6], "|", it["link"])
    except Exception as e:
        print(name, "ERR", e)
items = feeds.parse(feeds.fetch("https://pitchfork.com/feed/feed-album-reviews/rss"))
for it in items[:6]:
    page = feeds.fetch(it["link"], "text/html").decode("utf-8", "replace")
    m = [x.group(0) for x in re.finditer(r'.{0,80}(?:[Bb]est ?[Nn]ew ?(?:[Mm]usic|[Aa]lbum|[Rr]eissue)|isBNM|bnm).{0,80}', page)][:3]
    print("PFPAGE", it["title"], m)
    time.sleep(1)
for a, t in [("Fontaines D.C.", "Dopamine Chamber"), ("Hot Joy", "Passing Day"), ("Allison Lorenzen", "Vessyl"), ("Shudder To Think", "Yes Machine")]:
    u = "https://itunes.apple.com/search?" + urllib.parse.urlencode({"term": f"{a} {t}", "entity": "album", "limit": 5})
    d = json.loads(urllib.request.urlopen(u, timeout=20).read())
    print("APPLE", a, t, [(x.get("collectionName"), x.get("releaseDate")) for x in d.get("results", [])])
    time.sleep(3)
