"""Album lookups in the stores (Deezer, Apple Music) and new releases from MusicBrainz.

All three are official public APIs that need no key:
- Deezer: https://developers.deezer.com/api
- Apple iTunes Search: https://performance-partners.apple.com/search-api
- MusicBrainz: https://musicbrainz.org/doc/MusicBrainz_API
"""
from __future__ import annotations

import re
from datetime import date, timedelta

import net
from text import artist_match, clean_title, norm, title_match

DEEZER = "https://api.deezer.com"
ITUNES = "https://itunes.apple.com/search"
MB = "https://musicbrainz.org/ws/2/release-group/"
SKIP_SECONDARY = {"compilation", "dj-mix", "live", "remix", "demo", "spokenword", "audiobook", "interview", "mixtape/street"}


def _deezer(path: str, params: dict | None = None) -> dict:
    data = net.get_json(DEEZER + path, params)
    if isinstance(data, dict) and data.get("error"):
        if data["error"].get("code") == 4:  # quota: wait once and retry
            import time
            time.sleep(5)
            data = net.get_json(DEEZER + path, params)
        if isinstance(data, dict) and data.get("error"):
            return {}
    return data


def _deezer_album(hit: dict, details: bool = True) -> dict:
    alb = _deezer(f"/album/{hit['id']}") if details else {}
    alb = alb or hit
    t = alb.get("record_type") or hit.get("record_type") or "album"
    return {
        "artist": (alb.get("artist") or hit.get("artist") or {}).get("name", ""),
        "title": clean_title(alb.get("title") or hit.get("title", "")),
        "type": {"ep": "EP", "single": "Single", "compile": "Compilation"}.get(t, "Album"),
        "release_date": alb.get("release_date"),
        "cover": alb.get("cover_xl") or alb.get("cover_big") or hit.get("cover_xl") or hit.get("cover_big"),
        "deezer_id": alb.get("id") or hit.get("id"),
        "deezer_url": alb.get("link") or hit.get("link"),
        "label": alb.get("label"),
        "tracks": alb.get("nb_tracks"),
        "store_genres": [g.get("name") for g in (alb.get("genres") or {}).get("data", []) if g.get("name")],
        "album_fans": alb.get("fans"),
        "artist_id": (alb.get("artist") or hit.get("artist") or {}).get("id"),
    }


def _apple_album(hit: dict) -> dict:
    name = hit.get("collectionName", "")
    art = hit.get("artworkUrl100") or ""
    return {
        "artist": hit.get("artistName", ""),
        "title": clean_title(name),
        "type": "Single" if name.endswith(" - Single") else "EP" if name.endswith(" - EP") else "Album",
        "release_date": (hit.get("releaseDate") or "")[:10] or None,
        "cover": art.replace("100x100bb", "600x600bb") if art else None,
        "apple_url": (hit.get("collectionViewUrl") or "").split("?")[0] or None,
        "tracks": hit.get("trackCount"),
        "store_genres": [hit["primaryGenreName"]] if hit.get("primaryGenreName") else [],
    }


def _pick(cands: list[dict], artist: str, title: str) -> dict | None:
    good = [c for c in cands if artist_match(c["artist"], artist) and title_match(c["title"], title)]
    if not good:
        return None
    # Prefer albums over singles, then the original (earliest) edition.
    good.sort(key=lambda c: (c["type"] == "Single", c.get("release_date") or "9999"))
    return good[0]


def deezer_find(artist: str, title: str) -> dict | None:
    for q in (f'artist:"{artist}" album:"{title}"', f"{artist} {title}"):
        data = _deezer("/search/album", {"q": q, "limit": 15})
        hits = [_deezer_album(h, details=False) for h in data.get("data", [])]
        best = _pick(hits, artist, title)
        if best:
            return _deezer_album({"id": best["deezer_id"]}) or best
    return None


def apple_find(artist: str, title: str) -> dict | None:
    data = net.get_json(ITUNES, {"term": f"{artist} {title}", "entity": "album", "media": "music", "limit": 15})
    return _pick([_apple_album(h) for h in data.get("results", [])], artist, title)


def find(artist: str, title: str, apple: bool = True) -> dict | None:
    """The album in Deezer, or else in Apple Music (slower: Apple allows ~20 lookups a minute)."""
    found = None
    try:
        found = deezer_find(artist, title)
    except net.Blocked:
        pass
    except Exception:  # noqa: BLE001 - one bad lookup shouldn't stop the run
        pass
    if found or not apple:
        return found
    try:
        return apple_find(artist, title)
    except Exception:  # noqa: BLE001
        return None


