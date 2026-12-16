# Music Radar

A personal new-music radar. Every day it collects new releases from MusicBrainz,
reviews from critic sites and news from music blogs, merges them into one entry
per release, tags each with a main genre and subgenre, and gives it our own
aggregate score. The web page shows Today, This week and This month, with genre
and subgenre filters. Filters are kept in the link, so you can send a friend a
specific view.

## How it works

| Part | Where | What it does |
|---|---|---|
| Sources | `config/sources.json` | RSS feeds (critics and blogs) and MusicBrainz settings. Add, remove or reweight sources here. |
| Genres | `config/genres.json` | 12 main genres and their biggest subgenres, with the tag aliases that map onto them. |
| Collector | `collector/` | Python, standard library only (no installs). Writes `site/data/releases.json` and `site/data/status.json`. |
| Web page | `site/` | Plain HTML/CSS/JS. Loads the JSON and filters in the browser. |
| Schedule | `.github/workflows/update.yml` | Runs the collector daily at 06:15 UTC, commits the new data and publishes the site to GitHub Pages. |

### Our score

For each release we take every critic score we can read from the outlets' feeds
(for example `8/10`, `4 out of 5`, `★★★★½`), convert it to 0 to 100, and take a
weighted average where bigger outlets count a bit more (`weight` in
`sources.json`). The average is pulled gently toward 70 so that a single review
can't produce a perfect score. The page shows it out of 10 with the number of
reviews behind it.

Some outlets (Pitchfork, for example) don't put the score in their feed. Their
reviews still show up and count as coverage, but don't feed the score. We don't
scrape sites whose terms forbid it; everything links back to the original.

### Coverage and buzz

News and blog posts that mention both the artist and the album are attached to
the release as "mentions". Use "Most coverage" sorting to see what people are
talking about.

## Run it yourself

```bash
python collector/collect.py          # fetch everything and write site/data
python -m http.server -d site 8000   # open http://localhost:8000
python -m pytest -q tests            # tests (needs pytest)
```

`site/data/status.json` lists every source and whether it worked on the last
run. If a feed URL has moved, fix it in `config/sources.json`.

## Publishing

The workflow publishes `site/` to GitHub Pages at
https://gregariouslocust.github.io/music-radar/ after every update. Pages must
be on once: **Settings → Pages → Source: GitHub Actions**. Pages is free for
public repos. To make the repo private again, you need GitHub Pro, or you can
host `site/` on Netlify.

## Ideas for later

- Spotify API for artist genres, popularity and direct listen links
- Email or Discord digest each morning / Monday / 1st of the month
- Favorites and "seen" markers saved in the browser
