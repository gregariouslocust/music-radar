// Music Radar: a calendar of new albums, each with our critic score, the
// outlets' reviews and links to listen. The view lives in the URL hash.
(() => {
  const PAGE = 60;
  const state = { tab: "out", period: "week", sort: "date", show: "all", genre: "", sub: "", shown: PAGE };
  const KEYS = ["tab", "period", "sort", "show", "genre", "sub"];
  let data = { releases: [], genres: {}, upcoming: [] };

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const ext = (url, text, cls = "") => `<a${cls ? ` class="${cls}"` : ""} href="${esc(url)}" target="_blank" rel="noopener">${text}</a>`;

  function readHash() {
    const p = new URLSearchParams(location.hash.slice(1));
    for (const k of KEYS) if (p.has(k)) state[k] = p.get(k);
    if (state.sort === "ranked") state.sort = "top";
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
    const days = { today: 0, week: 6, month: 29, quarter: 89 }[state.period] ?? 6;
    const start = new Date(); start.setDate(start.getDate() - days);
    return d >= localIso(start) && d <= localIso(new Date());
  }
  function dayHeading(d) {
    const today = localIso(new Date());
    const y = new Date(); y.setDate(y.getDate() - 1);
    const name = fmtDay(d, { weekday: "long", month: "long", day: "numeric" });
    return d === today ? `Today · ${name}` : d === localIso(y) ? `Yesterday · ${name}` : name;
  }

  // ---- data helpers ---------------------------------------------------------
  const outletsOf = (r) => r.outlets || [];
  const reviewed = (r) => outletsOf(r).length > 0;
  const playable = (r) => Boolean(r.deezer_url || r.apple_url || reviewed(r));
  const scoreClass = (s) => (s == null ? "none" : s >= 80 ? "high" : s >= 65 ? "mid" : "low");

  // ---- pieces of a card -----------------------------------------------------
  function cover(r, cls = "") {
    const src = r.cover || (r.musicbrainz_id ? `https://coverartarchive.org/release-group/${r.musicbrainz_id}/front-500` : "");
    const hue = [...(r.artist + r.title)].reduce((a, c) => a + c.charCodeAt(0), 0) % 360;
    const ph = `<div class="ph" style="--h:${hue}">${esc((r.artist || "?").slice(0, 1))}</div>`;
    return `<div class="cover ${cls}">${ph}${src ? `<img src="${esc(src)}" alt="" loading="lazy" onerror="this.remove()">` : ""}</div>`;
  }

  function scoreBox(r) {
    const n = (r.reviews || []).filter((x) => x.score != null).length;
    if (r.score == null) return `<div class="scorebox none"><b>–</b><span>No score yet</span></div>`;
    return `<div class="scorebox ${scoreClass(r.score)}" title="Weighted average of ${n} critic score${n === 1 ? "" : "s"}, out of 100"><b>${Math.round(r.score)}</b><span>${n} score${n === 1 ? "" : "s"}</span></div>`;
  }

  function reviewList(r) {
    const rows = [];
    const seen = new Set();
    const picksByUrl = {};
    for (const p of r.picks || []) picksByUrl[p.url] = p;
    const reviews = [...(r.reviews || [])];
    for (const p of r.picks || []) if (!reviews.some((x) => x.url === p.url)) reviews.unshift({ source: p.outlet, url: p.url });
    for (const x of reviews) {
      if (seen.has(x.url)) continue;
      seen.add(x.url);
      const outlet = (outletsOf(r).find((o) => o.url === x.url) || {}).name || x.source;
      const pick = picksByUrl[x.url];
      rows.push(`<li><span class="outlet">${esc(outlet)}</span><span class="rscore">${x.raw ? esc(x.raw) : pick ? "" : "Review"}</span>` +
        `<span class="q">${pick ? `<span class="pick">${esc(pick.badge)}</span> ` : ""}${x.blurb ? "“" + esc(x.blurb) + "”" : ""}</span>${ext(x.url, "Read")}</li>`);
    }
    const mentions = outletsOf(r).filter((o) => o.kind === "mention" && !seen.has(o.url));
    const also = mentions.length ? `<p class="also">Also covered by ${mentions.map((o) => ext(o.url, esc(o.name))).join(", ")}</p>` : "";
    return (rows.length ? `<ul class="reviews">${rows.join("")}</ul>` : "") + also;
  }

  function listenLinks(r) {
    const q = encodeURIComponent(`${r.artist} ${r.title}`);
    const out = [
      ["Spotify", `https://open.spotify.com/search/${q}`],
      ["Apple Music", r.apple_url || `https://music.apple.com/us/search?term=${q}`],
      ["YouTube Music", `https://music.youtube.com/search?q=${q}`],
      ["Bandcamp", `https://bandcamp.com/search?q=${q}&item_type=a`],
    ];
    if (r.deezer_url) out.push(["Deezer", r.deezer_url]);
    const rate = [
      ["Album of the Year", `https://www.albumoftheyear.org/search/?q=${q}`],
      ["Rate Your Music", `https://rateyourmusic.com/search?searchterm=${q}&searchtype=l`],
      ["Metacritic", `https://www.metacritic.com/search/${q}/`],
    ];
    return `<div class="links"><span class="lbl">Listen</span>${out.map(([n, u]) => ext(u, n)).join("")}</div>` +
      `<div class="links"><span class="lbl">Ratings</span>${rate.map(([n, u]) => ext(u, n)).join("")}</div>`;
  }

  function card(r) {
    const meta = [esc(r.type || "Album"), r.date_source === "review" ? `reviewed ${esc(fmtDay(dayOf(r)))}` : `out ${esc(fmtDay(dayOf(r)))}`,
      ...(r.genres || []).slice(0, 2).map(esc), r.label ? esc(r.label) : ""].filter(Boolean).join(" · ");
    return `<li class="album">
      ${cover(r)}
      <div class="body">
        <div class="head">
          <div><h3>${esc(r.title)}</h3><p class="artist">${esc(r.artist)}</p><p class="meta">${meta}</p></div>
          ${scoreBox(r)}
        </div>
        ${reviewList(r)}
        ${listenLinks(r)}
      </div>
    </li>`;
  }

  function soonCard(u) {
    const ms = u.mentions || [];
    return `<li class="album soon">
      ${cover(u, "small")}
      <div class="body">
        <p class="date">${esc(fmtDay(u.date, { weekday: "short", month: "short", day: "numeric" }))}</p>
        <h3>${esc(u.title)}</h3><p class="artist">${esc(u.artist)}</p>
        <p class="meta">${esc(u.type || "Album")}${ms.length ? ` · announced via ${ms.slice(0, 3).map((m, i) => ext(m.url, esc((u.outlets || [])[i] || m.source))).join(", ")}` : ""}</p>
        <div class="links">${u.apple_url ? ext(u.apple_url, "Pre-save on Apple Music") : ""}${u.deezer_url ? ext(u.deezer_url, "Deezer") : ""}</div>
      </div>
    </li>`;
  }

  // ---- filters and rendering -------------------------------------------------
  const pill = (label, value, count, on, key) =>
    `<button class="${on ? "on" : ""}" data-k="${key}" data-v="${esc(value)}">${esc(label)}${count != null ? `<span>${count}</span>` : ""}</button>`;

  function render() {
    writeHash();
    document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === state.tab));
    for (const k of ["period", "sort", "show"]) document.querySelectorAll(`#${k} button`).forEach((b) => b.classList.toggle("on", b.dataset.v === state[k]));
    $("outControls").hidden = state.tab !== "out";
    if (state.tab === "soon") return renderSoon();

    const pool = data.releases.filter((r) => playable(r) && inPeriod(r) && (state.show === "all" || reviewed(r)));
    const gCount = {};
    pool.forEach((r) => (r.genres || []).forEach((g) => (gCount[g] = (gCount[g] || 0) + 1)));
    $("genres").innerHTML = pill("All", "", pool.length, !state.genre, "genre") +
      Object.keys(data.genres).filter((g) => gCount[g]).map((g) => pill(g, g, gCount[g], state.genre === g, "genre")).join("");
    let list = state.genre ? pool.filter((r) => (r.genres || []).includes(state.genre)) : pool;
    $("subRow").hidden = !state.genre;
    if (state.genre) {
      const sc = {};
      list.forEach((r) => (r.subgenres || []).forEach((s) => (sc[s] = (sc[s] || 0) + 1)));
      $("subgenres").innerHTML = pill("All " + state.genre, "", null, !state.sub, "sub") +
        (data.genres[state.genre] || []).filter((s) => sc[s]).map((s) => pill(s, s, sc[s], state.sub === s, "sub")).join("");
    }
    if (state.sub) list = list.filter((r) => (r.subgenres || []).includes(state.sub));

    const covered = (r) => outletsOf(r).length;
    const byDate = (a, b) => dayOf(b).localeCompare(dayOf(a)) || covered(b) - covered(a) || (b.score ?? -1) - (a.score ?? -1);
    const sorters = {
      date: byDate,
      top: (a, b) => (b.score ?? -1) - (a.score ?? -1) || covered(b) - covered(a) || byDate(a, b),
      covered: (a, b) => (b.rank || 0) - (a.rank || 0) || byDate(a, b),
    };
    list = [...list].sort(sorters[state.sort] || byDate);

    const when = { today: "today", week: "this week", month: "this month", quarter: "in the last 3 months" }[state.period];
    const nRev = list.filter(reviewed).length;
    $("summary").textContent = list.length
      ? `${list.length} release${list.length === 1 ? "" : "s"} ${when} · ${nRev} reviewed or covered by critics`
      : `Nothing ${when} matches these filters yet. Try a longer time range.`;

    const shown = list.slice(0, state.shown);
    let html = "";
    if (state.sort === "date") {
      let day = "";
      for (const r of shown) {
        const d = dayOf(r);
        if (d !== day) {
          day = d;
          const n = list.filter((x) => dayOf(x) === d).length;
          html += `<li class="dayhead"><h2>${esc(dayHeading(d))}</h2><span>${n} release${n === 1 ? "" : "s"}</span></li>`;
        }
        html += card(r);
      }
    } else {
      html = shown.map(card).join("");
    }
    $("list").innerHTML = html;
    $("more").hidden = list.length <= state.shown;
  }

  function renderSoon() {
    const today = localIso(new Date());
    const items = (data.upcoming || []).filter((u) => u.date >= today);
    $("summary").textContent = items.length
      ? `${items.length} announced album${items.length === 1 ? "" : "s"} with a release date`
      : "No announced release dates yet. Albums named in announcements show up here once a store lists their date.";
    let html = "", month = "";
    for (const u of items) {
      const m = fmtDay(u.date, { month: "long", year: "numeric" });
      if (m !== month) { html += `<li class="dayhead"><h2>${esc(m)}</h2></li>`; month = m; }
      html += soonCard(u);
    }
    $("list").innerHTML = html;
    $("more").hidden = true;
  }

  function bind() {
    $("tabs").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { state.tab = b.dataset.tab; state.shown = PAGE; render(); } });
    for (const k of ["period", "sort", "show"]) {
      $(k).addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { state[k] = b.dataset.v; state.shown = PAGE; render(); } });
    }
    $("outControls").addEventListener("click", (e) => {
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
      const res = await fetch("data/releases.json", { cache: "no-cache" });
      data = await res.json();
    } catch (err) {
      $("summary").textContent = "Couldn't load the release data.";
    }
    $("following").textContent = (data.outlets || []).length ? `Reviews and coverage from: ${data.outlets.join(", ")}.` : "";
    if (data.generated_at) $("updated").textContent = `Updated ${new Date(data.generated_at).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" })}`;
    render();
  }
  init();
})();
