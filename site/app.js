// Music Radar: albums reviewed by the outlets we follow, day by day, plus a
// weekly scoreboard that aggregates every review. The view lives in the URL hash.
(() => {
  const state = { tab: "daily", days: "7", week: "0", genre: "" };
  const KEYS = ["tab", "days", "week", "genre"];
  let data = { releases: [], genres: {} };

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const ext = (url, text, cls = "") => `<a${cls ? ` class="${cls}"` : ""} href="${esc(url)}" target="_blank" rel="noopener">${text}</a>`;

  function readHash() {
    const p = new URLSearchParams(location.hash.slice(1));
    for (const k of KEYS) if (p.has(k)) state[k] = p.get(k);
    if (!["daily", "weekly"].includes(state.tab)) state.tab = "daily";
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
  function dailyCard(r, day) {
    const revs = reviewsOf(r);
    const today = revs.filter((x) => reviewDay(x) === day);
    const other = revs.filter((x) => reviewDay(x) !== day);
    const rows = today.map((x) => `<li><span class="outlet">${esc(x.outlet)}</span><span class="rscore">${x.raw ? esc(x.raw) : x.writeup ? '<span class="wu">Write-up</span>' : ""}</span>` +
      `<span class="q">${pickTag(x)}${x.blurb ? "“" + esc(x.blurb) + "”" : x.writeup ? esc(x.writeup) : ""}</span>${ext(x.url, x.writeup ? "Read" : "Read review")}</li>`).join("");
    const earlier = other.length ? `<p class="also">Also reviewed by ${other.map((x) => ext(x.url, esc(x.outlet) + (x.raw ? ` (${esc(x.raw)})` : ""))).join(", ")}</p>` : "";
    return `<li class="album">${cover(r)}<div class="body">
      <div class="head"><div><h3>${esc(r.title)}</h3><p class="artist">${esc(r.artist)}</p><p class="meta">${meta(r)}</p></div>${scoreBox(r, revs)}</div>
      <ul class="reviews">${rows}</ul>${earlier}${listen(r)}</div></li>`;
  }

  function renderDaily(pool) {
    const days = Number(state.days) || 7;
    const start = localIso(addDays(new Date(), -(days - 1))), end = localIso(new Date());
    const byDay = {};
    for (const r of pool) {
      const ds = new Set(reviewsOf(r).map(reviewDay).filter((d) => d >= start && d <= end));
      for (const d of ds) (byDay[d] = byDay[d] || []).push(r);
    }
    const order = Object.keys(byDay).sort().reverse();
    const total = order.reduce((n, d) => n + byDay[d].length, 0);
    $("summary").textContent = total ? `${total} album${total === 1 ? "" : "s"} reviewed or written up in the last ${days} days` : "No album reviews in this range yet.";
    let html = "";
    for (const d of order) {
      const list = byDay[d].sort((a, b) => (b.score ?? -1) - (a.score ?? -1));
      html += `<li class="dayhead"><h2>${esc(dayHeading(d))}</h2><span>${list.length} album${list.length === 1 ? "" : "s"}</span></li>`;
      html += list.map((r) => dailyCard(r, d)).join("");
    }
    $("list").className = "albums";
    $("list").innerHTML = html;
  }

  // ---- weekly -----------------------------------------------------------------
  function renderWeekly(pool) {
    const [start, end] = weekRange(Number(state.week) || 0);
    const list = pool.filter((r) => reviewsOf(r).some((x) => { const d = reviewDay(x); return d >= start && d <= end; }));
    list.sort((a, b) => (b.score ?? -1) - (a.score ?? -1) || reviewsOf(b).length - reviewsOf(a).length);
    $("summary").textContent = `${fmtDay(start, { month: "long", day: "numeric" })} – ${fmtDay(end, { month: "long", day: "numeric" })} · ` +
      (list.length ? `${list.length} album${list.length === 1 ? "" : "s"} covered, ranked by average critic score, then number of outlets` : "no album reviews yet");
    $("list").className = "board";
    $("list").innerHTML = list.map((r, i) => {
      const revs = reviewsOf(r);
      const chips = revs.map((x) => ext(x.url, `<b>${esc(x.outlet)}</b>${x.raw ? " " + esc(x.raw) : ""}${x.pick ? " ★" : ""}`, x.writeup ? "chip wu" : "chip")).join("");
      return `<li class="boardrow">
        <div class="rank">${i + 1}</div>${cover(r, "tiny")}
        <div class="who"><h3>${esc(r.title)}</h3><p class="artist">${esc(r.artist)}</p><div class="chips">${chips}</div>${listen(r)}</div>
        ${scoreBox(r, revs)}
      </li>`;
    }).join("");
  }

  // ---- shell ------------------------------------------------------------------
  const pill = (label, value, count, on) =>
    `<button class="${on ? "on" : ""}" data-v="${esc(value)}">${esc(label)}${count != null ? `<span>${count}</span>` : ""}</button>`;

  function render() {
    writeHash();
    document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === state.tab));
    for (const k of ["days", "week"]) document.querySelectorAll(`#${k} button`).forEach((b) => b.classList.toggle("on", b.dataset.v === state[k]));
    $("daysRow").hidden = state.tab !== "daily";
    $("weekRow").hidden = state.tab !== "weekly";
    document.querySelectorAll("#week button").forEach((b) => {
      const [s, e] = weekRange(Number(b.dataset.v));
      b.title = `${fmtDay(s)} – ${fmtDay(e)}`;
    });

    const reviewed = data.releases.filter((r) => reviewsOf(r).length);
    const gCount = {};
    reviewed.forEach((r) => (r.genres || []).forEach((g) => (gCount[g] = (gCount[g] || 0) + 1)));
    $("genres").innerHTML = pill("All", "", null, !state.genre) +
      Object.keys(data.genres).filter((g) => gCount[g]).map((g) => pill(g, g, null, state.genre === g)).join("");
    const pool = state.genre ? reviewed.filter((r) => (r.genres || []).includes(state.genre)) : reviewed;
    (state.tab === "weekly" ? renderWeekly : renderDaily)(pool);
  }

  function bind() {
    $("tabs").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { state.tab = b.dataset.tab; render(); } });
    for (const k of ["days", "week", "genres"]) {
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
