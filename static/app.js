/* Menu Scout front end: plain JavaScript, no build step. Every number shown is computed by the app (Python) or here.
   Dec 8 (owner: "just data gathering for people to choose ... make the flow obvious ... simplify, simplify, simplify"):
   three steps, always visible: ① Area → ② Read menus → ③ Data. No targets, scores, notes or map. Dec 9: a plain Save (bookmark) is back. */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const nice = (s) => String(s ?? "").replace(/_/g, " ");
const cap = (s) => String(s ?? "").replace(/^[a-z]/, (c) => c.toUpperCase());
const title = (s) => (s && s === s.toUpperCase() && /[A-Z]{3}/.test(s) ? s.toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase()) : s || "");
const num = (n) => (n ?? 0).toLocaleString();
const api = async (path, body) => {
  const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || `Request failed (${r.status})`);
  return d;
};
const toast = (msg) => { const t = $("#toast"); t.textContent = msg; t.hidden = false; clearTimeout(t._h); t._h = setTimeout(() => (t.hidden = true), 3200); };
const store = { get(k, d) { try { return JSON.parse(localStorage.getItem("ms:" + k)) ?? d; } catch { return d; } }, set(k, v) { try { localStorage.setItem("ms:" + k, JSON.stringify(v)); } catch {} } };

const S = { st: null, areaId: store.get("area", null), step: "area", rows: [], q: "", sort: ["name", 1], job: null };
const LEAF = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none"><path d="M5 19c0-8 6-14 15-14-1 10-7 15-15 15v-1z" fill="#fff"/></svg>`;
const area = () => S.st?.areas.find((a) => a.id === S.areaId);
const v = (r, c, d) => r.counts?.[c]?.[d] || 0;
/* Spend so far, added up from every menu read (each read's cost is saved with it). */
const spentLine = (a) => { const all = (S.st?.areas || []).reduce((t, x) => t + (x.spent || 0), 0);
  return `Spent so far: $${(a.spent || 0).toFixed(2)} in ${esc(a.name)}${S.st.areas.length > 1 ? `, $${all.toFixed(2)} in all your areas` : ""}.`; };


/* ---------------- boot ---------------- */
async function load(step) {
  S.st = await api("/api/state");
  if (!S.st.areas.some((a) => a.id === S.areaId)) S.areaId = S.st.areas[0]?.id ?? null;
  const a = area();
  if (a) await loadRows();
  const scanJob = S.st.jobs.find((j) => j.area_id === S.areaId && j.kind === "scan");
  if (scanJob) watchScan(scanJob.id);
  S.step = step || (!a || a.places_status !== "ready" ? "area" : a.n_menus ? "data" : "read");
  render();
}
async function loadRows() { S.rows = await api(`/api/areas/${S.areaId}/restaurants`); }

function render() {
  const a = area(), ready = a && a.places_status === "ready", read = a?.n_menus || 0;
  const steps = [["area", "Area", a ? a.name : ""], ["read", "Read menus", ready && read ? `${num(read)} read` : ""], ["data", "Data", ""]];
  const can = { area: true, read: ready, data: ready && read > 0 };
  $("#app").innerHTML = `<header class="top"><div class="brand"><span class="logo">${LEAF}</span>Menu Scout</div>
      <nav class="steps">${steps.map(([k, l, sub], i) => `<button class="step ${S.step === k ? "on" : ""}" data-s="${k}" ${can[k] ? "" : "disabled"}>
        <span class="n">${i + 1}</span><span class="t">${l}${sub ? `<small>${esc(sub)}</small>` : ""}</span></button>`).join(`<span class="sep"></span>`)}</nav></header>
    <main id="page"></main>`;
  $$(".step").forEach((b) => (b.onclick = () => { S.step = b.dataset.s; render(); }));
  ({ area: stepArea, read: stepRead, data: stepData })[S.step]();
}

