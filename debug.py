import re, sys, time, urllib.request, urllib.parse, json
sys.path.insert(0, "collector")
import feeds
for u in sys.argv[1:]:
    print("=" * 30, u)
    page = feeds.fetch(u, "text/html").decode("utf-8", "replace")
    for m in re.finditer(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', page, re.S | re.I):
        b = m.group(1)
        i = b.find("itemReviewed"); j = b.find("reviewRating")
        print("LD itemReviewed:", b[i:i+500] if i >= 0 else None)
        print("LD reviewRating:", b[j:j+200] if j >= 0 else None)
        try: json.loads(b.strip()); print("json ok")
        except Exception as e: print("json ERR", e)
    for pat in [r'.{0,200}(?:star-rating|rating-stars|stars?--|data-rating|aria-label="[0-9.]+ (?:out of|stars)|Rating:).{0,200}', r'.{0,100}ScoreCircle.{0,300}</', r'"rating":\s*[0-9.]+.{0,100}', r'"score":\s*"?[0-9.]+.{0,100}']:
        for m in list(re.finditer(pat, page, re.I))[:2]:
            print("HIT:", re.sub(r"\s+", " ", m.group(0))[:400])
    time.sleep(1)
ua = {"User-Agent": "MusicRadar/0.2 ( https://github.com/gregariouslocust/music-radar )", "Accept": "application/json"}
for q in ["firstreleasedate:[2026-12-13 TO 2026-12-16] AND (primarytype:album OR primarytype:ep)", "firstreleasedate:[2026-12-13 TO 2026-12-16] AND primarytype:album"]:
    for attempt in range(4):
        try:
            url = "https://musicbrainz.org/ws/2/release-group/?" + urllib.parse.urlencode({"query": q, "fmt": "json", "limit": 3})
            d = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=ua), timeout=30).read())
            print("MB OK", q, d.get("count"), [(g["title"], g.get("first-release-date"), [t["name"] for t in g.get("tags", [])]) for g in d["release-groups"]]); break
        except urllib.error.HTTPError as e:
            print("MB ERR", q, e.code, e.read()[:200]); time.sleep(8)
    time.sleep(2)
