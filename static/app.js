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
  if (!step && S.step === "data" && area()?.example && !store.get("toured", false)) startTour();
}
async function loadRows() { S.rows = await api(`/api/areas/${S.areaId}/restaurants`); }

function render() {
  const a = area(), ready = a && a.places_status === "ready", read = a?.n_menus || 0;
  const steps = [["area", "Area", a ? a.name : ""], ["read", "Read menus", ready && read ? `${num(read)} read` : ""], ["data", "Data", ""]];
  const can = { area: true, read: ready, data: ready && read > 0 };
  $("#app").innerHTML = `<header class="top"><div class="brand">Menu Scout</div>
      <nav class="steps">${steps.map(([k, l, sub], i) => `<button class="step ${S.step === k ? "on" : ""}" data-s="${k}" ${can[k] ? "" : "disabled"}>
        <span class="n">${i + 1}</span><span class="t">${l}${sub ? `<small>${esc(sub)}</small>` : ""}</span></button>`).join(`<span class="sep"></span>`)}</nav><div class="topr small"><a href="https://www.youtube.com/watch?v=V0nCb2kwiwQ" target="_blank" rel="noopener">Demo video ↗</a><button class="link small" id="tourbtn">Tour</button></div></header>
    <main id="page"></main>`;
  $$(".step").forEach((b) => (b.onclick = () => { S.step = b.dataset.s; render(); }));
  $("#tourbtn").onclick = () => startTour();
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
    <p class="small muted">Note: We may miss some restaurants, the map data has gaps.</p>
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
  } else if (a.example) {
    body = `<h1>Pick an area first</h1><p class="lead">Choose where to read menus. These 10 came preloaded.</p><button class="btn primary" id="newarea">Pick an area</button>`;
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
async function toggleSave(id) {
  const r = S.rows.find((x) => String(x.id) === String(id)); if (!r) return;
  r.starred = !r.starred;
  try { await api(`/api/areas/${S.areaId}/notes/${id}`, { starred: r.starred }); }
  catch (e) { r.starred = !r.starred; toast("Couldn't save: " + e.message); }
  drawTable(); savedCount();
  drawerMeta();
}
/* Delete (Dec 11, owner): hides a restaurant from the table, counts and CSV. Its menu read is kept, so later runs don't
   pay to read it again and Undo can bring it back. */
async function removeRow(id, removed = true) {
  const aid = S.areaId, r = S.rows.find((x) => String(x.id) === String(id));
  try { await api(`/api/areas/${aid}/notes/${id}`, { removed }); S.st = await api("/api/state"); await loadRows(); }
  catch (e) { return toast("Couldn't " + (removed ? "delete" : "undo") + ": " + e.message); }
  const y = scrollY; closeDetail(); render(); scrollTo(0, y);
  if (!removed) return toast("Restored");
  toast(`Deleted ${r?.name || "restaurant"}`);
  const t = $("#toast"), u = document.createElement("button"); u.className = "undo"; u.textContent = "Undo";
  u.onclick = () => { t.hidden = true; if (S.areaId === aid) removeRow(id, false); else api(`/api/areas/${aid}/notes/${id}`, { removed: false }).then(() => toast("Restored"), (e) => toast(e.message)); };
  t.append(u); clearTimeout(t._h); t._h = setTimeout(() => (t.hidden = true), 8000);
}
/* Contacted (Dec 11, owner): marked by hand from the ⋯ menu, or by itself when an email is sent from the app. */
const shortDay = (t) => new Date(t).toLocaleDateString(undefined, { month: "short", day: "numeric" });
async function toggleContacted(id) {
  const r = S.rows.find((x) => String(x.id) === String(id)); if (!r) return;
  try { r.contacted_at = (await api(`/api/areas/${S.areaId}/notes/${id}`, { contacted: !r.contacted_at })).contacted_at; }
  catch (e) { return toast("Couldn't update: " + e.message); }
  drawTable(); drawerMeta(); toast(r.contacted_at ? "Marked as contacted" : "Marked as not contacted");
}
/* Saved / contacted, shown under the name in the open restaurant panel. */
function drawerMeta() {
  const el = $("#dmeta"); if (!el) return;
  const r = S.rows.find((x) => String(x.id) === el.dataset.id);
  el.innerHTML = [r?.starred && `<span class="sv">★ Saved</span>`, r?.contacted_at && `<span class="cont">✓ Contacted ${shortDay(r.contacted_at)}</span>`].filter(Boolean).join(" ");
}
/* The ⋯ menu on each row (Dec 11, owner: instead of a Saved column). */
function rowMenu(btn) {
  const id = btn.dataset.menu, r = S.rows.find((x) => String(x.id) === id), again = $("#rmenu")?.dataset.id === id;
  closeMenu(); if (again || !r) return;
  const m = document.createElement("div"); m.id = "rmenu"; m.className = "rmenu"; m.dataset.id = id; m.setAttribute("role", "menu");
  m.innerHTML = `<button role="menuitem">${r.starred ? "★ Unsave" : "☆ Save"}</button><button role="menuitem">${r.contacted_at ? "✓ Mark as not contacted" : "✓ Mark as contacted"}</button><button role="menuitem">✕ Delete</button>`;
  document.body.append(m);
  const b = btn.getBoundingClientRect();
  m.style.left = `${Math.max(8, b.right - m.offsetWidth)}px`;
  m.style.top = `${b.bottom + 4 + m.offsetHeight < innerHeight ? b.bottom + 4 : b.top - 4 - m.offsetHeight}px`;
  const [save, cont, del] = $$("button", m);
  save.onclick = () => { closeMenu(); toggleSave(id); }; del.onclick = () => { closeMenu(); removeRow(id); };
  cont.onclick = () => { closeMenu(); toggleContacted(id); };
  save.focus();
}
const closeMenu = () => $("#rmenu")?.remove();
document.addEventListener("click", (e) => { if (!e.target.closest("#rmenu, [data-menu]")) closeMenu(); }, true);
document.addEventListener("scroll", closeMenu, true);
document.addEventListener("keydown", (e) => e.key === "Escape" && closeMenu());
const savedCount = () => { const el = $("#savedn"); if (el) el.textContent = S.rows.filter((r) => r.status === "done" && r.starred).length; };
// Ways to reach a restaurant that its website gave (Dec 9, owner: "Contact" column instead of "Email").
const contactWays = (r) => [r.has_email && "Email", r.has_form && "Form", r.has_phone && "Phone", r.has_instagram && "Instagram"].filter(Boolean);
function stepData() {
  const a = area(), read = S.rows.filter((r) => r.status === "done").length;
  $("#page").innerHTML = `<section class="data">
    <div class="dtop"><div class="grow"><h1>${num(read)} menus read in ${esc(a.name)}</h1>
      <p class="small muted">$${(a.spent || 0).toFixed(2)} spent · Menus may occasionally be incomplete.</p></div>
      <div class="row"><button class="btn" id="gbtn">${S.st.gmail ? "✓ Gmail connected" : "Connect Gmail"}</button><button class="btn" id="more">Read more menus</button><a class="btn primary" href="/api/areas/${S.areaId}/export.csv" download="menu-scout-${esc(a.name)}.csv">Download CSV</a></div></div>
    <div id="bar"></div>
    <div class="row"><input id="q" class="input grow" placeholder="Search name, cuisine or dish" value="${esc(S.q)}">
      <label class="savedonly"><input type="checkbox" id="saved" ${S.savedOnly ? "checked" : ""}> Saved only (<span id="savedn"></span>)</label>
      <label class="savedonly"><input type="checkbox" id="hidec" ${S.hideContacted ? "checked" : ""}> Hide contacted</label></div>
    <div class="tablewrap" id="tw"></div></section>`;
  $("#gbtn").onclick = openGmail;
  $("#more").onclick = () => { S.step = area().example ? "area" : "read"; render(); };
  let h; $("#q").oninput = (e) => { clearTimeout(h); h = setTimeout(() => { S.q = e.target.value; drawTable(); }, 150); };
  $("#saved").onchange = (e) => { S.savedOnly = e.target.checked; drawTable(); };
  $("#hidec").onchange = (e) => { S.hideContacted = e.target.checked; drawTable(); };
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
  let rows = S.rows.filter((r) => r.status === "done" && (!S.savedOnly || r.starred) && (!S.hideContacted || !r.contacted_at));
  if (S.q) { const ws = S.q.toLowerCase().split(/\s+/); rows = rows.filter((r) => { const hay = [r.name, r.cuisine, r.category].join(" ").toLowerCase(); return ws.every((w) => hay.includes(w)); }); }
  const [k, dir] = S.sort, get = COLS.find((c) => c[0] === k)[2];
  rows.sort((a, b) => { const x = get(a), y = get(b); return (x > y ? 1 : x < y ? -1 : 0) * dir || a.name.localeCompare(b.name); });
  if (!rows.length) { tw.innerHTML = `<div class="empty">${S.q ? "Nothing matches that search." : S.savedOnly ? "Nothing saved yet. Click ⋯ next to a restaurant to save it." : S.hideContacted ? "You've contacted everyone here." : "No menus read yet."}</div>`; return; }
  const dash = `<span class="muted">–</span>`;
  const cell = (r, c) => {
    if (c === "name") return `<td class="nm"><b>${esc(r.name)}${r.starred ? ` <i class="sv" title="Saved">★</i>` : ""}</b><span>${esc(r.cuisine || r.category)}</span>${r.contacted_at ? `<span class="cont">✓ Contacted ${shortDay(r.contacted_at)}</span>` : ""}</td>`;
    if (c === "own") return `<td>${r.ownership && r.ownership !== "unknown" ? esc(cap(r.ownership)) : dash}</td>`;
    if (c === "scr") return `<td>${r.scratch && r.scratch !== "unknown" ? esc(cap(r.scratch)) : dash}</td>`;
    if (c === "em") { const w = contactWays(r); return `<td class="ct">${w.length ? esc(w.join(", ")) : dash}</td>`; }
    if (c === "vp") return `<td class="n tnum">${Math.round(100 * (r.vegan_share || 0))}%</td>`;
    if (c === "egg") return `<td class="n tnum">${r.n_egg_dishes || 0}${r.egg_welfare ? `<div class="ev">says free-range etc.</div>` : ""}</td>`;
    const x = COLS.find((cc) => cc[0] === c)[2](r);
    return `<td class="n tnum ${["vs", "vm", "vd"].includes(c) ? (x > 0 ? "pos" : "zero") : ""}">${x}</td>`;
  };
  tw.innerHTML = `<table><thead><tr>${COLS.map(([c, l]) => `<th data-k="${c}" class="${["name", "own", "scr", "em"].includes(c) ? "" : "n"}">${l}${S.sort[0] === c ? (S.sort[1] > 0 ? " ↑" : " ↓") : ""}</th>`).join("")}<th></th></tr></thead>
    <tbody>${rows.slice(0, 2000).map((r) => `<tr data-id="${r.id}">${COLS.map(([c]) => cell(r, c)).join("")}<td class="delc"><button class="dots" data-menu="${r.id}" aria-haspopup="menu" aria-label="Options for ${esc(r.name)}">⋯</button></td></tr>`).join("")}</tbody></table>`;
  $$("th[data-k]", tw).forEach((th) => (th.onclick = () => { const c = th.dataset.k; S.sort = S.sort[0] === c ? [c, -S.sort[1]] : [c, c === "name" ? 1 : -1]; drawTable(); }));
  $$("tbody tr", tw).forEach((tr) => (tr.onclick = (e) => { const b = e.target.closest("[data-menu]"); b ? rowMenu(b) : openDetail(tr.dataset.id); }));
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
      <section><h4>Eggs</h4>${(() => { const n = p.dishes.filter((x) => (x.animal || []).includes("egg")).length, wf = p.egg_welfare || [];
        return `<table class="facts"><tr><th>Egg dishes</th><td>${n}</td></tr>
          <tr><th>Says how eggs are raised?</th><td>${wf.length ? `Yes: “${esc(wf[0].slice(0, 120))}”` : "Not on the menu"}</td></tr></table>`; })()}</section>
      <section><h4>About</h4><table class="facts">
        ${row("Ownership", esc(cap(r.ownership)), r.ownership_evidence)}${row("Scratch kitchen", esc(cap(r.scratch_kitchen)), r.scratch_evidence)}
        ${row("Menu changes often?", (r.menu_changes || []).length ? "Yes: " + esc((r.menu_changes || []).map((m) => ({ seasonal: "seasonal menu", daily_specials: "daily specials", dated_menu: "dated menu", rotating: "rotating menu", chef_tasting: "chef's tasting menu" }[m] || nice(m))).join(", ")) : "Unknown", "Only counted when the menu says so (seasonal dishes, specials, a date, a rotating menu).")}${row("Typical main", p.main_price_median ? "$" + p.main_price_median : "")}
        ${row("Email", emails.slice(0, 3).map((e) => !e.includes("@") ? "Hidden" : `<a href="mailto:${esc(e)}">${esc(e)}</a>`).join("<br>"))}${row("Phone", esc(phone || ""))}
        ${row("Contact form", con.form ? `<a href="${esc(con.form)}" target="_blank" rel="noopener">Open ↗</a>` : "")}
        ${row("Social", socials.map(([k, u]) => `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(k)} ↗</a>`).join(" · "))}
        ${row("People named", people.map((x) => `${esc(x.name)} (${esc(x.role)})`).join(", "))}</table></section>
      <section><h4>Full menu (${p.n_dishes} dishes)</h4>
        <table class="dishes">${p.dishes.map((x) => `<tr><td>${esc(title(x.name))}</td><td class="muted small">${esc(x.course)}</td><td><span class="diet ${esc(x.diet)}">${esc(x.diet === "neither" ? "meat / fish" : x.diet)}</span></td></tr>`).join("")}</table>
        <p class="small muted">Menus may occasionally be incomplete. Diets the menu doesn't label are read from the ingredients and can be wrong. Check the menu before relying on one.</p></section>`;
  } else {
    body = `<section><p>${esc({ not_scanned: "This menu hasn't been read yet.", no_website: "No website is listed for this place.", no_menu: "No readable menu was found on its website.", failed: "Reading failed: " + (d.error || "") }[d.status] || d.status)}</p></section>`;
  }
  dr.innerHTML = `<div class="dhead"><div class="row"><div class="grow"><h2>${esc(d.name)}</h2><div class="muted">${esc(r.cuisine || d.category)}${d.address ? " · " + esc(d.address) : ""}</div></div><button class="dots" data-menu="${esc(id)}" aria-haspopup="menu" aria-label="Options">⋯</button><button class="btn ghost" id="dclose" aria-label="Close">✕</button></div>
    <div class="links">${links}</div><div id="dmeta" data-id="${esc(id)}"></div></div><div class="dbody">${body}</div>`;
  $("#dclose").onclick = closeDetail; $("#drawer [data-menu]").onclick = (e) => rowMenu(e.currentTarget); drawerMeta();
  if ($("#mailopen")) $("#mailopen").onclick = () => mailBox(id, area()?.example ? null : (con.emails || [])[0]);
}