def find_by_words(words: str, apple: bool = True) -> dict | None:
    """Find the album whose 'artist title' spells these words (from a review's web address)."""
    target = norm(words)
    if len(target) < 4:
        return None
    pad = f" {target} "

    def ok(c):
        a, t = norm(c["artist"]), norm(c["title"])
        combo = f"{a} {t}"
        return a and t and (combo == target or (pad.startswith(f" {a} ") and pad.rstrip().endswith(f" {t}")))
    try:
        data = _deezer("/search/album", {"q": words, "limit": 15})
        for h in data.get("data", []):
            c = _deezer_album(h, details=False)
            if ok(c):
                return _deezer_album({"id": c["deezer_id"]}) or c
    except Exception:  # noqa: BLE001
        pass
    if not apple:
        return None
    try:
        data = net.get_json(ITUNES, {"term": words, "entity": "album", "media": "music", "limit": 15})
        for h in data.get("results", []):
            c = _apple_album(h)
            if ok(c):
                return c
    except Exception:  # noqa: BLE001
        pass
    return None


def deezer_artist_fans(artist_id) -> int | None:
    if not artist_id:
        return None
    try:
        return _deezer(f"/artist/{artist_id}").get("nb_fan")
    except Exception:  # noqa: BLE001
        return None


def deezer_chart(limit: int = 100) -> list[dict]:
    data = _deezer("/chart/0/albums", {"limit": limit})
    return [dict(_deezer_album(h, details=False), chart_pos=i + 1) for i, h in enumerate(data.get("data", []))]


def apple_chart(country: str = "us", limit: int = 100) -> list[dict]:
    url = f"https://rss.marketingtools.apple.com/api/v2/{country}/music/most-played/{limit}/albums.json"
    out = []
    for i, r in enumerate(net.get_json(url).get("feed", {}).get("results", [])):
        if re.search(r"anniversary|remaster|reissue|greatest hits|best of|collection", r.get("name", ""), re.I):
            continue  # an old album in a new edition is not new music
        art = r.get("artworkUrl100") or ""
        out.append({
            "artist": r.get("artistName", ""), "title": clean_title(r.get("name", "")),
            "release_date": r.get("releaseDate"), "apple_url": (r.get("url") or "").split("?")[0] or None,
            "cover": art.replace("100x100bb", "600x600bb") if art else None,
            "store_genres": [g.get("name") for g in r.get("genres", []) if g.get("name") and g.get("name") != "Music"],
            "chart_pos": i + 1, "type": "Album",
        })
    return out


def musicbrainz_day(day: date) -> list[dict]:
    """Albums and EPs MusicBrainz lists as first released on this day."""
    out = []
    for page in range(5):  # the search API stops at 500 results
        data = net.get_json(MB, {"query": f'firstreleasedate:"{day.isoformat()}" AND (primarytype:album OR primarytype:ep)',
                                 "fmt": "json", "limit": 100, "offset": page * 100}, tries=4)
        groups = data.get("release-groups", [])
        for g in groups:
            if g.get("first-release-date") != day.isoformat():
                continue
            if {s.lower() for s in g.get("secondary-types", [])} & SKIP_SECONDARY:
                continue
            credits = g.get("artist-credit", [])
            artist = "".join((c.get("name") or c.get("artist", {}).get("name", "")) + c.get("joinphrase", "") for c in credits).strip()
            title = (g.get("title") or "").strip()
            if not artist or not title or artist.lower() in {"various artists", "[unknown]", "[no artist]"}:
                continue
            out.append({"artist": artist, "title": title, "type": g.get("primary-type") or "Album",
                        "release_date": day.isoformat(), "mbid": g.get("id"),
                        "tags": [t["name"] for t in sorted(g.get("tags", []), key=lambda t: -t.get("count", 0))]})
        if len(groups) < 100:
            break
    return out


def listenbrainz_fresh(days: int = 35) -> list[dict]:
    """New releases from ListenBrainz (MetaBrainz's open listening service), with how many
    times ListenBrainz users have played each: https://listenbrainz.readthedocs.io/"""
    data = net.get_json("https://api.listenbrainz.org/1/explore/fresh-releases/",
                        {"days": days, "past": "true", "future": "false", "sort": "release_date"}, tries=3, timeout=60)
    out = []
    for r in (data.get("payload") or {}).get("releases", []):
        ptype = (r.get("release_group_primary_type") or "").lower()
        sec = (r.get("release_group_secondary_type") or "").lower()
        if ptype not in ("album", "ep") or (sec and sec in SKIP_SECONDARY):
            continue
        artist, title = (r.get("artist_credit_name") or "").strip(), (r.get("release_name") or "").strip()
        if not artist or not title or artist.lower() in {"various artists", "[unknown]"}:
            continue
        cover = None
        if r.get("caa_id") and r.get("caa_release_mbid"):
            cover = f"https://coverartarchive.org/release/{r['caa_release_mbid']}/{r['caa_id']}-500.jpg"
        out.append({"artist": artist, "title": title, "type": "EP" if ptype == "ep" else "Album",
                    "release_date": (r.get("release_date") or "")[:10], "mbid": r.get("release_group_mbid"),
                    "tags": r.get("release_tags") or [], "listens": r.get("listen_count") or 0, "caa_cover": cover})
    return out


def recent_days(today: date, back: int) -> list[date]:
    return [today - timedelta(days=i) for i in range(back + 1)]