/* ---------------- ① Area ---------------- */
function stepArea() {
  const a = area();
  const loading = a && a.places_status === "loading";
  const ready = S.st.areas.filter((x) => x.places_status === "ready");
  $("#page").innerHTML = `<section class="panel">
    <h1>Which area?</h1>
    <p class="lead">Search a city, borough or neighbourhood. Menu Scout finds its restaurants from free, open map data.</p>
    <input id="q" class="input big" placeholder="e.g. Brooklyn, Oxford, Austin TX" autocomplete="off">
    <button class="link locate" id="loc">◎ Use my current location</button>
    <div id="res" class="results"></div>
    ${loading ? `<div class="loading"><b>Finding restaurants in ${esc(a.name)}…</b><div class="progress indet"><div></div></div><div class="muted small" id="msg">This takes 1–5 minutes, once per area.</div></div>` : ""}
    ${a?.places_status === "error" ? `<div class="note warn">${esc(a.name)} couldn't load: ${esc(a.error || "")}. Try a smaller area.</div>` : ""}
    ${ready.length ? `<h3>Your areas</h3><div class="results">${ready.map((x) => `<button class="arow" data-id="${x.id}"><b>${esc(x.name)}</b><span>${esc(x.display_name || "")} · ${num(x.n_places)} places · ${num(x.n_menus)} menus read</span></button>`).join("")}</div>` : ""}
  </section>`;
  $$(".arow[data-id]").forEach((b) => (b.onclick = async () => { S.areaId = +b.dataset.id; store.set("area", S.areaId); await loadRows(); S.step = area().n_menus ? "data" : "read"; render(); }));
  let h; const q = $("#q");
  q.oninput = () => { clearTimeout(h); h = setTimeout(search, 450); };
  q.onkeydown = (e) => { if (e.key === "Enter") { clearTimeout(h); search(); } };
  if (!loading) q.focus(); else pollPlaces();
  /* "Use my current location" (Dec 8): the browser asks permission, then the point goes to OpenStreetMap's place search
     (the same service as typed searches) to find the areas around it, smallest first. */
  $("#loc").onclick = () => {
    if (!navigator.geolocation) { $("#res").innerHTML = `<div class="note warn">This browser can't share your location. Type the area instead.</div>`; return; }
    $("#res").innerHTML = `<div class="muted small">Finding your location…</div>`;
    navigator.geolocation.getCurrentPosition(async (pos) => {
      $("#res").innerHTML = `<div class="muted small">Looking up the area you're in…</div>`;
      try { show(await api(`/api/near?lat=${pos.coords.latitude.toFixed(5)}&lon=${pos.coords.longitude.toFixed(5)}`), "No area found around your location. Type it instead."); }
      catch (e) { $("#res").innerHTML = `<div class="note warn">${esc(e.message)}</div>`; }
    }, (err) => { $("#res").innerHTML = `<div class="note warn">${err.code === 1 ? "Location access was blocked. Allow it in your browser, or type the area instead." : "Couldn't get your location. Type the area instead."}</div>`; },
    { timeout: 15000, maximumAge: 600000 });
  };
  async function search() {
    const text = q.value.trim(); if (text.length < 2) return;
    $("#res").innerHTML = `<div class="muted small">Searching…</div>`;
    try { show(await api("/api/search?q=" + encodeURIComponent(text)), "No match. Try adding the country."); }
    catch (e) { $("#res").innerHTML = `<div class="note warn">${esc(e.message)}</div>`; }
  }
  function show(rs, none) {
    try {
      $("#res").innerHTML = rs.length ? rs.map((r, i) => `<button class="arow" data-i="${i}"><b>${esc(r.display_name.split(", ").slice(0, 3).join(", "))}</b><span>${esc(r.display_name)} · about ${num(r.km2)} km²</span></button>`).join("") : `<div class="muted small">${none}</div>`;
      $$("#res .arow").forEach((b) => (b.onclick = async () => {
        const out = await api("/api/areas", rs[+b.dataset.i]);
        S.areaId = out.area_id; store.set("area", S.areaId);
        S.st = await api("/api/state");
        if (out.job) { S.step = "area"; render(); } else { await loadRows(); S.step = area().n_menus ? "data" : "read"; render(); }
      }));
    } catch (e) { $("#res").innerHTML = `<div class="note warn">${esc(e.message)}</div>`; }
  }
}
async function pollPlaces() {
  S.st = await api("/api/state");
  const j = S.st.jobs.find((j) => j.area_id === S.areaId && j.kind === "places");
  if (j && $("#msg")) $("#msg").textContent = j.message || "Working…";
  if (area()?.places_status === "loading") return setTimeout(pollPlaces, 1500);
  if (area()?.places_status === "ready") { await loadRows(); S.step = "read"; }
  render();
}

