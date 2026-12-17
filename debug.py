import json, sys
sys.path.insert(0, "collector")
import feeds
cfg = json.load(open("config/sources.json"))
for s in cfg["feeds"]:
    if s.get("enabled", True) and s["kind"] == "news":
        try:
            for it in feeds.parse(feeds.fetch(s["url"])):
                print("H|" + s["name"] + "|" + it["title"])
        except Exception as e:
            print("H|" + s["name"] + "|ERR " + str(e))
