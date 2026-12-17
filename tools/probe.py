"""Probe review feeds and catalog APIs from GitHub's servers and write a report.
Development aid for the rebuild; not part of the site."""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "collector"))
import feeds  # noqa: E402

UA = "MusicRadar/1.0 (+https://github.com/gregariouslocust/music-radar)"
LD = re.compile(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.I | re.S)
OG = re.compile(r'<meta[^>]+(?:property|name)=["\'](og:title|og:type|article:section|article:tag|parsely-section|keywords)["\'][^>]+content=["\']([^"\']*)["\']', re.I)


def get(url, accept="*/*"):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.status, r.read()


def ld_summary(page: str):
    out = []
    for block in LD.findall(page):
        try:
            data = json.loads(block.strip())
        except ValueError:
            out.append({"invalid": block.strip()[:200]})
            continue
        s = json.dumps(data)
        out.append(s[:2500])
    return out


def probe_feed(name, url, pages=2):
    rep = {"name": name, "url": url}
    try:
        st, data = get(url, feeds.FEED_ACCEPT)
        items = feeds.parse(data)
        rep["status"] = st
        rep["count"] = len(items)
        dates = [i["published"] for i in items if i.get("published")]
        rep["newest"] = max(dates).isoformat() if dates else None
        rep["oldest"] = min(dates).isoformat() if dates else None
        rep["items"] = [{"title": i["title"], "link": i["link"], "cats": i["categories"][:6], "summary": i["summary"][:200],
                         "date": i["published"].isoformat() if i.get("published") else None} for i in items[:12]]
        for it in items[:pages]:
            try:
                st2, body = get(it["link"], "text/html")
                page = body.decode("utf-8", "replace")
                it_rep = {"link": it["link"], "status": st2, "ld": ld_summary(page), "meta": OG.findall(page)[:12]}
            except Exception as e:  # noqa: BLE001
                it_rep = {"link": it["link"], "error": repr(e)[:200]}
            rep.setdefault("pages", []).append(it_rep)
            time.sleep(1)
        # WordPress-style paging
        if "?" not in url:
            try:
                st3, d3 = get(url + "?paged=3", feeds.FEED_ACCEPT)
                it3 = feeds.parse(d3)
                rep["paged3"] = {"status": st3, "count": len(it3), "first": it3[0]["title"] if it3 else None,
                                 "date": it3[0]["published"].isoformat() if it3 and it3[0].get("published") else None}
            except Exception as e:  # noqa: BLE001
                rep["paged3"] = {"error": repr(e)[:150]}
    except Exception as e:  # noqa: BLE001
        rep["error"] = repr(e)[:300]
    return rep


def probe_api(name, url):
    try:
        st, data = get(url, "application/json")
        return {"name": name, "status": st, "body": data.decode("utf-8", "replace")[:1500]}
    except Exception as e:  # noqa: BLE001
        return {"name": name, "error": repr(e)[:300]}


def main():
    cand = json.loads((ROOT / "tools" / "probe_feeds.json").read_text())
    out = {"feeds": [], "apis": []}
    for name, url in cand["feeds"].items():
        print("feed", name, flush=True)
        out["feeds"].append(probe_feed(name, url))
    for name, url in cand["apis"].items():
        print("api", name, flush=True)
        out["apis"].append(probe_api(name, url))
        time.sleep(1)
    dest = ROOT / "probe"
    dest.mkdir(exist_ok=True)
    (dest / "report.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
