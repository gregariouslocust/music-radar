import sys, time
sys.path.insert(0, "collector")
import feeds
SITES = {
 "NME": ["https://www.nme.com/feed", "https://www.nme.com/reviews/album/feed", "https://www.nme.com/news/music/feed"],
 "The FADER": ["https://www.thefader.com/rss", "https://www.thefader.com/feed"],
 "FACT": ["https://www.factmag.com/feed/", "https://www.factmag.com/rss"],
 "The Guardian Music": ["https://www.theguardian.com/music/rss", "https://www.theguardian.com/music/musicblog/rss", "https://www.theguardian.com/music/album-reviews/rss"],
 "Alternative Press": ["https://www.altpress.com/feed/", "https://www.altpress.com/rss"],
 "Rolling Stone": ["https://www.rollingstone.com/music/feed/", "https://www.rollingstone.com/music/music-album-reviews/feed/"],
 "Billboard": ["https://www.billboard.com/c/music/feed/", "https://www.billboard.com/feed/"],
 "Pitchfork": ["https://pitchfork.com/feed/feed-album-reviews/rss", "https://pitchfork.com/feed/feed-news/rss"],
 "uDiscover Music": ["https://www.udiscovermusic.com/feed/"],
 "AllMusic": ["https://www.allmusic.com/blog/rss", "https://www.allmusic.com/rss", "https://www.allmusic.com/newreleases/rss"],
 "Stereogum": ["https://www.stereogum.com/feed/"],
 "Indie Shuffle": ["https://www.indieshuffle.com/feed/", "https://www.indieshuffle.com/rss"],
 "Nialler9": ["https://www.nialler9.com/feed/"],
 "Aquarium Drunkard": ["https://aquariumdrunkard.com/feed/"],
 "Gorilla vs. Bear": ["https://www.gorillavsbear.net/feed/"],
 "Obscure Sound": ["https://www.obscuresound.com/feed/"],
 "Drowned in Sound": ["https://drownedinsound.com/feed", "https://drownedinsound.com/rss", "https://drownedinsound.substack.com/feed"],
 "Stereofox": ["https://www.stereofox.com/feed/"],
 "New Music Buff": ["https://newmusicbuff.com/feed/", "https://www.newmusicbuff.com/feed/"],
 "HighClouds": ["https://highclouds.org/feed/", "https://www.highclouds.org/feed/"],
 "We All Want Someone to Shout For": ["https://weallwantsomeone.org/feed/", "https://www.weallwantsomeone.org/feed/"],
 "Fluxblog": ["https://fluxblog.org/feed/", "https://www.fluxblog.org/rss", "https://fluxblog.org/rss"],
 "Indie Music Filter": ["https://www.indiemusicfilter.com/feed/", "https://indiemusicfilter.com/feed/"],
 "Atwood Magazine": ["https://atwoodmagazine.com/feed/"],
 "The Burning Ear": ["https://www.theburningear.com/feed/", "https://theburningear.com/feed/"],
 "Ones to Watch": ["https://www.onestowatch.com/feed", "https://www.onestowatch.com/rss", "https://onestowatch.com/blog?format=rss"],
}
HOMES = {"The FADER": "https://www.thefader.com/", "AllMusic": "https://www.allmusic.com/blog", "Drowned in Sound": "https://drownedinsound.com/", "Fluxblog": "https://fluxblog.org/", "Ones to Watch": "https://www.onestowatch.com/", "Indie Shuffle": "https://www.indieshuffle.com/", "HighClouds": "https://highclouds.org/", "New Music Buff": "https://newmusicbuff.com/", "Billboard": "https://www.billboard.com/", "Alternative Press": "https://www.altpress.com/"}
for name, urls in SITES.items():
    tried = list(urls)
    ok = False
    for u in tried + ["DISCOVER"]:
        if u == "DISCOVER":
            if name not in HOMES: break
            try:
                found = feeds.discover(HOMES[name])
            except Exception as e:
                print(f"R|{name}|discover ERR {str(e)[:80]}"); break
            print(f"R|{name}|discovered {found[:4]}")
            for f in found[:3]:
                try:
                    items = feeds.parse(feeds.fetch(f))
                    if items:
                        print(f"R|{name}|OK|{f}|{len(items)}|" + " || ".join(i['title'][:60] for i in items[:6])); ok = True; break
                except Exception as e:
                    print(f"R|{name}|ERR|{f}|{str(e)[:80]}")
            break
        try:
            items = feeds.parse(feeds.fetch(u))
            if items:
                print(f"R|{name}|OK|{u}|{len(items)}|" + " || ".join(i['title'][:60] for i in items[:6])); ok = True
                if name not in ("NME", "Rolling Stone", "Pitchfork", "The Guardian Music"): break
            else:
                print(f"R|{name}|EMPTY|{u}")
        except Exception as e:
            print(f"R|{name}|ERR|{u}|{str(e)[:80]}")
        time.sleep(0.5)
    if not ok:
        print(f"R|{name}|NONE")