/* ---------------- ② Read menus ---------------- */
function stepRead() {
  // What a scan will actually pick (jobs.start_scan): restaurants with a website, not read yet, not a likely chain.
  const a = area(), j = S.job, left = S.rows.filter((r) => r.kind === "restaurant" && r.website && r.status === "not_scanned" && (r.same_name_count || 1) < 3).length;
  const unreadAny = S.rows.filter((r) => r.status === "not_scanned" && r.website).length;
  const running = j && j.state === "running";
  let body;
  if (running) {
    body = `<h1>${j.paused ? "Paused" : "Reading menus…"}</h1>
      <p class="lead">${progressLine(j)}. ${j.paused ? "Restaurants already being read will finish; press Resume to carry on." : "You can look at the data while it runs."}</p>
      ${progressBar(j)}
      <div class="row"><button class="btn primary" id="see">See the data</button>${controls(j)}</div>`;
  } else if (!left) {
    body = a.n_menus
      ? `<h1>All menus read</h1><p class="lead">Every restaurant in ${esc(a.name)} with a website has been read.</p><button class="btn primary" id="see">See the data</button>`
      : `<h1>Nothing to read here</h1><p class="lead">${esc(a.display_name || a.name)} has ${num(a.n_places)} food place${a.n_places === 1 ? "" : "s"}, but no restaurants with a website${unreadAny ? " (only cafés or bars)" : ""}. Is this the right place? Pick a bigger area or check the full name.</p><button class="btn primary" id="newarea">Choose another area</button>`;
  } else {
    const n0 = Math.min(50, left);
    body = `<h1>How many menus should we read?</h1>
      <p class="lead">${esc(a.name)} has <b>${num(a.n_places)}</b> food places. <b>${num(left)}</b> ${left === 1 ? "is a restaurant" : "are restaurants"} with a website we haven't read yet. We pick them at random, so the results are a fair sample.</p>
      <p class="small muted">We keep going until this many menus are read. Restaurants with no menu online, or fewer than 5 dishes, don't count, but trying them still costs a little, so the estimate includes them.</p>
      <div class="count"><input id="n" class="input num tnum" type="number" min="1" max="${left}" value="${n0}"><span>menus</span><span class="muted" id="est"></span></div>
      ${left > 1 ? `<input type="range" id="nr" min="1" max="${left}" value="${n0}">` : ""}
      <p class="small muted">${spentLine(a)}</p>
      ${S.st.has_key ? `<p class="small muted">Using your Anthropic API key ${esc(S.st.key_hint)}. <button class="link" id="chkey">Change</button></p>` : ""}
      <div id="keybox"></div><div id="err"></div>
      <button class="btn primary big" id="go">Read menus</button>`;
  }
  $("#page").innerHTML = `<section class="panel">${body}</section>`;
  if ($("#newarea")) $("#newarea").onclick = () => { S.step = "area"; render(); };
  if ($("#see")) $("#see").onclick = () => { S.step = "data"; render(); };
  bindControls();
  if (running || !left) return;
  const keyBox = () => { $("#keybox").innerHTML = `<label class="field" for="key">Your Anthropic API key</label><input id="key" class="input" type="password" placeholder="sk-ant-…" autocomplete="off">
      <p class="small muted">Reading menus uses your own key. Get one at <a href="https://console.anthropic.com/settings/keys" target="_blank" rel="noopener">console.anthropic.com</a>. It's saved only on this computer.</p>`; };
  if (!S.st.has_key) keyBox();
  if ($("#chkey")) $("#chkey").onclick = keyBox;
  const sync = (from) => { const n = Math.max(1, Math.min(left, +from.value || 1)); $("#n").value = n; if ($("#nr")) $("#nr").value = Math.min(n, +$("#nr").max); $("#est").textContent = `about $${(n * 0.01).toFixed(2)}–${(n * 0.02).toFixed(2)}`; };
  /* Cost range (Dec 9, measured): re-reading 10 Brooklyn menus at the default effort cost $0.092 in all (0.9¢ each); restaurants
     tried with no usable menu add a little. The 4–6¢ figure briefly shown on Dec 9 came from per-restaurant costs that
     counted other restaurants' calls too (fixed in analyze.Model.thread_cost). */
  $("#n").oninput = () => sync($("#n")); if ($("#nr")) $("#nr").oninput = () => sync($("#nr")); sync($("#n"));
  $("#go").onclick = async () => {
    const n = +$("#n").value, key = $("#key")?.value.trim();
    $("#go").disabled = true; $("#err").innerHTML = "";
    try {
      if (key) S.st = await api("/api/settings", { api_key: key });
      else if (!S.st.has_key) throw new Error("Add your Anthropic API key first.");
      // No spend cap (owner, Dec 8): a run goes until it has n menus, the area runs out, or the user stops it.
      const jb = await api(`/api/areas/${S.areaId}/scan`, { n, cost_cap: 1e9, kinds: ["restaurant"], skip_chains: true });
      S.job = { id: jb.id, state: "running", done: 0, total: n, spent: 0 }; watchScan(jb.id); render();
    } catch (e) { $("#err").innerHTML = `<div class="note warn">${esc(e.message)}</div>`; $("#go").disabled = false; }
  };
}
function watchScan(jid) {
  if (S._watching === jid) return; S._watching = jid;
  let last = 0;
  const tick = async () => {
    let j; try { j = await api(`/api/jobs/${jid}`); } catch { S._watching = null; return; }
    S.job = j;
    const done = j.state !== "running", refresh = Date.now() - last > 5000 || done;
    if (refresh) { last = Date.now(); await loadRows(); S.st = await api("/api/state"); }
    if (S.step === "read" || (done && S.step !== "area")) render();
    else if (S.step === "data") { updateBar(); if (refresh) drawTable(); }
    if (!done) return setTimeout(tick, 2000);
    S._watching = null; toast(j.message || "Done.");
  };
  tick();
}

