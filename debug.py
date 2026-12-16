import re, sys, time, urllib.request, json
sys.path.insert(0, "collector")
import feeds
urls = sys.argv[1:]
for u in urls:
    print("=" * 30, u)
    try:
        page = feeds.fetch(u, "text/html").decode("utf-8", "replace")
    except Exception as e:
        print("ERR", e); continue
    print("len", len(page))
    for m in re.finditer(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', page, re.S | re.I):
        print("LD:", m.group(1)[:1200].replace("\n", " "))
    for m in re.finditer(r'.{0,120}(ratingValue|"rating"|"score"|score-box|ScoreCircle|data-rating).{0,160}', page):
        print("HIT:", m.group(0)[:300].replace("\n", " "))
        break
    for m in re.finditer(r'<meta[^>]+(?:rating|score)[^>]*>', page, re.I):
        print("META:", m.group(0)[:200])
    time.sleep(1)
for attempt in range(3):
    try:
        req = urllib.request.Request("https://musicbrainz.org/ws/2/release-group/?query=firstreleasedate:2026-12-11%20AND%20primarytype:album&fmt=json&limit=5", headers={"User-Agent": "MusicRadar/0.2 ( https://github.com/gregariouslocust/music-radar )", "Accept": "application/json"})
        print("MB:", urllib.request.urlopen(req, timeout=30).read()[:500]); break
    except Exception as e:
        print("MB ERR", e, getattr(e, "headers", {}).get("Retry-After") if hasattr(e, "headers") else ""); time.sleep(10)
