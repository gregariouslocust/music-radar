"""Artist listener counts from the Last.fm API (free, non-commercial; needs a
key in the LASTFM_API_KEY environment variable). Optional: skipped without a key."""
from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request

API = "https://ws.audioscrobbler.com/2.0/"
USER_AGENT = "MusicRadar/0.3 (+https://github.com/gregariouslocust/music-radar)"


def key() -> str | None:
    return os.environ.get("LASTFM_API_KEY") or None


def listeners(artist: str) -> int | None:
    k = key()
    if not k:
        return None
    url = API + "?" + urllib.parse.urlencode({"method": "artist.getinfo", "artist": artist, "api_key": k, "format": "json", "autocorrect": 1})
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read())
    time.sleep(1)
    try:
        return int(data["artist"]["stats"]["listeners"])
    except (KeyError, TypeError, ValueError):
        return None
