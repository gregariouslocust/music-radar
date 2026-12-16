import json, urllib.request
for u in ["https://api.deezer.com/editorial/0/releases?limit=5", "https://api.deezer.com/editorial/0/releases", "https://api.deezer.com/editorial/116/releases?limit=5", "https://api.deezer.com/editorial", "https://api.deezer.com/chart/0/albums?limit=3"]:
    try:
        b = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "MusicRadar/0.3"}), timeout=20).read()
        print("URL", u, b[:700])
    except Exception as e:
        print("URL", u, "ERR", e)
