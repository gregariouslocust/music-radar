// Music Radar: albums reviewed by the outlets we follow, day by day, plus a
// Today / This week / This month, ranked by combined critic score. The view lives in the URL hash.
(() => {
  const state = { tab: "today", genre: "" };
  const KEYS = ["tab", "genre"];
  let data = { releases: [], genres: {} };

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const ext = (url, text, cls = "") => `<a${cls ? ` class="${cls}"` : ""} href="${esc(url)}" target="_blank" rel="noopener">${text}</a>`;

  function readHash() {
    const p = new URLSearchParams(location.hash.slice(1));
    for (const k of KEYS) if (p.has(k)) state[k] = p.get(k);
    if (!["today", "week", "month"].includes(state.tab)) state.tab = "today";
  }
  function writeHash() {
    const p = new URLSearchParams();
    for (const k of KEYS) if (state[k]) p.set(k, state[k]);
    history.replaceState(null, "", "#" + p.toString());
  }

  // ---- dates (all in the viewer's own time zone) ---------------------------
  const localIso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const parseDay = (s) => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
  const fmtDay = (s, opts = { month: "short", day: "numeric" }) => (s && s.length === 10 ? parseDay(s).toLocaleDateString(undefined, opts) : s || "");
  const reviewDay = (x) => (x.published ? localIso(new Date(x.published)) : "");
  const addDays = (d, n) => { const c = new Date(d); c.setDate(c.getDate() + n); return c; };
  function weekRange(back) {
    const now = new Date(); now.setHours(0, 0, 0, 0);
    const monday = addDays(now, -((now.getDay() + 6) % 7) - 7 * back);
    return [localIso(monday), localIso(addDays(monday, 6))];
  }
  function dayHeading(d) {
    const today = localIso(new Date()), yest = localIso(addDays(new Date(), -1));
    const name = fmtDay(d, { weekday: "long", month: "long", day: "numeric" });
    return d === today ? `Today · ${name}` : d === yest ? `Yesterday · ${name}` : name;
  }

  // ---- reviews of an album ----------------------------------------------------
  // Every review, plus critics' picks that point at their own page (Best New Music etc.).
  function reviewsOf(r) {
    const picks = {};
    for (const p of r.picks || []) picks[p.url] = p;
    const list = (r.reviews || []).map((x) => ({ ...x, pick: picks[x.url] }));
    for (const p of r.picks || []) {
      if (!list.some((x) => x.url === p.url)) list.push({ source: p.outlet, url: p.url, published: p.published || r.first_seen, pick: p });
    }
    // Blog and news write-ups from the outlets we follow count too, without a score.
    for (const b of r.buzz || []) {
      if (!list.some((x) => x.url === b.url)) list.push({ source: b.source, url: b.url, published: b.published, writeup: b.title });
    }
    for (const x of list) x.outlet = (r.outlets || []).find((o) => o.url === x.url)?.name || x.source;
    return list.sort((a, b) => (a.published || "").localeCompare(b.published || ""));
  }
  const scoreClass = (s) => (s == null ? "none" : s >= 80 ? "high" : s >= 65 ? "mid" : "low");
  function scoreBox(r, revs) {
    const n = revs.filter((x) => x.score != null).length;
    if (r.score == null) return `<div class="scorebox none"><b>–</b><span>${revs.length} outlet${revs.length === 1 ? "" : "s"}</span></div>`;
    return `<div class="scorebox ${scoreClass(r.score)}" title="Average of ${n} critic score${n === 1 ? "" : "s"}, out of 100"><b>${Math.round(r.score)}</b><span>${revs.length} outlet${revs.length === 1 ? "" : "s"}</span></div>`;
  }
  const pickTag = (x) => (x.pick ? `<span class="pick">${esc(x.pick.badge)}</span> ` : "");

  function cover(r, cls = "") {
    const src = r.cover || (r.musicbrainz_id ? `https://coverartarchive.org/release-group/${r.musicbrainz_id}/front-500` : "");
    const hue = [...(r.artist + r.title)].reduce((a, c) => a + c.charCodeAt(0), 0) % 360;
    const ph = `<div class="ph" style="--h:${hue}">${esc((r.artist || "?").slice(0, 1))}</div>`;
    return `<div class="cover ${cls}">${ph}${src ? `<img src="${esc(src)}" alt="" loading="lazy" onerror="this.remove()">` : ""}</div>`;
  }
  function listen(r) {
    const q = encodeURIComponent(`${r.artist} ${r.title}`);
    const out = [
      ["Spotify", `https://open.spotify.com/search/${q}`],
      ["Apple Music", r.apple_url || `https://music.apple.com/us/search?term=${q}`],
      ["YouTube Music", `https://music.youtube.com/search?q=${q}`],
      ["Bandcamp", `https://bandcamp.com/search?q=${q}&item_type=a`],
    ];
    return `<div class="links">${out.map(([n, u]) => ext(u, n)).join("")}${ext(`https://www.albumoftheyear.org/search/?q=${q}`, "Album of the Year")}</div>`;
  }
  const meta = (r) => [esc(r.type || "Album") + (r.reissue ? ' <span class="reissue">Reissue</span>' : ""), r.date && r.date_source === "release" ? `released ${esc(fmtDay(r.date))}` : "",
    ...(r.genres || []).slice(0, 2).map(esc)].filter(Boolean).join(" · ");

  // ---- daily ------------------------------------------------------------------
  // Wikipedia's summary when the album has an article; otherwise the standfirst of
  // its first review, which usually says what the album is.
  function description(r, revs) {
    if (r.description) {
      const src = r.description_url ? ` <cite>${ext(r.description_url, esc(r.description_source || "Wikipedia"))}</cite>` : "";
      return [`<p class="desc">${esc(r.description)}${src}</p>`, null];
    }
    const x = [...revs].sort((a, b) => (a.published || "").localeCompare(b.published || "")).find((v) => v.blurb && v.blurb.trim().length > 25);
    if (!x) return ["", null];
    return [`<p class="desc">${esc(x.blurb)} <cite>${ext(x.url, "via " + esc(x.outlet))}</cite></p>`, x.url];
  }

  // The full album card: cover, score, a short description, then every review.
  function albumCard(r, rank) {
    const revs = reviewsOf(r).sort((a, b) => (b.score ?? -1) - (a.score ?? -1) || (b.published || "").localeCompare(a.published || ""));
    const [desc, usedUrl] = description(r, revs);
    const rows = revs.map((x) => `<li><span class="outlet">${esc(x.outlet)}</span><span class="rscore">${x.raw ? esc(x.raw) : x.writeup ? '<span class="wu">Write-up</span>' : ""}</span>` +
      `<span class="q">${pickTag(x)}${x.blurb && x.url !== usedUrl ? "“" + esc(x.blurb) + "”" : x.writeup ? esc(x.writeup) : ""}</span>${ext(x.url, x.writeup ? "Read" : "Read review")}</li>`).join("");
    return `<li class="album${rank ? " ranked" : ""}">${rank ? `<div class="rank">${rank}</div>` : ""}${cover(r)}<div class="body">
      <div class="head"><div><h3>${esc(r.title)}</h3><p class="artist">${esc(r.artist)}</p><p class="meta">${meta(r)}</p></div></div>
      ${desc}<ul class="reviews">${rows}</ul>${listen(r)}</div></li>`;
  }
  const dailyCard = (r) => albumCard(r);

  function renderToday(pool) {
    const d = localIso(new Date());
    const list = pool.filter((r) => reviewsOf(r).some((x) => reviewDay(x) === d))
      .sort((a, b) => (b.score ?? -1) - (a.score ?? -1));
    $("summary").textContent = `${fmtDay(d, { weekday: "long", month: "long", day: "numeric" })} · ` +
      (list.length ? `${list.length} album${list.length === 1 ? "" : "s"} reviewed or written up today` : "no album reviews yet today. Check This week for the latest.");
    $("list").className = "albums";
    $("list").innerHTML = list.map((r) => dailyCard(r, d)).join("");
  }

  // ---- weekly -----------------------------------------------------------------
  function renderRange(pool) {
    const now = new Date();
    const [start, end] = state.tab === "month"
      ? [localIso(new Date(now.getFullYear(), now.getMonth(), 1)), localIso(now)]
      : weekRange(0);
    const list = pool.filter((r) => reviewsOf(r).some((x) => { const d = reviewDay(x); return d >= start && d <= end; }));
    list.sort((a, b) => (b.score ?? -1) - (a.score ?? -1) || reviewsOf(b).length - reviewsOf(a).length);
    const label = state.tab === "month" ? fmtDay(start, { month: "long", year: "numeric" }) : `Week of ${fmtDay(start, { month: "long", day: "numeric" })}`;
    $("summary").textContent = `${label} · ` +
      (list.length ? `${list.length} album${list.length === 1 ? "" : "s"} covered, ranked by average critic score, then number of outlets` : "no album reviews yet");
    $("list").className = "albums";
    $("list").innerHTML = list.map((r, i) => albumCard(r, i + 1)).join("");
  }

  // ---- shell ------------------------------------------------------------------
  const pill = (label, value, count, on) =>
    `<button class="${on ? "on" : ""}" data-v="${esc(value)}">${esc(label)}${count != null ? `<span>${count}</span>` : ""}</button>`;

  function render() {
    writeHash();
    document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === state.tab));

    const reviewed = data.releases.filter((r) => reviewsOf(r).length);
    const gCount = {};
    reviewed.forEach((r) => (r.genres || []).forEach((g) => (gCount[g] = (gCount[g] || 0) + 1)));
    $("genres").innerHTML = pill("All", "", null, !state.genre) +
      Object.keys(data.genres).filter((g) => gCount[g]).map((g) => pill(g, g, null, state.genre === g)).join("");
    const pool = state.genre ? reviewed.filter((r) => (r.genres || []).includes(state.genre)) : reviewed;
    (state.tab === "today" ? renderToday : renderRange)(pool);
  }

  function bind() {
    $("tabs").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { state.tab = b.dataset.tab; render(); } });
    for (const k of ["genres"]) {
      $(k).addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { state[k === "genres" ? "genre" : k] = b.dataset.v; render(); } });
    }
  }

  async function init() {
    readHash(); bind();
    try {
      const res = await fetch("data/releases.json", { cache: "no-cache" });
      data = await res.json();
    } catch (err) {
      $("summary").textContent = "Couldn't load the review data.";
    }
    $("following").textContent = (data.outlets || []).length ? `Reviews from: ${data.outlets.join(", ")}.` : "";
    if (data.generated_at) $("updated").textContent = `Updated ${new Date(data.generated_at).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" })}`;
    render();
  }
  init();
})();