/* ---------------- ③ Data ---------------- */
const COLS = [
  ["sv", "Saved", (r) => (r.starred ? 1 : 0)],
  ["name", "Restaurant", (r) => r.name.toLowerCase()],
  ["vs", "Vegan starters", (r) => v(r, "starter", "vegan")],
  ["vm", "Vegan mains", (r) => v(r, "main", "vegan")],
  ["vd", "Vegan desserts", (r) => v(r, "dessert", "vegan")],
  ["vp", "Vegan % of menu", (r) => r.vegan_share || 0],
  ["veg", "Vegetarian", (r) => (r.veg_core || 0) - (r.vegan_core || 0)],
  ["all", "All dishes", (r) => r.n_core || 0],
  ["egg", "Egg dishes", (r) => r.n_egg_dishes || 0],
  ["own", "Ownership", (r) => r.ownership || ""],
  ["scr", "Scratch kitchen", (r) => r.scratch || ""],
  ["em", "Contact", (r) => contactWays(r).length],
];
/* Save (Dec 9, owner): a plain bookmark, kept in the app's database (notes.starred). No ratings or stages. */
const starBtn = (r, big) => `<button class="star ${r.starred ? "on" : ""} ${big ? "btn" : ""}" data-save="${r.id}" title="${r.starred ? "Saved: click to unsave" : "Save this restaurant"}" aria-pressed="${!!r.starred}">${r.starred ? "★" : "☆"}${big ? (r.starred ? " Saved" : " Save") : ""}</button>`;
async function toggleSave(id) {
  const r = S.rows.find((x) => String(x.id) === String(id)); if (!r) return;
  r.starred = !r.starred;
  try { await api(`/api/areas/${S.areaId}/notes/${id}`, { starred: r.starred }); }
  catch (e) { r.starred = !r.starred; toast("Couldn't save: " + e.message); }
  drawTable(); savedCount();
  const b = $(`#drawer [data-save="${id}"]`); if (b) b.outerHTML = starBtn(r, true), bindDrawerSave();
}
const bindDrawerSave = () => { const b = $("#drawer [data-save]"); if (b) b.onclick = () => toggleSave(b.dataset.save); };
const savedCount = () => { const el = $("#savedn"); if (el) el.textContent = S.rows.filter((r) => r.status === "done" && r.starred).length; };
// Ways to reach a restaurant that its website gave (Dec 9, owner: "Contact" column instead of "Email").
const contactWays = (r) => [r.has_email && "Email", r.has_form && "Form", r.has_phone && "Phone", r.has_instagram && "Instagram"].filter(Boolean);
function stepData() {
  const a = area(), read = S.rows.filter((r) => r.status === "done").length, notRead = S.rows.length - read;
  $("#page").innerHTML = `<section class="data">
    <div class="dtop"><div class="grow"><h1>${num(read)} menus read in ${esc(a.name)}</h1>
      <p class="muted">${num(notRead)} of the area's ${num(S.rows.length)} food places aren't included: not picked yet, no website, or no menu online. Click a restaurant to see its full menu.</p>
      <p class="small muted">${spentLine(a)} Note: menus may occasionally be incomplete, for example when part of a menu is on a page or image we couldn't read.</p></div>
      <div class="row"><button class="btn" id="more">Read more menus</button><a class="btn primary" href="/api/areas/${S.areaId}/export.csv" download="menu-scout-${esc(a.name)}.csv">Download CSV</a></div></div>
    <div id="bar"></div>
    <div class="row"><input id="q" class="input grow" placeholder="Search name, cuisine or dish" value="${esc(S.q)}">
      <label class="savedonly"><input type="checkbox" id="saved" ${S.savedOnly ? "checked" : ""}> Saved only (<span id="savedn"></span>)</label></div>
    <div class="tablewrap" id="tw"></div></section>`;
  $("#more").onclick = () => { S.step = "read"; render(); };
  let h; $("#q").oninput = (e) => { clearTimeout(h); h = setTimeout(() => { S.q = e.target.value; drawTable(); }, 150); };
  $("#saved").onchange = (e) => { S.savedOnly = e.target.checked; drawTable(); };
  updateBar(); drawTable(); savedCount();
}
function updateBar() {
  const el = $("#bar"); if (!el) return; const j = S.job;
  el.innerHTML = j && j.state === "running" ? `<div class="running"><div class="row"><span class="grow">${j.paused ? "Paused · " : "Reading menus: "}${progressLine(j)}</span>${controls(j)}</div>${progressBar(j)}</div>` : "";
  bindControls();
}
/* Progress for a run: usable menus out of the number asked for (restaurants with no menu don't count), plus how many
   restaurants were tried and what's been spent. Pause lets the restaurants in progress finish, then waits. */