/* Write an email (Dec 9, owner): the user's instructions (saved; default a plant-based ask) + what was read from the
   restaurant's site go to the model. The draft is shown to edit and copy, or to open in the user's own mail app.
   Sending is optional (sendRow): nothing goes out unless the user connects their Gmail and presses Send. */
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
        <div id="msend"></div>
        <p class="small muted">Read it before sending: the AI can get details wrong.</p>`;
      sendRow(id, to);
    } catch (e) { out.innerHTML = `<p class="note warn">${esc(e.message)}</p>`; }
    b.disabled = false; b.textContent = "Write again";
  };
}
/* Under a draft (Dec 11, owner): Open in Gmail always; a Send button only if the user has chosen to connect their Gmail. */
const day = (t) => new Date(t).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
function sendRow(id, to) {
  const el = $("#msend"); if (!el) return;
  const g = S.st.gmail, sub = () => $("#msub").value, text = () => $("#mbody").value, q = encodeURIComponent;
  const r = S.rows.find((x) => String(x.id) === String(id));
  el.innerHTML = !to ? `<div class="row mrow"><button class="btn" id="mcopy">Copy</button><span class="small muted">${area()?.example ? "This restaurant came preloaded, so it can't be emailed from here. Pick an area of your own first." : "No email address was found for this restaurant. Use its contact form or social links (below)."}</span></div>`
    : `<p class="small muted mto">To ${esc(to)}${g ? ` · from ${esc(g.email)}` : ""}${r?.emailed_at ? ` · <b>already emailed ${day(r.emailed_at)}</b>` : ""}</p>
      <div class="row mrow">${g ? `<button class="btn primary" id="msendgo">Send</button>` : ""}<button class="btn ${g ? "" : "primary"}" id="mgmail">Open in Gmail</button>
        <button class="link small" id="mcopy">Copy</button><button class="link small" id="mmail">Other email app</button></div>
      <p class="small">${g ? `<button class="link small" id="goff">Disconnect Gmail</button>` : `<button class="link small" id="gon">Connect Gmail to send from here (optional)</button>`}</p>
      <div id="gform"></div>`;
  $("#mcopy").onclick = () => navigator.clipboard.writeText(`Subject: ${sub()}\n\n${text()}`).then(() => toast("Copied"));
  if (!to) return;
  $("#mgmail").onclick = () => window.open(`https://mail.google.com/mail/?view=cm&fs=1&to=${q(to)}&su=${q(sub())}&body=${q(text())}`, "_blank", "noopener");
  $("#mmail").onclick = () => { location.href = `mailto:${q(to)}?subject=${q(sub())}&body=${q(text())}`; };
  if ($("#gon")) $("#gon").onclick = () => connectForm($("#gform"), () => sendRow(id, to), () => { $("#gform").innerHTML = ""; });
  if ($("#goff")) $("#goff").onclick = async () => {
    try { S.st.gmail = (await api("/api/gmail/disconnect", {})).gmail; toast("Gmail disconnected"); gmailBtn(); sendRow(id, to); } catch (e) { toast(e.message); }
  };
  if ($("#msendgo")) $("#msendgo").onclick = async () => {
    const b = $("#msendgo"), aid = S.areaId, mail = { to, subject: sub(), body: text() };
    b.disabled = true; b.textContent = "Sending…"; $("#gform").innerHTML = "";
    try {
      let m = await api(`/api/areas/${aid}/restaurants/${id}/send`, mail);
      if (m.already) {
        if (!confirm(`You already emailed this restaurant or address on ${day(m.already)}. Send another?`)) { b.disabled = false; b.textContent = "Send"; return; }
        m = await api(`/api/areas/${aid}/restaurants/${id}/send`, { ...mail, again: true });
      }
      const row = S.areaId === aid && S.rows.find((x) => String(x.id) === String(id)); if (row) row.emailed_at = row.contacted_at = m.sent_at;
      drawTable(); drawerMeta(); toast("Sent");
      if (el.isConnected) el.innerHTML = `<p class="note">Sent to ${esc(to)}. It's in your Gmail Sent folder, and replies go to your inbox.</p>`;
    } catch (e) { if (b.isConnected) { $("#gform").innerHTML = `<p class="note warn">${esc(e.message)}</p>`; b.disabled = false; b.textContent = "Send"; } else toast(e.message); }
  };
}
/* Gmail panel, from the Data page's Connect Gmail button (Dec 11, owner: more prominent). Still optional. */
const gmailBtn = () => { const b = $("#gbtn"); if (b) b.textContent = S.st.gmail ? "✓ Gmail connected" : "Connect Gmail"; };
function openGmail() {
  const g = S.st.gmail;
  $("#drawer").classList.add("open"); $("#scrim").hidden = false;
  $("#drawer").innerHTML = `<div class="dhead"><div class="row"><h2 class="grow">${g ? "Gmail connected" : "Connect Gmail"}</h2><button class="btn ghost" id="dclose" aria-label="Close">✕</button></div></div>
    <div class="dbody"><section id="gpanel">${g ? `<p>Emails you send from here come from <b>${esc(g.email)}</b>.</p><p class="muted">To send one, click a restaurant, then “Write an email”.</p><button class="btn" id="goff2">Disconnect</button>` : `<p>Optional. Lets you send the emails you write here, straight from your own Gmail.</p><div id="gbox"></div>`}</section></div>`;
  $("#dclose").onclick = closeDetail;
  if (!g) return connectForm($("#gbox"), openGmail, closeDetail);
  $("#goff2").onclick = async () => { try { S.st.gmail = (await api("/api/gmail/disconnect", {})).gmail; toast("Gmail disconnected"); gmailBtn(); closeDetail(); } catch (e) { toast(e.message); } };
}
function connectForm(box, done, cancel) {
  box.innerHTML = `<form id="gf" autocomplete="off">
    <b>Get a Google app password</b>
    <ol class="how"><li>Turn on <a href="https://myaccount.google.com/signinoptions/twosv" target="_blank" rel="noopener">2-Step Verification ↗</a>, if it's off.</li>
      <li>Open <a href="https://myaccount.google.com/apppasswords" target="_blank" rel="noopener">App passwords ↗</a>.</li>
      <li>Type “Menu Scout” as the name and click Create.</li>
      <li>Copy the 16 letters Google shows you and paste them below.</li></ol>
    <p class="small muted">It's saved in your computer's password store, not in a file.</p>
    <label class="field" for="gname">Your name</label><input id="gname" class="input" placeholder="e.g. Jane Smith">
    <label class="field" for="gmail">Gmail address</label><input id="gmail" class="input" type="email" placeholder="e.g. jane.smith@gmail.com">
    <label class="field" for="gpw">App password</label><input id="gpw" class="input" type="password" autocomplete="off" placeholder="e.g. abcd efgh ijkl mnop">
    <div class="row mrow"><button class="btn primary" id="gsave">Connect</button><button type="button" class="link small" id="gcancel">Cancel</button></div><div id="gerr"></div></form>`;
  $("#gcancel").onclick = cancel;
  $("#gf").onsubmit = async (ev) => {
    ev.preventDefault(); const b = $("#gsave"); b.disabled = true; b.textContent = "Checking…";
    try {
      S.st.gmail = (await api("/api/gmail/connect", { name: $("#gname").value, email: $("#gmail").value, password: $("#gpw").value })).gmail;
      if ($("#mbody")) $("#mbody").value = $("#mbody").value.replace(/\[your name\]/gi, () => S.st.gmail.name);
      toast("Gmail connected"); gmailBtn(); if (box.isConnected) done();
    } catch (e) { $("#gerr").innerHTML = `<p class="note warn">${esc(e.message)}</p>`; b.disabled = false; b.textContent = "Connect"; }
  };
}
function closeDetail() { $("#drawer").classList.remove("open"); $("#scrim").hidden = true; }
document.addEventListener("keydown", (e) => e.key === "Escape" && closeDetail());

