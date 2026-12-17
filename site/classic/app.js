// Music Radar front end: loads data/releases.json and filters it in the browser.
// Filters live in the URL hash, so a link you send a friend opens the same view.
(() => {
  const PAGE = 60;
  const state = { period: "week", genre: "", sub: "", size: "emerging", q: "", type: "", sort: "date", covered: false, shown: PAGE };
  let data = { releases: [], genres: {} };

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function readHash() {
    const p = new URLSearchParams(location.hash.slice(1));
    for (const k of ["period", "genre", "sub", "size", "q", "type", "sort"]) if (p.has(k)) state[k] = p.get(k);
    state.covered = p.get("covered") === "1";
  }
  function writeHash() {
    const p = new URLSearchParams();
    for (const k of ["period", "genre", "sub", "size", "q", "type", "sort"]) if (state[k]) p.set(k, state[k]);
    if (state.covered) p.set("covered", "1");
    history.replaceState(null, "", "#" + p.toString());
  }

  const dayOf = (r) => (r.date || r.first_seen || "").slice(0, 10);
  // Dates in the visitor's own time zone, not UTC.
  const localIso = (dt) => `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
  function inPeriod(r) {
    if (state.period === "all") return true;
    const d = dayOf(r);
    if (d.length < 10) return false; // year-only or month-only dates
    // "Today" means released today: a review date isn't a release date.
    if (state.period === "today" && r.date_source === "review") return false;
    const today = new Date();
    const days = { today: 0, week: 6, month: 29 }[state.period] ?? 6;
    const start = new Date(today); start.setDate(today.getDate() - days);
    return d >= localIso(start) && d <= localIso(today);
  }

  // Artist size tiers. Last.fm listeners are the better signal when we have them; Deezer fans otherwise.
  const DEFAULT_AUDIENCE = { min_fans: 250, min_lastfm: 10000, tiers: [
    { id: "basement", name: "Basement", about: "≈25k–100k monthly listeners", fans: 1000, lastfm: 40000 },
    { id: "club", name: "Club", about: "≈100k–200k monthly listeners", fans: 2000, lastfm: 80000 },
    { id: "theater", name: "Theater", about: "≈200k–350k monthly listeners", fans: 3500, lastfm: 150000 },
    { id: "arena", name: "Arena", about: "≈350k–500k monthly listeners", fans: 6000, lastfm: 250000 },
  ] };
  const audience = () => (data.audience && data.audience.tiers ? data.audience : DEFAULT_AUDIENCE);
  function sizeOf(r) {
    const a = audience();
    const useLastfm = r.lastfm_listeners != null;
    const v = useLastfm ? r.lastfm_listeners : r.fans;
    if (v == null) return "unknown";
    if (v < (useLastfm ? a.min_lastfm : a.min_fans)) return "small";
    for (const t of a.tiers) if (v <= (useLastfm ? t.lastfm : t.fans)) return t.id;
    return "big";
  }
  const isEmerging = (size) => audience().tiers.some((t) => t.id === size);

  // Only releases you can actually find: on Deezer or Apple Music, or covered by a critic or blog.
  const playable = (r) => Boolean(r.deezer_url || r.apple_url || r.coverage > 0);

  function baseFiltered() {
    const q = state.q.trim().toLowerCase();
    return data.releases.filter((r) =>
      playable(r) &&
      inPeriod(r) &&
      (!state.type || r.type === state.type) &&
      (!state.covered || r.coverage > 0) &&
      (!state.size || state.size === "all" || (state.size === "emerging" ? isEmerging(sizeOf(r)) : sizeOf(r) === state.size)) &&
      (!q || r.artist.toLowerCase().includes(q) || r.title.toLowerCase().includes(q))
    );
  }

  function scoreClass(s) {
    if (s == null) return "none";
    return s >= 75 ? "good" : s >= 60 ? "mid" : "low";
  }

  function listenLinks(r) {
    const q = encodeURIComponent(`${r.artist} ${r.title}`);
    const links = [
      ["Spotify", `https://open.spotify.com/search/${q}`],
      ["Apple Music", `https://music.apple.com/us/search?term=${q}`],
      ["Bandcamp", `https://bandcamp.com/search?q=${q}&item_type=a`],
      ["YouTube", `https://music.youtube.com/search?q=${q}`],
      ["AOTY", `https://www.albumoftheyear.org/search/?q=${q}`],
    ];
    if (r.apple_url) links[1] = ["Apple Music", r.apple_url];
    if (r.deezer_url) links.push(["Deezer", r.deezer_url]);
    if (r.musicbrainz_id) links.push(["MusicBrainz", `https://musicbrainz.org/release-group/${r.musicbrainz_id}`]);
    return links.map(([n, u]) => `<a href="${u}" target="_blank" rel="noopener">${n}</a>`).join("");
  }

  const fmtNum = (n) => n >= 1e6 ? (n / 1e6).toFixed(1).replace(/\.0$/, "") + "M" : n >= 1e3 ? Math.round(n / 1e3) + "k" : String(n);
  const fmtDate = (d) => {
    if (!d || d.length < 10) return d || "";
    const [y, m, day] = d.split("-").map(Number);
    return new Date(y, m - 1, day).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  };

  function coverHtml(r) {
    const src = r.cover || (r.musicbrainz_id ? `https://coverartarchive.org/release-group/${r.musicbrainz_id}/front-500` : "");
    const initials = esc((r.artist || "?").slice(0, 1) + (r.title || "").slice(0, 1));
    const ph = `<div class="ph" style="--h:${[...(r.artist + r.title)].reduce((a, c) => a + c.charCodeAt(0), 0) % 360}">${initials}</div>`;
    const img = src ? `<img src="${esc(src)}" alt="" loading="lazy" onerror="this.remove()">` : "";
    const s = r.score;
    const badge = s == null ? "" :
      `<div class="badge ${scoreClass(s)}" title="Our score from ${r.review_count} review(s)">${(s / 10).toFixed(1)}<small>${r.review_count} rev</small></div>`;
    return `<div class="cover">${ph}${img}${badge}</div>`;
  }

  function quotes(r) {
    const withText = r.reviews.filter((x) => x.blurb);
    const shown = withText.slice(0, 2).map((x) =>
      `<blockquote><p>“${esc(x.blurb)}”</p><cite><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.source)}</a>${x.raw ? ` · ${esc(x.raw)}` : ""}</cite></blockquote>`).join("");
    const rest = [
      ...r.reviews.filter((x) => !shown.includes(esc(x.url))).map((x) => `<li><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.source)} review</a>${x.raw ? ` · ${esc(x.raw)}` : ""}</li>`),
      ...r.buzz.map((x) => `<li><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.source)}</a>: ${esc(x.title)}</li>`),
    ].join("");
    return shown + (rest ? `<details><summary>More coverage</summary><ul>${rest}</ul></details>` : "");
  }

  function row(r) {
    const tags = [
      ...r.genres.map((g) => `<span class="tag main">${esc(g)}</span>`),
      ...r.subgenres.map((g) => `<span class="tag">${esc(g)}</span>`),
    ].join("");
    const tier = audience().tiers.find((t) => t.id === sizeOf(r));
    const meta = [
      esc(r.type),
      tier ? `<span class="tier" title="${esc(tier.about)}">${esc(tier.name)}</span>` : "",
      r.date_source === "review" ? `reviewed ${esc(fmtDate(dayOf(r)))}` : esc(fmtDate(dayOf(r))),
      r.lastfm_listeners != null ? `${fmtNum(r.lastfm_listeners)} Last.fm listeners` : r.fans != null ? `${fmtNum(r.fans)} Deezer fans` : "",
      r.label ? esc(r.label) : "",
    ].filter(Boolean).join(" · ");
    return `<li class="card">
      ${coverHtml(r)}
      <div class="body">
        <div class="title">${esc(r.title)}</div>
        <div class="artist">${esc(r.artist)}</div>
        <div class="meta">${meta}</div>
        ${tags ? `<div class="tags">${tags}</div>` : ""}
        <div class="quotes">${quotes(r)}</div>
        <div class="listen">${listenLinks(r)}</div>
      </div>
    </li>`;
  }

  function chip(label, value, count, on, attr) {
    return `<button data-${attr}="${esc(value)}" class="${on ? "on" : ""}">${esc(label)}${count != null ? `<span class="n">${count}</span>` : ""}</button>`;
  }

  function render() {
    writeHash();
    document.querySelectorAll("#periods button").forEach((b) => b.classList.toggle("on", b.dataset.period === state.period));

    const saved = state.size; state.size = "all";
    const preSize = baseFiltered();
    state.size = saved;
    const sCount = { all: preSize.length };
    preSize.forEach((r) => (sCount[sizeOf(r)] = (sCount[sizeOf(r)] || 0) + 1));
    sCount.emerging = audience().tiers.reduce((n, t) => n + (sCount[t.id] || 0), 0);
    const tierChips = audience().tiers.map((t) =>
      chip(t.name, t.id, sCount[t.id] || 0, state.size === t.id, "size").replace("<button ", `<button title="${esc(t.about)}" `)).join("");
    $("audience").innerHTML =
      chip("All emerging", "emerging", sCount.emerging, state.size === "emerging", "size") +
      `<span class="sep"></span>` + tierChips + `<span class="sep"></span>` +
      chip("All artists", "all", sCount.all, state.size === "all", "size");
    const cur = audience().tiers.find((t) => t.id === state.size);
    $("tierNote").textContent = cur ? `${cur.name}: ${cur.about} (estimated)` : state.size === "emerging" ? "All emerging: ≈25k–500k monthly listeners (estimated)" : "";
    const base = baseFiltered();
    // Genre chips with counts for the current period and filters.
    const gCount = {};
    base.forEach((r) => r.genres.forEach((g) => (gCount[g] = (gCount[g] || 0) + 1)));
    const mains = Object.keys(data.genres);
    $("genres").innerHTML = chip("All genres", "", base.length, !state.genre, "genre") +
      mains.map((g) => chip(g, g, gCount[g] || 0, state.genre === g, "genre")).join("");

    let list = state.genre ? base.filter((r) => r.genres.includes(state.genre)) : base;
    if (state.genre) {
      const sCount = {};
      list.forEach((r) => r.subgenres.forEach((s) => (sCount[s] = (sCount[s] || 0) + 1)));
      const subs = data.genres[state.genre] || [];
      $("subgenres").innerHTML = chip("All " + state.genre, "", null, !state.sub, "sub") +
        subs.map((s) => chip(s, s, sCount[s] || 0, state.sub === s, "sub")).join("");
    } else {
      $("subgenres").innerHTML = "";
    }
    if (state.sub) list = list.filter((r) => r.subgenres.includes(state.sub));

    const by = {
      date: (a, b) => dayOf(b).localeCompare(dayOf(a)) || b.coverage - a.coverage,
      score: (a, b) => (b.score ?? -1) - (a.score ?? -1) || b.review_count - a.review_count,
      coverage: (a, b) => b.coverage - a.coverage || (b.score ?? -1) - (a.score ?? -1),
    }[state.sort] || ((a, b) => 0);
    list = [...list].sort(by);

    $("count").textContent = `${list.length} release${list.length === 1 ? "" : "s"}`;
    $("list").innerHTML = list.slice(0, state.shown).map(row).join("");
    $("more").hidden = list.length <= state.shown;
    $("empty").hidden = list.length > 0;
  }

  function bind() {
    $("periods").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { state.period = b.dataset.period; state.shown = PAGE; render(); } });
    $("genres").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { state.genre = b.dataset.genre; state.sub = ""; state.shown = PAGE; render(); } });
    $("audience").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { state.size = b.dataset.size; state.shown = PAGE; render(); } });
    $("subgenres").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { state.sub = b.dataset.sub; state.shown = PAGE; render(); } });
    $("search").addEventListener("input", (e) => { state.q = e.target.value; state.shown = PAGE; render(); });
    $("type").addEventListener("change", (e) => { state.type = e.target.value; render(); });
    $("sort").addEventListener("change", (e) => { state.sort = e.target.value; render(); });
    $("covered").addEventListener("change", (e) => { state.covered = e.target.checked; render(); });
    $("more").addEventListener("click", () => { state.shown += PAGE; render(); });
  }

  async function init() {
    readHash();
    $("search").value = state.q; $("type").value = state.type; $("sort").value = state.sort; $("covered").checked = state.covered;
    bind();
    try {
      const res = await fetch("../data/releases.json", { cache: "no-cache" });
      data = await res.json();
      if (data.generated_at) $("updated").textContent = "Updated " + new Date(data.generated_at).toLocaleString();
    } catch (err) {
      $("empty").textContent = "Couldn't load the release data yet. The first daily update fills it in.";
    }
    render();
  }
  init();
})();
