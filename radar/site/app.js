// Music Radar page. Reads data/radar.json and shows three views, each for today,
// the past 7 days or the past 30 days. Filters live in the link so a view can be shared.
(function () {
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const DAY = 86400000;
  const RADAR_MIN = 25;
  const PER_DAY = 25;

  const VIEWS = {
    releases: { dek: "Albums and EPs out today, this week and this month, with every critic review we could find.",
      sorts: [["day", "By release day"], ["attention", "Most attention"], ["score", "Top score"]] },
    reviewed: { dek: "Every album the major outlets reviewed, with each outlet's score and our combined score.",
      sorts: [["score", "Top score"], ["count", "Most reviewed"], ["newest", "Newest review"]] },
    radar: { dek: "New releases the big outlets haven't reviewed yet, but charts, listeners, blogs or Bandcamp say are worth a listen.",
      sorts: [["radar", "Strongest signal"], ["day", "By release day"]] },
  };

  let data = null;
  let state = { view: "releases", period: "week", genre: "", sub: "", sort: "" };
  const expanded = new Set();

  function readHash() {
    const p = new URLSearchParams(location.hash.slice(1));
    state = {
      view: VIEWS[p.get("view")] ? p.get("view") : "releases",
      period: ["today", "week", "month"].includes(p.get("period")) ? p.get("period") : "week",
      genre: p.get("genre") || "", sub: p.get("sub") || "", sort: p.get("sort") || "",
    };
    if (!VIEWS[state.view].sorts.some(([k]) => k === state.sort)) state.sort = VIEWS[state.view].sorts[0][0];
  }
  function writeHash() {
    const p = new URLSearchParams();
    p.set("view", state.view); p.set("period", state.period);
    if (state.genre) p.set("genre", state.genre);
    if (state.sub) p.set("sub", state.sub);
    if (state.sort !== VIEWS[state.view].sorts[0][0]) p.set("sort", state.sort);
    history.replaceState(null, "", "#" + p.toString());
  }

  // Dates are compared as local calendar days.
  const localDay = (d) => { const x = new Date(d); return new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime(); };
  const dayOf = (iso) => { const [y, m, d] = iso.slice(0, 10).split("-").map(Number); return new Date(y, m - 1, d).getTime(); };
  const today = () => localDay(Date.now());
  function inPeriod(t) {
    const t0 = today();
    if (state.period === "today") return t === t0;
    const span = state.period === "week" ? 6 : 29;
    return t <= t0 && t >= t0 - span * DAY;
  }
  const reviewDay = (r) => localDay(r.date);
  const majorReviews = (a) => a.reviews;

  function pool(view) {
    return data.albums.filter((a) => {
      if (view === "releases") return a.release_date && a.confirmed && inPeriod(dayOf(a.release_date));
      if (view === "reviewed") return a.reviews.some((r) => inPeriod(reviewDay(r)));
      return !a.reviews.length && a.radar >= RADAR_MIN && a.release_date && inPeriod(dayOf(a.release_date));
    });
  }
  function filtered(list) {
    return list.filter((a) => (!state.genre || a.genres.includes(state.genre)) && (!state.sub || a.subgenres.includes(state.sub)));
  }
  const attention = (a) => a.reviews.length * 40 + (a.score || 0) / 4 + a.radar + (a.blogs.length * 10);
  function sortList(list) {
    const by = {
      day: (a, b) => (b.release_date || "").localeCompare(a.release_date || "") || attention(b) - attention(a),
      attention: (a, b) => attention(b) - attention(a),
      score: (a, b) => (b.score ?? -1) - (a.score ?? -1) || b.reviews.length - a.reviews.length,
      count: (a, b) => b.reviews.length - a.reviews.length || (b.score ?? -1) - (a.score ?? -1),
      newest: (a, b) => lastReview(b).localeCompare(lastReview(a)),
      radar: (a, b) => b.radar - a.radar,
    }[state.sort];
    return list.slice().sort(by);
  }
  const lastReview = (a) => a.reviews.reduce((m, r) => (r.date > m ? r.date : m), "");

  // ---------------------------------------------------------------- rendering
  function fmtDay(t) {
    const diff = Math.round((today() - t) / DAY);
    const d = new Date(t);
    const label = d.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
    return diff === 0 ? `Today, ${label}` : diff === 1 ? `Yesterday, ${label}` : label;
  }
  const shortDate = (iso) => new Date(dayOf(iso)).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
  const hue = (s) => [...s].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7);
  const scoreClass = (s) => (s >= 75 ? "high" : s >= 60 ? "mid" : "low");
  const q = encodeURIComponent;

  function cover(a) {
    const ph = `<div class="ph" style="--h:${hue(a.artist + a.title)}">${esc((a.title || "?").trim()[0] || "?")}</div>`;
    if (!a.cover) return `<div class="cover">${ph}</div>`;
    return `<div class="cover">${ph}<img loading="lazy" alt="" src="${esc(a.cover)}" onerror="this.remove()"></div>`;
  }

  function card(a, opts = {}) {
    const meta = [a.type !== "Album" ? a.type : "", a.release_date ? `Out ${shortDate(a.release_date)}` : "", a.label, a.genres.slice(0, 2).join(", ")]
      .filter(Boolean).map(esc).join(" · ");
    const tags = (a.reissue ? `<span class="tag">Reissue</span>` : "") + (!a.on_streaming ? `<span class="tag">Not on Deezer or Apple yet</span>` : "");
    const desc = a.description
      ? `<p class="desc">${esc(a.description.text)}${a.description.url ? ` <a href="${esc(a.description.url)}" target="_blank" rel="noopener">${a.description.from_review ? esc(a.description.source) : esc(a.description.source)}</a>` : ""}</p>` : "";
    const scored = a.reviews.filter((r) => r.score != null).length;
    const verdict = a.score != null
      ? `<p class="verdict ${scoreClass(a.score)}">Our score <b>${a.score}</b> <span>from ${scored} scored review${scored === 1 ? "" : "s"}${a.reviews.length > scored ? `, ${a.reviews.length} review${a.reviews.length === 1 ? "" : "s"} in all` : ""}</span></p>`
      : a.reviews.length ? `<p class="verdict"><span>${a.reviews.length} review${a.reviews.length === 1 ? "" : "s"}, no scores published yet</span></p>` : "";
    const why = !a.reviews.length && a.radar_why.length ? `<ul class="why">${a.radar_why.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>` : "";
    const reviews = a.reviews.length ? `<ul class="reviews">${a.reviews.slice().sort((x, y) => (y.score ?? -1) - (x.score ?? -1)).map((r) => `
      <li><span class="outlet">${esc(r.outlet)}</span>
        <span class="rscore ${r.score == null ? "none" : ""}">${r.raw ? esc(r.raw.replace(/\.0\//, "/")) : "–"}</span>
        <span class="q">${r.badge ? `<span class="pick">${esc(r.badge)}</span>` : ""}${a.description && a.description.from_review && a.description.url === r.url ? "" : esc(r.quote || "")}</span>
        <a class="read" href="${esc(r.url)}" target="_blank" rel="noopener">Read ↗</a></li>`).join("")}</ul>` : "";
    const blogs = a.blogs.length ? `<p class="also">Also covered by ${dedupe(a.blogs).map((b) => `<a href="${esc(b.url)}" target="_blank" rel="noopener">${esc(b.outlet)}</a>`).join(", ")}</p>` : "";
    const term = q(`${a.artist} ${a.title}`);
    const links = [
      ["Spotify", `https://open.spotify.com/search/${term}`],
      ["Apple Music", a.links.apple || `https://music.apple.com/us/search?term=${term}`],
      ["Deezer", a.links.deezer],
      ["YouTube Music", `https://music.youtube.com/search?q=${term}`],
      ["Bandcamp", `https://bandcamp.com/search?q=${term}&item_type=a`],
      ["Album of the Year", `https://www.albumoftheyear.org/search/albums/?q=${term}`],
      ["RYM", `https://rateyourmusic.com/search?searchterm=${term}&searchtype=l`],
    ].filter(([, u]) => u).map(([n, u]) => `<a href="${esc(u)}" target="_blank" rel="noopener">${n}</a>`).join("");
    const rank = opts.rank ? `<span class="rank">${opts.rank}.</span>` : "";
    return `<li class="album${opts.compact ? " compact" : ""}">${cover(a)}<div class="body">
      <h3>${rank}${esc(a.title)}${tags}</h3><p class="artist">${esc(a.artist)}</p><p class="meta">${meta}</p>
      ${desc}${verdict}${why}${reviews}${blogs}<div class="links">${links}</div></div></li>`;
  }
  const dedupe = (bs) => { const seen = new Set(); return bs.filter((b) => !seen.has(b.outlet) && seen.add(b.outlet)); };

  function render() {
    writeHash();
    const view = VIEWS[state.view];
    $("dek").textContent = view.dek;
    document.querySelectorAll("#views button").forEach((b) => {
      b.classList.toggle("on", b.dataset.view === state.view);
      const n = filtered(pool(b.dataset.view)).length;
      b.innerHTML = `${esc(b.textContent.replace(/\s*\d+$/, ""))} <span>${n}</span>`;
    });
    document.querySelectorAll("#periods button").forEach((b) => b.classList.toggle("on", b.dataset.period === state.period));
    $("sort").innerHTML = view.sorts.map(([k, l]) => `<option value="${k}"${k === state.sort ? " selected" : ""}>${l}</option>`).join("");

    const base = pool(state.view);
    // genre pills with counts in the current view and period
    const gcount = {};
    base.forEach((a) => a.genres.forEach((g) => (gcount[g] = (gcount[g] || 0) + 1)));
    const gs = Object.keys(data.genres).filter((g) => gcount[g] || g === state.genre);
    $("genres").innerHTML = [`<button data-genre="" class="${state.genre ? "" : "on"}">All<span>${base.length}</span></button>`]
      .concat(gs.map((g) => `<button data-genre="${esc(g)}" class="${g === state.genre ? "on" : ""}">${esc(g)}<span>${gcount[g] || 0}</span></button>`)).join("");
    if (state.genre) {
      const scount = {};
      base.filter((a) => a.genres.includes(state.genre)).forEach((a) => a.subgenres.forEach((s) => (scount[s] = (scount[s] || 0) + 1)));
      const ss = (data.genres[state.genre] || []).filter((s) => scount[s]);
      $("subrow").hidden = !ss.length;
      $("subs").innerHTML = [`<button data-sub="" class="${state.sub ? "" : "on"}">All ${esc(state.genre)}</button>`]
        .concat(ss.map((s) => `<button data-sub="${esc(s)}" class="${s === state.sub ? "on" : ""}">${esc(s)}<span>${scount[s]}</span></button>`)).join("");
    } else $("subrow").hidden = true;

    const list = sortList(filtered(base));
    const periodName = { today: "today", week: "in the past 7 days", month: "in the past 30 days" }[state.period];
    const noun = { releases: "new releases", reviewed: "reviewed albums", radar: "releases on the radar" }[state.view];
    $("summary").textContent = list.length ? `${list.length} ${noun} ${periodName}${state.genre ? ` in ${state.sub || state.genre}` : ""}.` : "";
    if (!list.length) {
      $("list").innerHTML = `<p class="empty">Nothing here ${periodName} yet${state.genre ? " for this genre" : ""}. ${state.period === "today" ? "Try This week." : ""}</p>`;
      return;
    }
    let html = "";
    if (state.sort === "day") {
      const groups = new Map();
      list.forEach((a) => { const d = dayOf(a.release_date); if (!groups.has(d)) groups.set(d, []); groups.get(d).push(a); });
      for (const [d, items] of groups) {
        const open = expanded.has(d);
        const shown = open ? items : items.slice(0, PER_DAY);
        html += `<div class="dayhead"><h2>${esc(fmtDay(d))}</h2><span>${items.length} release${items.length === 1 ? "" : "s"}</span></div>`;
        html += `<ol class="albums">${shown.map((a) => card(a, { compact: !a.reviews.length && !a.description })).join("")}</ol>`;
        if (items.length > shown.length) html += `<button class="more" data-day="${d}">Show ${items.length - shown.length} more from this day</button>`;
      }
    } else {
      const limit = expanded.has("all") ? list.length : 60;
      html = `<ol class="albums">${list.slice(0, limit).map((a, i) => card(a, { rank: state.view !== "releases" ? i + 1 : 0 })).join("")}</ol>`;
      if (list.length > limit) html += `<button class="more" data-day="all">Show ${list.length - limit} more</button>`;
    }
    $("list").innerHTML = html;
  }

  function bind() {
    $("views").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return;
      state.view = b.dataset.view; state.sort = VIEWS[state.view].sorts[0][0]; expanded.clear(); render(); });
    $("periods").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; state.period = b.dataset.period; expanded.clear(); render(); });
    $("sort").addEventListener("change", (e) => { state.sort = e.target.value; render(); });
    $("genres").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; state.genre = b.dataset.genre; state.sub = ""; render(); });
    $("subs").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; state.sub = b.dataset.sub; render(); });
    $("list").addEventListener("click", (e) => { const b = e.target.closest(".more"); if (!b) return;
      expanded.add(b.dataset.day === "all" ? "all" : Number(b.dataset.day)); render(); });
    window.addEventListener("hashchange", () => { readHash(); render(); });
  }

  readHash();
  bind();
  fetch("data/radar.json", { cache: "no-cache" }).then((r) => r.json()).then((d) => {
    data = d;
    const when = new Date(d.generated_at);
    $("following").textContent = `Updated ${when.toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" })}. Reviews from ${d.outlets.join(", ")}. Blog coverage from ${d.blogs.join(", ")}.`;
    render();
  }).catch(() => { $("list").innerHTML = `<p class="empty">Couldn't load the album list. Try refreshing.</p>`; });
})();