/* ---------------- tour ---------------- */
/* A short walk through the app (Dec 11, owner): starts by itself on a first visit, and from "Tour" in the header. */
const TOUR = [
  { at: ".steps", h: "Three steps", p: "Pick an area, read its menus, then look at the data. We've loaded 10 Brooklyn restaurants so you can look around." },
  { at: ".tablewrap thead", h: "Compare restaurants", p: "Each row is one restaurant, counted from its menu. Click a column heading to sort." },
  { at: ".tablewrap tbody tr", h: "Look closer", p: "Click a restaurant for its full menu and contact details, or ⋯ to save or delete it." },
  { at: "#mailopen", h: "Write an email", p: "The AI drafts one from what's on this menu. You edit it before it goes anywhere.", drawer: true },
  { at: "#gbtn", h: "Connect Gmail", p: "Optional. Lets you send those emails from here, one at a time." },
  { at: ".step[data-s=area]", h: "Your turn", p: "Pick your own area. Reading menus needs an Anthropic API key and costs about 1–2¢ a menu.", next: "Pick an area" },
];
let tour = null;
async function startTour() {
  if (tour) return;
  if (!area()?.n_menus) { const ex = S.st.areas.find((a) => a.example) || S.st.areas.find((a) => a.n_menus); if (!ex) return; S.areaId = ex.id; await loadRows(); }
  closeDetail(); S.q = ""; S.savedOnly = S.hideContacted = false; S.step = "data"; render();
  const el = document.createElement("div"); el.className = "tour";
  el.innerHTML = `<div class="tspot"></div><div class="tcard" role="dialog" aria-label="Tour"></div>`;
  document.body.append(el);
  tour = { el, i: 0, t: setInterval(placeTour, 250) }; // keeps up with scrolling, resizing and the page redrawing
  showTour(0);
}
function endTour() {
  if (!tour) return;
  clearInterval(tour.t); tour.el.remove(); tour = null; store.set("toured", true); closeDetail();
}
async function showTour(i) {
  const me = tour, st = TOUR[i]; me.i = i;
  if (st.drawer) { try { await openDetail($(".tablewrap tbody tr").dataset.id); } catch { return endTour(); } } else closeDetail();
  if (tour !== me || me.i !== i) return;
  $(".tcard", me.el).innerHTML = `<b>${st.h}</b><p>${st.p}</p><div class="row"><span class="small muted tnum">${i + 1} of ${TOUR.length}</span><span class="grow"></span>
    ${i ? `<button class="link small" id="tback">Back</button>` : `<button class="link small" id="tskip">Skip</button>`}<button class="btn primary" id="tnext">${st.next || "Next"}</button></div>${i ? `<button class="tx" id="tskip" aria-label="Close tour">✕</button>` : ""}`;
  $("#tskip").onclick = endTour;
  if ($("#tback")) $("#tback").onclick = () => showTour(i - 1);
  $("#tnext").onclick = () => { if (i < TOUR.length - 1) return showTour(i + 1); endTour(); S.step = "area"; render(); };
  $(st.at)?.scrollIntoView({ block: "nearest" });
  placeTour(); $("#tnext").focus();
}
function placeTour() {
  if (!tour) return;
  const t = $(TOUR[tour.i].at), spot = $(".tspot", tour.el), card = $(".tcard", tour.el), W = innerWidth, H = innerHeight;
  const r = t?.getBoundingClientRect(), cw = card.offsetWidth, ch = card.offsetHeight;
  if (!r || !r.width) { spot.style.cssText = "left:50%;top:50%;width:0;height:0"; card.style.left = `${(W - cw) / 2}px`; card.style.top = `${(H - ch) / 2}px`; return; }
  const l = Math.max(6, r.left - 6), top = Math.max(6, r.top - 6), right = Math.min(W - 6, r.right + 6), bot = Math.min(H - 6, r.bottom + 6);
  spot.style.cssText = `left:${l}px;top:${top}px;width:${right - l}px;height:${bot - top}px`;
  card.style.left = `${Math.max(12, Math.min(W - cw - 12, (l + right - cw) / 2))}px`;
  card.style.top = `${bot + 12 + ch < H ? bot + 12 : Math.max(12, top - ch - 12)}px`;
}
addEventListener("resize", placeTour);
document.addEventListener("keydown", (e) => { if (!tour) return; if (e.key === "Escape") endTour(); else if (e.key === "ArrowRight") $("#tnext").click(); else if (e.key === "ArrowLeft") $("#tback")?.click(); });

load().catch((e) => { $("#app").innerHTML = `<section class="panel"><h1>Something went wrong</h1><p>${esc(e.message)}</p></section>`; });