const progressLine = (j) => `${num(j.done)} of ${num(j.total)} menus read · ${num(j.tried || 0)} restaurants tried · $${(j.spent || 0).toFixed(2)} spent`;
const progressBar = (j) => `<div class="progress ${j.paused ? "paused" : ""}"><div style="width:${j.total ? (100 * j.done) / j.total : 0}%"></div></div>`;
const controls = (j) => `<button class="btn" id="pause">${j.paused ? "Resume" : "Pause"}</button><button class="btn ghost" id="stop">Stop</button>`;
function bindControls() {
  const j = S.job; if (!j) return;
  if ($("#pause")) $("#pause").onclick = async () => {
    await api(`/api/jobs/${j.id}/${j.paused ? "resume" : "pause"}`, {}); j.paused = !j.paused;
    S.step === "read" ? render() : updateBar();
  };
  if ($("#stop")) $("#stop").onclick = () => api(`/api/jobs/${j.id}/stop`, {}).then(() => toast("Stopping after the restaurants already being read…"));
}
function drawTable() {
  const tw = $("#tw"); if (!tw) return;
  let rows = S.rows.filter((r) => r.status === "done" && (!S.savedOnly || r.starred));
  if (S.q) { const ws = S.q.toLowerCase().split(/\s+/); rows = rows.filter((r) => { const hay = [r.name, r.cuisine, r.category].join(" ").toLowerCase(); return ws.every((w) => hay.includes(w)); }); }
  const [k, dir] = S.sort, get = COLS.find((c) => c[0] === k)[2];
  rows.sort((a, b) => { const x = get(a), y = get(b); return (x > y ? 1 : x < y ? -1 : 0) * dir || a.name.localeCompare(b.name); });
  if (!rows.length) { tw.innerHTML = `<div class="empty">${S.q ? "Nothing matches that search." : S.savedOnly ? "Nothing saved yet. Click ☆ next to a restaurant to save it." : "No menus read yet."}</div>`; return; }
  const dash = `<span class="muted">–</span>`;
  const cell = (r, c) => {
    if (c === "sv") return `<td class="c">${starBtn(r)}</td>`;
    if (c === "name") return `<td class="nm"><b>${esc(r.name)}</b><span>${esc(r.cuisine || r.category)}</span></td>`;
    if (c === "own") return `<td>${r.ownership && r.ownership !== "unknown" ? esc(cap(r.ownership)) : dash}</td>`;
    if (c === "scr") return `<td>${r.scratch && r.scratch !== "unknown" ? esc(cap(r.scratch)) : dash}</td>`;
    if (c === "em") { const w = contactWays(r); return `<td class="ct">${w.length ? esc(w.join(", ")) : dash}</td>`; }
    if (c === "vp") return `<td class="n tnum">${Math.round(100 * (r.vegan_share || 0))}%</td>`;
    if (c === "egg") return `<td class="n tnum">${r.n_egg_dishes || 0}${r.egg_welfare ? `<div class="ev">says free-range etc.</div>` : ""}</td>`;
    const x = COLS.find((cc) => cc[0] === c)[2](r);
    return `<td class="n tnum ${["vs", "vm", "vd"].includes(c) ? (x > 0 ? "pos" : "zero") : ""}">${x}</td>`;
  };
  tw.innerHTML = `<table><thead><tr>${COLS.map(([c, l]) => `<th data-k="${c}" class="${["name", "own", "scr", "em"].includes(c) ? "" : c === "sv" ? "c" : "n"}">${l}${S.sort[0] === c ? (S.sort[1] > 0 ? " ↑" : " ↓") : ""}</th>`).join("")}</tr></thead>
    <tbody>${rows.slice(0, 2000).map((r) => `<tr data-id="${r.id}">${COLS.map(([c]) => cell(r, c)).join("")}</tr>`).join("")}</tbody></table>`;
  $$("th", tw).forEach((th) => (th.onclick = () => { const c = th.dataset.k; S.sort = S.sort[0] === c ? [c, -S.sort[1]] : [c, c === "name" ? 1 : -1]; drawTable(); }));
  $$("tbody tr", tw).forEach((tr) => (tr.onclick = (e) => { const b = e.target.closest("[data-save]"); b ? toggleSave(b.dataset.save) : openDetail(tr.dataset.id); }));
}

