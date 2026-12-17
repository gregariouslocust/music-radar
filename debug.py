import json, sys, time, urllib.request, urllib.parse
sys.path.insert(0, "collector")
import apple, deezer
for a, t in [("Slayyyter", "Wor$t Man In America"), ("Kraftwerk", "Ralf & Florian"), ("Yendry", "Como agua"), ("Justice", "Grand Theft Auto 6: Original Score")]:
    url = "https://itunes.apple.com/search?" + urllib.parse.urlencode({"term": f"{a} {t}", "entity": "album", "limit": 5, "media": "music"})
    try:
        b = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": apple.USER_AGENT}), timeout=20).read()
        d = json.loads(b); print("APPLE", a, t, d.get("resultCount"), [(x.get("artistName"), x.get("collectionName")) for x in d.get("results", [])][:5])
    except Exception as e:
        print("APPLE", a, t, "ERR", e, getattr(e, "read", lambda: b"")()[:200])
    try:
        print("DEEZER", a, t, deezer.find_album(a, t))
    except Exception as e:
        print("DEEZER", a, t, "ERR", e)
    time.sleep(3)
