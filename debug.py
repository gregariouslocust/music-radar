import re, sys, time
sys.path.insert(0, "collector")
import feeds
for u in sys.argv[1:]:
    print("=" * 30, u)
    page = feeds.fetch(u, "text/html").decode("utf-8", "replace")
    i = page.find("article-review__star")
    if i >= 0: print("RS:", re.sub(r"\s+", " ", page[i-300:i+1500]))
    for pat in [r'.{0,300}(?:star|rating).{0,300}']:
        for m in list(re.finditer(pat, page[page.find("<body"):], re.I))[:12]:
            s = re.sub(r"\s+", " ", m.group(0))
            if "star" in s.lower(): print("HIT:", s[:600])
    time.sleep(1)