/* ---------------- one restaurant ---------------- */
async function openDetail(id) {
  const dr = $("#drawer"); dr.classList.add("open"); $("#scrim").hidden = false;
  dr.innerHTML = `<div class="dhead muted">Loading…</div>`;
  const d = await api(`/api/areas/${S.areaId}/restaurants/${id}`);
  const p = d.profile, r = p?.restaurant || {}, con = d.contacts || {};
  const links = [d.website && `<a href="${esc(d.website)}" target="_blank" rel="noopener">Website ↗</a>`,
    ...(d.menu_urls || []).slice(0, 2).map((u, i) => `<a href="${esc(u)}" target="_blank" rel="noopener">Menu${d.menu_urls.length > 1 ? " " + (i + 1) : ""} ↗</a>`)].filter(Boolean).join("");
  let body = "";
  if (p) {
    const courses = ["starter", "main", "dessert", "sharing", "breakfast", "side"].filter((c) => p.counts[c]?.total);
    const row = (k, val, ev) => val ? `<tr><th>${k}</th><td>${val}${ev ? `<div class="ev">${esc(ev)}</div>` : ""}</td></tr>` : "";
    const emails = con.emails || [], socials = Object.entries(con.socials || {}), phone = (con.phones || [])[0] || d.phone, people = r.people || [];
    body = `<section id="mail"><button class="btn" id="mailopen">✉ Write an email</button></section>
      <section><h4>Dishes</h4>
        <table class="mini"><thead><tr><th></th><th class="n">Vegan</th><th class="n">Vegetarian</th><th class="n">All</th></tr></thead>
        <tbody>${courses.map((c) => `<tr><th>${cap(c)}s</th><td class="n tnum">${p.counts[c].vegan}</td><td class="n tnum">${p.counts[c].vegetarian}</td><td class="n tnum">${p.counts[c].total}</td></tr>`).join("")}</tbody></table></section>
      <section><h4>Eggs</h4>${(() => { const ed = p.dishes.filter((x) => (x.animal || []).includes("egg")), wf = p.egg_welfare || [];
        return `<p class="small">${ed.length ? `${ed.length} dish${ed.length > 1 ? "es have" : " has"} egg in it, listed or likely (omelettes, mayo, custard, and often batter, breading, fresh pasta or cakes).` : "No dish looks like it has egg in it."}
          ${wf.length ? "The menu says how its eggs are raised:" : "Nothing on the menu says how the eggs are raised (free-range, cage-free, pasture-raised…)."}</p>
          ${wf.length ? `<ul class="egg">${wf.map((l) => `<li><b>${esc(l)}</b></li>`).join("")}</ul>` : ""}
          ${ed.length ? `<ul class="egg">${ed.map((x) => `<li>${esc(title(x.name))}</li>`).join("")}</ul>` : ""}`; })()}</section>
      <section><h4>About</h4><table class="facts">
        ${row("Ownership", esc(cap(r.ownership)), r.ownership_evidence)}${row("Scratch kitchen", esc(cap(r.scratch_kitchen)), r.scratch_evidence)}
        ${row("Menu changes often?", (r.menu_changes || []).length ? "Yes: " + esc((r.menu_changes || []).map((m) => ({ seasonal: "seasonal menu", daily_specials: "daily specials", dated_menu: "dated menu", rotating: "rotating menu", chef_tasting: "chef's tasting menu" }[m] || nice(m))).join(", ")) : "Unknown", "Only counted when the menu says so (seasonal dishes, specials, a date, a rotating menu).")}${row("Typical main", p.main_price_median ? "$" + p.main_price_median : "")}
        ${row("Email", emails.slice(0, 3).map((e) => `<a href="mailto:${esc(e)}">${esc(e)}</a>`).join("<br>"))}${row("Phone", esc(phone || ""))}
        ${row("Contact form", con.form ? `<a href="${esc(con.form)}" target="_blank" rel="noopener">Open ↗</a>` : "")}
        ${row("Social", socials.map(([k, u]) => `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(k)} ↗</a>`).join(" · "))}
        ${row("People named", people.map((x) => `${esc(x.name)} (${esc(x.role)})`).join(", "))}</table></section>
      <section><h4>Full menu (${p.n_dishes} dishes)</h4>
        <table class="dishes">${p.dishes.map((x) => `<tr><td>${esc(title(x.name))}</td><td class="muted small">${esc(x.course)}</td><td><span class="diet ${esc(x.diet)}">${esc(x.diet === "neither" ? "meat / fish" : x.diet)}</span></td></tr>`).join("")}</table>
        <p class="small muted">Menus may occasionally be incomplete. Diets the menu doesn't label are read from the ingredients and can be wrong. Check the menu before relying on one.</p></section>`;
  } else {
    body = `<section><p>${esc({ not_scanned: "This menu hasn't been read yet.", no_website: "No website is listed for this place.", no_menu: "No readable menu was found on its website.", failed: "Reading failed: " + (d.error || "") }[d.status] || d.status)}</p></section>`;
  }
  dr.innerHTML = `<div class="dhead"><div class="row"><div class="grow"><h2>${esc(d.name)}</h2><div class="muted">${esc(r.cuisine || d.category)}${d.address ? " · " + esc(d.address) : ""}</div></div>${S.rows.find((x) => String(x.id) === String(id)) ? starBtn(S.rows.find((x) => String(x.id) === String(id)), true) : ""}<button class="btn ghost" id="dclose" aria-label="Close">✕</button></div>
    <div class="links">${links}</div></div><div class="dbody">${body}</div>`;
  $("#dclose").onclick = closeDetail; bindDrawerSave();
  if ($("#mailopen")) $("#mailopen").onclick = () => mailBox(id, (con.emails || [])[0]);
}

