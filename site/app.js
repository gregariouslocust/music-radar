// Music Radar front end: loads data/releases.json and filters it in the browser.
// Filters live in the URL hash, so a link you send a friend opens the same view.
(() => {
  const PAGE = 100;
  const state = { period: "week", genre: "", sub: "", q: "", type: "", sort: "date", covered: false, shown: PAGE };
  let data = { releases: [], genres: {} };

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function readHash() {
    const p = new URLSearchParams(location.hash.slice(1));
    for (const k of ["period", "genre", "sub", "q", "type", "sort"]) if (p.has(k)) state[k] = p.get(k);
    state.covered = p.get("covered") === "1";
  }
  function writeHash() {
    const p = new URLSearchParams();
    for (const k of ["period", "genre", "sub", "q", "type", "sort"]) if (state[k]) p.set(k, state[k]);
    if (state.covered) p.set("covered", "1");
    history.replaceState(null, "", "#" + p.toString());
  }

  const dayOf = (r) => (r.date || r.first_seen || "").slice(0, 10);
  function inPeriod(r) {
    if (state.period === "all") return true;
    const d = dayOf(r);
    if (d.length < 10) return false; // year-only or month-only dates
    const today = new Date();
    const iso = (dt) => dt.toISOString().slice(0, 10);
    const days = { today: 0, week: 6, month: 29 }[state.period] ?? 6;
    const start = new Date(today); start.setDate(today.getDate() - days);
    return d >= iso(start) && d <= iso(today);
  }

  function baseFiltered() {
    const q = state.q.trim().toLowerCase();
    return data.releases.filter((r) =>
      inPeriod(r) &&
      (!state.type || r.type === state.type) &&
      (!state.covered || r.coverage > 0) &&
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
    if (r.musicbrainz_id) links.push(["MusicBrainz", `https://musicbrainz.org/release-group/${r.musicbrainz_id}`]);
    return links.map(([n, u]) => `<a href="${u}" target="_blank" rel="noopener">${n}</a>`).join("");
  }

  function row(r) {
    const s = r.score;
    const scoreHtml = s == null
      ? `<div class="score none">no<br>score</div>`
      : `<div class="score ${scoreClass(s)}" title="Our score from ${r.review_count} review(s)">${(s / 10).toFixed(1)}<small>${r.review_count} rev</small></div>`;
    const tags = [
      ...r.genres.map((g) => `<span class="tag main">${esc(g)}</span>`),
      ...r.subgenres.map((g) => `<span class="tag">${esc(g)}</span>`),
    ].join("");
    const sources = [
      ...r.reviews.map((x) => `<li><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.source)} review</a>${x.raw ? ` · ${esc(x.raw)}` : ""}</li>`),
      ...r.buzz.map((x) => `<li><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.source)}</a>: ${esc(x.title)}</li>`),
    ].join("");
    const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
    const coverage = [r.reviews.length && plural(r.reviews.length, "review"), r.buzz.length && plural(r.buzz.length, "mention")].filter(Boolean).join(", ");
    return `<li class="row">
      ${scoreHtml}
      <div>
        <div class="title">${esc(r.title)}</div>
        <div class="artist">${esc(r.artist)}</div>
        <div class="meta">${esc(r.type)} · ${esc(dayOf(r))}${coverage ? " · " + coverage : ""}</div>
        ${tags ? `<div class="tags">${tags}</div>` : ""}
        <div class="listen">${listenLinks(r)}</div>
        ${sources ? `<details><summary>Sources</summary><ul>${sources}</ul></details>` : ""}
      </div>
    </li>`;
  }

  function chip(label, value, count, on, attr) {
    return `<button data-${attr}="${esc(value)}" class="${on ? "on" : ""}">${esc(label)}${count != null ? `<span class="n">${count}</span>` : ""}</button>`;
  }

  function render() {
    writeHash();
    document.querySelectorAll("#periods button").forEach((b) => b.classList.toggle("on", b.dataset.period === state.period));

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
      const res = await fetch("data/releases.json", { cache: "no-cache" });
      data = await res.json();
      if (data.generated_at) $("updated").textContent = "Updated " + new Date(data.generated_at).toLocaleString();
    } catch (err) {
      $("empty").textContent = "Couldn't load the release data yet. The first daily update fills it in.";
    }
    render();
  }
  init();
})();
