// Music Radar: new releases ranked by critics' backing, plus a Coming soon calendar.
// The view lives in the URL hash so any view can be shared as a link.
(() => {
  const PAGE = 40;
  const state = { tab: "out", period: "month", order: "ranked", genre: "", sub: "", size: "emerging", shown: PAGE };
  let data = { releases: [], genres: {}, upcoming: [] };

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const KEYS = ["tab", "period", "order", "genre", "sub", "size"];

  function readHash() {
    const p = new URLSearchParams(location.hash.slice(1));
    for (const k of KEYS) if (p.has(k)) state[k] = p.get(k);
  }
  function writeHash() {
    const p = new URLSearchParams();
    for (const k of KEYS) if (state[k]) p.set(k, state[k]);
    history.replaceState(null, "", "#" + p.toString());
  }

  // ---- dates --------------------------------------------------------------
  const localIso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const parseDay = (s) => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
  const fmtDay = (s, opts = { month: "short", day: "numeric" }) => (s && s.length === 10 ? parseDay(s).toLocaleDateString(undefined, opts) : s || "");
  const dayOf = (r) => (r.date || r.first_seen || "").slice(0, 10);
  function inPeriod(r) {
    const d = dayOf(r);
    if (d.length < 10) return false;
    if (state.period === "today" && r.date_source === "review") return false;
    const days = { today: 0, week: 6, month: 29, quarter: 89 }[state.period] ?? 29;
    const start = new Date(); start.setDate(start.getDate() - days);
    return d >= localIso(start) && d <= localIso(new Date());
  }

  // ---- artist size --------------------------------------------------------
  const DEFAULT_AUDIENCE = { min_fans: 250, min_lastfm: 10000, tiers: [
    { id: "basement", name: "Basement", about: "≈25k–100k monthly listeners", fans: 1000, lastfm: 40000 },
    { id: "club", name: "Club", about: "≈100k–200k monthly listeners", fans: 2000, lastfm: 80000 },
    { id: "theater", name: "Theater", about: "≈200k–350k monthly listeners", fans: 3500, lastfm: 150000 },
    { id: "arena", name: "Arena", about: "≈350k–500k monthly listeners", fans: 6000, lastfm: 250000 },
  ] };
  const audience = () => (data.audience && data.audience.tiers ? data.audience : DEFAULT_AUDIENCE);
  function sizeOf(r) {
    const a = audience();
    const lf = r.lastfm_listeners != null;
    const v = lf ? r.lastfm_listeners : r.fans;
    if (v == null) return "unknown";
    if (v < (lf ? a.min_lastfm : a.min_fans)) return "small";
    for (const t of a.tiers) if (v <= (lf ? t.lastfm : t.fans)) return t.id;
    return "big";
  }
  const isEmerging = (s) => audience().tiers.some((t) => t.id === s);
  const sizeOk = (r) => state.size === "all" || (state.size === "emerging" ? isEmerging(sizeOf(r)) : sizeOf(r) === state.size);
  const playable = (r) => Boolean(r.deezer_url || r.apple_url || r.coverage > 0);

  // ---- cards --------------------------------------------------------------
  function cover(r, cls = "") {
    const src = r.cover || (r.musicbrainz_id ? `https://coverartarchive.org/release-group/${r.musicbrainz_id}/front-500` : "");
    const hue = [...(r.artist + r.title)].reduce((a, c) => a + c.charCodeAt(0), 0) % 360;
    const ph = `<div class="ph" style="--h:${hue}">${esc((r.artist || "?").slice(0, 1))}</div>`;
    return `<div class="cover ${cls}">${ph}${src ? `<img src="${esc(src)}" alt="" loading="lazy" onerror="this.remove()">` : ""}</div>`;
  }

  function links(r) {
    const q = encodeURIComponent(`${r.artist} ${r.title}`);
    const out = [
      ["Spotify", `https://open.spotify.com/search/${q}`],
      ["Apple Music", r.apple_url || `https://music.apple.com/us/search?term=${q}`],
      ["Bandcamp", `https://bandcamp.com/search?q=${q}&item_type=a`],
      ["YouTube", `https://music.youtube.com/search?q=${q}`],
    ];
    if (r.deezer_url) out.push(["Deezer", r.deezer_url]);
    return out.map(([n, u]) => `<a href="${esc(u)}" target="_blank" rel="noopener">${n}</a>`).join("");
  }

  function badges(r) {
    return (r.picks || []).map((p) =>
      `<a class="badge" href="${esc(p.url)}" target="_blank" rel="noopener"><b>${esc(p.outlet)}</b> ${esc(p.badge)}</a>`).join("");
  }

  function critics(r) {
    const scored = r.reviews.filter((x) => x.score != null);
    const parts = [];
    if (r.score != null) parts.push(`<span class="score">${(r.score / 10).toFixed(1)}</span> critics' average from ${scored.length} score${scored.length === 1 ? "" : "s"}`);
    const outlets = [...new Set([...r.reviews.map((x) => x.source), ...r.buzz.map((x) => x.source)])];
    if (outlets.length) parts.push(`Covered by ${outlets.slice(0, 5).map(esc).join(", ")}${outlets.length > 5 ? ` +${outlets.length - 5}` : ""}`);
    return parts.length ? `<p class="critics">${parts.join(" · ")}</p>` : "";
  }

  function quote(r) {
    const x = r.reviews.find((v) => v.blurb);
    if (!x) return "";
    return `<blockquote>“${esc(x.blurb)}” <cite><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.source)}</a>${x.raw ? `, ${esc(x.raw)}` : ""}</cite></blockquote>`;
  }

  function row(r, i) {
    const tier = audience().tiers.find((t) => t.id === sizeOf(r));
    const meta = [
      esc(r.type),
      r.date_source === "review" ? `reviewed ${esc(fmtDay(dayOf(r)))}` : `out ${esc(fmtDay(dayOf(r)))}`,
      tier ? `<span class="tier" title="${esc(tier.about)}">${esc(tier.name)}</span>` : "",
      ...r.genres.slice(0, 2).map(esc),
    ].filter(Boolean).join(" · ");
    return `<li class="item">
      <div class="num">${state.order === "ranked" ? i + 1 : ""}</div>
      ${cover(r)}
      <div class="info">
        <h2>${esc(r.title)}</h2>
        <p class="artist">${esc(r.artist)}</p>
        <p class="meta">${meta}</p>
        ${badges(r) ? `<div class="badges">${badges(r)}</div>` : ""}
        ${critics(r)}
        ${quote(r)}
        <div class="links">${links(r)}</div>
      </div>
    </li>`;
  }

  function soonCard(u) {
    const m = (u.mentions || [])[0];
    return `<li class="soon">
      ${cover(u, "small")}
      <div class="info">
        <p class="date">${esc(fmtDay(u.date, { weekday: "short", month: "short", day: "numeric" }))}</p>
        <h2>${esc(u.title)}</h2>
        <p class="artist">${esc(u.artist)}</p>
        <p class="meta">${esc(u.type || "Album")}${m ? ` · announced via <a href="${esc(m.url)}" target="_blank" rel="noopener">${esc(m.source)}</a>` : ""}</p>
        <div class="links">${u.apple_url ? `<a href="${esc(u.apple_url)}" target="_blank" rel="noopener">Pre-save on Apple Music</a>` : ""}${u.deezer_url ? `<a href="${esc(u.deezer_url)}" target="_blank" rel="noopener">Deezer</a>` : ""}</div>
      </div>
    </li>`;
  }

  // ---- filters ------------------------------------------------------------
  function pill(label, value, count, on, key, title = "") {
    return `<button class="${on ? "on" : ""}" data-k="${key}" data-v="${esc(value)}"${title ? ` title="${esc(title)}"` : ""}>${esc(label)}${count != null ? `<span>${count}</span>` : ""}</button>`;
  }

  function render() {
    writeHash();
    document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === state.tab));
    document.querySelectorAll("#period button").forEach((b) => b.classList.toggle("on", b.dataset.v === state.period));
    document.querySelectorAll("#order button").forEach((b) => b.classList.toggle("on", b.dataset.v === state.order));
    $("periodRow").hidden = state.tab !== "out";

    if (state.tab === "soon") return renderSoon();

    // Ranked shows only what critics or blogs backed; Newest shows every playable release.
    const pool = data.releases.filter((r) => playable(r) && inPeriod(r) && (state.order !== "ranked" || r.coverage > 0));
    const sized = pool.filter(sizeOk);

    const gCount = {};
    sized.forEach((r) => r.genres.forEach((g) => (gCount[g] = (gCount[g] || 0) + 1)));
    $("genres").innerHTML = pill("All", "", sized.length, !state.genre, "genre") +
      Object.keys(data.genres).filter((g) => gCount[g]).map((g) => pill(g, g, gCount[g], state.genre === g, "genre")).join("");

    let list = state.genre ? sized.filter((r) => r.genres.includes(state.genre)) : sized;
    $("subRow").hidden = !state.genre;
    if (state.genre) {
      const sc = {};
      list.forEach((r) => r.subgenres.forEach((s) => (sc[s] = (sc[s] || 0) + 1)));
      $("subgenres").innerHTML = pill("All " + state.genre, "", null, !state.sub, "sub") +
        (data.genres[state.genre] || []).filter((s) => sc[s]).map((s) => pill(s, s, sc[s], state.sub === s, "sub")).join("");
    }
    if (state.sub) list = list.filter((r) => r.subgenres.includes(state.sub));

    const genreOk = (r) => (!state.genre || r.genres.includes(state.genre)) && (!state.sub || r.subgenres.includes(state.sub));
    const sCount = { all: pool.filter(genreOk).length };
    pool.filter(genreOk).forEach((r) => { const s = sizeOf(r); sCount[s] = (sCount[s] || 0) + 1; });
    sCount.emerging = audience().tiers.reduce((n, t) => n + (sCount[t.id] || 0), 0);
    $("sizes").innerHTML = pill("All emerging", "emerging", sCount.emerging, state.size === "emerging", "size", "≈25k–500k monthly listeners") +
      audience().tiers.map((t) => pill(t.name, t.id, sCount[t.id] || 0, state.size === t.id, "size", t.about)).join("") +
      pill("Everyone", "all", sCount.all, state.size === "all", "size");

    list = [...list].sort(state.order === "ranked"
      ? (a, b) => b.rank - a.rank || (b.score ?? 0) - (a.score ?? 0) || dayOf(b).localeCompare(dayOf(a))
      : (a, b) => dayOf(b).localeCompare(dayOf(a)) || b.rank - a.rank);

    const when = { today: "today", week: "this week", month: "this month", quarter: "in the last 3 months" }[state.period];
    $("summary").textContent = list.length
      ? `${list.length} release${list.length === 1 ? "" : "s"} ${when}${state.order === "ranked" ? ", ranked by critics' backing" : ", newest first"}`
      : `Nothing ${when} matches these filters yet. Try a longer time range or "Everyone".`;
    $("list").className = "ranked";
    $("list").innerHTML = list.slice(0, state.shown).map(row).join("");
    $("more").hidden = list.length <= state.shown;
  }

  function renderSoon() {
    const today = localIso(new Date());
    const items = (data.upcoming || []).filter((u) => u.date >= today);
    $("genres").innerHTML = ""; $("sizes").innerHTML = ""; $("subRow").hidden = true;
    $("summary").textContent = items.length
      ? `${items.length} announced album${items.length === 1 ? "" : "s"} with release dates`
      : "No announced release dates yet. Albums named in blog announcements show up here once a store lists their date.";
    let html = "", month = "";
    for (const u of items) {
      const m = fmtDay(u.date, { month: "long", year: "numeric" });
      if (m !== month) { html += `<li class="month">${esc(m)}</li>`; month = m; }
      html += soonCard(u);
    }
    $("list").className = "soonlist";
    $("list").innerHTML = html;
    $("more").hidden = true;
  }

  function bind() {
    $("tabs").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { state.tab = b.dataset.tab; state.shown = PAGE; render(); } });
    $("period").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { state.period = b.dataset.v; state.shown = PAGE; render(); } });
    $("order").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { state.order = b.dataset.v; state.shown = PAGE; render(); } });
    $("controls").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-k]"); if (!b) return;
      state[b.dataset.k] = b.dataset.v;
      if (b.dataset.k === "genre") state.sub = "";
      state.shown = PAGE; render();
    });
    $("more").addEventListener("click", () => { state.shown += PAGE; render(); });
  }

  async function init() {
    readHash(); bind();
    try {
      const res = await fetch("../data/releases.json", { cache: "no-cache" });
      data = await res.json();
    } catch (err) {
      $("summary").textContent = "Couldn't load the release data.";
    }
    render();
  }
  init();
})();