/* Write an email (Dec 9, owner): the user's instructions (saved; default a plant-based ask) + what was read from the
   restaurant's site go to the model. The draft is shown to edit and copy, or to open in the user's own mail app.
   Menu Scout never sends anything. */
function mailBox(id, to) {
  const box = $("#mail");
  box.innerHTML = `<h4>Write an email</h4>
    <label class="small muted" for="mprompt">Instructions for the AI. It's also given this restaurant's menu and details. Your changes are kept for next time.</label>
    <textarea id="mprompt" class="input area" rows="9">${esc(S.st.email_prompt)}</textarea>
    <div class="row" style="margin-top:8px"><button class="btn primary" id="mgo">Write email</button>
      <button class="link small" id="mreset">Reset to the default</button><span class="grow"></span><span class="small muted">A cent or two each</span></div>
    <div id="mout"></div>`;
  $("#mreset").onclick = () => { $("#mprompt").value = S.st.email_prompt_default; };
  $("#mgo").onclick = async () => {
    const b = $("#mgo"), out = $("#mout"), prompt = $("#mprompt").value;
    b.disabled = true; b.textContent = "Writing…";
    try {
      const m = await api(`/api/areas/${S.areaId}/restaurants/${id}/email`, { prompt });
      S.st.email_prompt = prompt.trim() || S.st.email_prompt_default;
      const a = area(); if (a) a.spent = (a.spent || 0) + (m.cost || 0);
      out.innerHTML = `<label class="field" for="msub">Subject</label><input id="msub" class="input" value="${esc(m.subject)}">
        <label class="field" for="mbody">Email</label><textarea id="mbody" class="input area" rows="12">${esc(m.body)}</textarea>
        <div class="row" style="margin-top:8px"><button class="btn" id="mcopy">Copy</button>
          ${to ? `<button class="btn" id="mmail">Open in my email app</button><span class="small muted">to ${esc(to)}</span>` : `<span class="small muted">No email address was found for this restaurant. Use its contact form or social links (below).</span>`}</div>
        <p class="small muted">Read it before sending: the AI can get details wrong. Menu Scout never sends anything itself.</p>`;
      $("#mcopy").onclick = () => navigator.clipboard.writeText(`Subject: ${$("#msub").value}\n\n${$("#mbody").value}`).then(() => toast("Copied"));
      if ($("#mmail")) $("#mmail").onclick = () => { location.href = `mailto:${encodeURIComponent(to)}?subject=${encodeURIComponent($("#msub").value)}&body=${encodeURIComponent($("#mbody").value)}`; };
    } catch (e) { out.innerHTML = `<p class="note warn">${esc(e.message)}</p>`; }
    b.disabled = false; b.textContent = "Write again";
  };
}
function closeDetail() { $("#drawer").classList.remove("open"); $("#scrim").hidden = true; }
document.addEventListener("keydown", (e) => e.key === "Escape" && closeDetail());

load().catch((e) => { $("#app").innerHTML = `<section class="panel"><h1>Something went wrong</h1><p>${esc(e.message)}</p></section>`; });
