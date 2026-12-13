"use strict";
/* New tab page: modules (links, clock, weather, tasks, supervision, connection, photo) anchored in
   9 zones without overlapping (placement engine), background photo, settings panel (gear wheel) and
   moving of the modules (lock). The settings are saved by the service (/api/tab/settings). */

// --- Outils -----------------------------------------------------------------------------------

const $ = s => document.querySelector(s);
const escape = t => String(t ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
// Feather icons (MIT), shipped with the page (web/vendor/feather.min.js).
const icon = name => (feather.icons[name] || feather.icons.link).toSvg({ class: "icon", "aria-hidden": "true" });
const NAMES_ICONS = Object.keys(feather.icons);

// Page shown in the frame of the firefox/extension extension (new tab with an empty address bar):
// the links open in the whole tab, not in the frame.
if (window.top !== window) document.head.append(Object.assign(document.createElement("base"), { target: "_top" }));

async function post(path, body) {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" },
                                  body: body === undefined ? "{}" : JSON.stringify(body) });
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || r.statusText);
  return d;
}

let R = null;  // settings: { modules: [...], background: {...}, css }

// Module types: those of the core below, the others declared by the page.js of their module.
// Tab.module({ type, name, sizes: [min, max], fallback: { size, settings }, render(el, settings, module),
//   settings(module): HTML of the panel, input(target, module), actions: { name: (button, module) => … },
//   load(): before the first display, ready(): after,
//   resize: ".selector" (optional): width and maximum height set with the handles (lock open), like the
//   supervision; the element of that selector, rendered by the module, scrolls beyond the height. })
// A missing type keeps its settings and is simply not shown.
const TYPES_MODULES = {};
const Tab = { module(d) { TYPES_MODULES[d.type] = d; } };
const nameType = type => TYPES_MODULES[type]?.name || `${type} (module absent)`;
const sizesType = type => TYPES_MODULES[type]?.sizes || [9, 40];
const MODULES_FIXED = ["photo-details", "photo-commands"];  // neither added nor deleted, only hidden

function displayErrorModule(el, text) {
  const z = el.querySelector(".error-ai");
  z.hidden = !text;
  z.textContent = text || "";
}

// --- Display of the modules ----------------------------------------------------------------------

const RENDERED = {
  supervision(el) {
    // A click on a check row opens its detail bubble (for example which git repositories); elsewhere in the
    // zone, the dashboard (not while editing, nor on the ⟳ button or the handles).
    el.addEventListener("click", ev => {
      if (document.body.classList.contains("editing") || ev.target.closest("button, .handle-sup")) return;
      const row = ev.target.closest(".check[data-key]");
      if (row) {
        ev.stopPropagation();
        if (bubbleSup?.key === row.dataset.key) { closeBubbleSup(); return; }
        const c = checkOf(row.dataset.key);
        if (c) openBubbleSup(el, row, c);
        return;
      }
      window.open("/", "_top");
    });
    updateSupervision(el);
  },
  // The elements exist once and for all (events wired at startup): the module hosts them.
  "photo-details"(el) { el.append($("#toggle"), $("#credit"), $("#gestures")); },
  "photo-commands"(el) { el.append($("#photos")); },
};
Tab.module({ type: "supervision", name: "Supervision", sizes: [10, 28], render: RENDERED.supervision,
                fallback: { size: 14, settings: { level: "groups", hidden: [], discret: false } } });
Tab.module({ type: "photo-details", name: "Photo : informations", sizes: [10, 20], render: RENDERED["photo-details"], fallback: { size: 12, settings: {} } });
Tab.module({ type: "photo-commands", name: "Photo : commandes", sizes: [10, 24], render: RENDERED["photo-commands"], fallback: { size: 14, settings: {} } });

// Semi-transparent black background behind the module (0: none); the supervision has one by default.
const backgroundModule = m => m.background ?? (m.type === "supervision" ? 0.5 : 0);

// Settings from before the placement engine: alignment = zone; photo modules added at the top of the list
// (stacked against the edge, under the supervision).
function completeSettings() {
  for (const m of R.modules) m.alignment ??= m.position;
  const missing = [["photo-details", "bottom-left", 12], ["photo-commands", "bottom-center", 14]]
    .filter(([type]) => !R.modules.some(m => m.type === type));
  R.modules.unshift(...missing.map(([type, position, size]) =>
    ({ id: type, type, active: true, position, alignment: position, size, settings: {} })));
}

function styleModule(el, m) {
  el.style.fontSize = `${m.size}px`;
  const background = backgroundModule(m);
  el.classList.toggle("with-background", background > 0);
  if (background > 0) el.style.setProperty("--background", background); else el.style.removeProperty("--background");
  el.classList.toggle("no-blur", m.background_blur === false);
}

function createModule(m) {
  const el = document.createElement("div");
  el.className = `module mod-${m.type}`;
  el.dataset.id = m.id;
  styleModule(el, m);
  return el;
}

const elementModule = m => document.querySelector(`#scene .module[data-id="${CSS.escape(m.id)}"]`);

// Setting of a single module: only it is redrawn, the others do not move.
function redrawModule(m) {
  const old = elementModule(m), type = TYPES_MODULES[m.type];
  if (!old || !type) return;
  const el = createModule(m);
  el.draggable = old.draggable;
  old.replaceWith(el);
  type.render(el, m.settings || {}, m);
  sizeModule(el, m);
  observer.observe(el);
  placeSoon();
}

// reuse: the modules already shown keep their element and their content, they are only placed again.
function displayModules(reuse = false) {
  completeSettings();
  const previous = new Map(reuse ? [...document.querySelectorAll("#scene .module")].map(e => [e.dataset.id, e]) : []);
  $("#reserved").append($("#toggle"), $("#credit"), $("#gestures"), $("#photos"));
  const scene = $("#scene");
  scene.replaceChildren();
  for (const m of R.modules) {
    const type = TYPES_MODULES[m.type];
    if (!m.active || !type) continue;
    const resumed = previous.get(m.id), el = resumed || createModule(m);
    if (resumed) styleModule(el, m);
    const key = `${m.position}|${m.alignment}`;
    let anchor = [...scene.children].find(a => a.dataset.key === key);
    if (!anchor) {
      anchor = document.createElement("div");
      anchor.className = "anchor";
      Object.assign(anchor.dataset, { key, position: m.position, alignment: m.alignment, rank: R.modules.indexOf(m) });
      scene.append(anchor);
    }
    anchor.append(el);
    // The photo modules host elements put back in reserve above: they take them back, without reloading anything.
    if (!resumed || MODULES_FIXED.includes(m.type)) { type.render(el, m.settings || {}, m); sizeModule(el, m); }
    observer.observe(el);
  }
  placeSoon();
  $("#custom-css").textContent = R.css || "";
  document.documentElement.dataset.panel = R.theme_panel || "auto";
  applyBackgroundSettings();
  updateToggle();
  enableMove();
}

// --- Moteur de placement --------------------------------------------------------------------------
// Each group (.anchor: modules of the same zone and alignment) aims at its anchor point: corner,
// middle of an edge or center of its zone (a third of the window). Stacking: against the anchoring edge
// (top: downwards; bottom: upwards); in the middle, the first module is centered and the next ones
// below. The groups are placed one by one, by priority (rank in the list of modules; gear wheel
// and lock first): at their place when it is free, otherwise at the closest free place, edge to edge
// with those already placed and within the window. Without free place, the group shrinks in height (scrolling)
// down to HEIGHT_MIN; as a last resort it overlaps.

const MARGIN = 10, GAP = 8, HEIGHT_MIN = 90, STEP = 10;
const observer = new ResizeObserver(() => placeSoon());
let placementPlanned = false;

function placeSoon() {
  if (placementPlanned) return;
  placementPlanned = true;
  requestAnimationFrame(() => { placementPlanned = false; place(); });
}
addEventListener("resize", placeSoon);

function pointAnchor(position, alignment, W, H) {
  const [zv, zh] = position.split("-"), [av, ah] = alignment.split("-");
  const rank = { top: 0, middle: 1, bottom: 2, left: 0, center: 1, right: 2 };
  const zw = (W - 2 * MARGIN) / 3, zhgt = (H - 2 * MARGIN) / 3;
  return { x: MARGIN + zw * rank[zh] + zw * rank[ah] / 2, y: MARGIN + zhgt * rank[zv] + zhgt * rank[av] / 2, av, ah };
}

const overlap = (a, b) =>
  a.x < b.x + b.w + GAP && b.x < a.x + a.w + GAP && a.y < b.y + b.h + GAP && b.y < a.y + a.h + GAP;

// Closest free place to (x0, y0) for a w × h box: candidate positions edge to edge with
// the placed boxes (and the wanted position), within the window, without overlap.
function spotFree(x0, y0, w, h, placed, W, H) {
  const bound = (v, max) => Math.max(MARGIN, Math.min(v, max));
  const xs = [bound(x0, W - MARGIN - w)], ys = [bound(y0, H - MARGIN - h)];
  for (const p of placed) { xs.push(p.x + p.w + GAP, p.x - GAP - w); ys.push(p.y + p.h + GAP, p.y - GAP - h); }
  let best = null, distance = Infinity;
  for (const x of xs) {
    if (x < MARGIN - .5 || x + w > W - MARGIN + .5) continue;
    for (const y of ys) {
      if (y < MARGIN - .5 || y + h > H - MARGIN + .5) continue;
      const d = Math.hypot(x - x0, y - y0);
      if (d < distance && !placed.some(p => overlap(p, { x, y, w, h }))) { best = { x, y }; distance = d; }
    }
  }
  return best;
}

function place() {
  const W = innerWidth, H = innerHeight;
  const o = $("#tools").getBoundingClientRect();
  const placed = [{ x: o.left, y: o.top, w: o.width, h: o.height }];
  const groups = [...$("#scene").children].sort((a, b) => a.dataset.rank - b.dataset.rank);
  for (const g of groups) {
    g.classList.remove("scrolls");
    Object.assign(g.style, { left: "0px", top: "0px", maxHeight: "", maxWidth: `${W - 2 * MARGIN}px` });
  }
  for (const g of groups) {
    const { x, y, av, ah } = pointAnchor(g.dataset.position, g.dataset.alignment, W, H);
    const w = g.offsetWidth, hNatural = g.offsetHeight, first = g.firstElementChild?.offsetHeight || 0;
    // Wanted position for a height h (the anchoring edge or center stays at the same place).
    const wanted = h => ({ x: ah === "left" ? x : ah === "right" ? x - w : x - w / 2,
                           y: av === "top" ? y : av === "bottom" ? y - h : y - Math.min(first, h) / 2 });
    let h = hNatural, spot = null;
    while (true) {
      const v = wanted(h);
      spot = spotFree(v.x, v.y, w, h, placed, W, H);
      if (spot || h <= HEIGHT_MIN) break;
      h = Math.max(HEIGHT_MIN, h - STEP);
    }
    if (!spot) { h = Math.min(hNatural, HEIGHT_MIN); spot = spotFree(wanted(h).x, wanted(h).y, w, h, [], W, H) || wanted(h); }
    Object.assign(g.style, { left: `${Math.round(spot.x)}px`, top: `${Math.round(spot.y)}px` });
    if (h < hNatural) { g.style.maxHeight = `${Math.round(h)}px`; g.classList.add("scrolls"); }
    placed.push({ x: spot.x, y: spot.y, w, h });
  }
  placeGears();
}

// Supervision
const LABELS = { ok: "tout va bien", unknown: "état inconnu", warning: "à surveiller", critical: "à traiter" };

// Settings of the module: level (global: dot only; groups; problems: groups + checks to
// watch; all: all checks), hidden (groups not shown, also excluded from the overall state),
// discret (when all is fine, module reduced to a dot « Supervision : tout va bien », except while
// moving; it is no longer hidden: one sees that it works), column (vertical layout).
const SEVERITY = { ok: 0, unknown: 1, warning: 2, critical: 3 };
let lastState = null;  // for the list of groups of the settings panel

// Value cut only between its pieces separated by "," (« 17 avertissement(s) » / « il y a
// 20 h »): no "17" alone at the end of a line. Non-breaking spaces in each piece (<span>
// in nowrap are badly placed with the negative indent of the rows); a piece that is too long stays breakable.
const valueNonbreaking = v => String(v ?? "").split(", ")
  .map(m => escape(m.length > 40 ? m : m.replace(/ /g, " "))).join(", ");

// Muted dot (mutes.py): its real color, toned down, a crossed speaker; it counts nowhere.
const MUTED_ICON = '<svg class="mute-icon" viewBox="0 0 24 24" aria-hidden="true"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><line x1="23" y1="9" x2="17" y2="15"/><line x1="17" y1="9" x2="23" y2="15"/></svg>';
const muteTitle = c => c.muted ? `\nEn sourdine${c.muted.reason ? " : " + c.muted.reason : ""}` : "";
const dotCheck = c =>
  `<span class="check${c.muted ? " muted" : ""}" data-key="${escape(c.key)}" title="${escape(c.title)} : ${escape(c.value)}${escape(muteTitle(c))}"><i class="dot ${c.state}"></i>${escape(c.title)}` +
  `${c.muted ? MUTED_ICON : ""}<wbr><small>${valueNonbreaking(c.value)}</small></span>`;

// Detail bubble of a dot (click on its row in the module): title, value, complete detail as
// the dashboard shows it (for example the list of git repositories), time of the measurement, link to the
// dashboard. A single one at a time; closed by a click elsewhere, Escape, the × or a new click on the row.
let bubbleSup = null;  // { el, cle, module }
const checkOf = key => lastState?.groups.flatMap(g => g.checks).find(c => c.key === key);
function closeBubbleSup() { bubbleSup?.el.remove(); bubbleSup = null; }
function openBubbleSup(module, row, c) {
  closeBubbleSup();
  const b = document.createElement("div");
  b.className = "bubble-sup";
  const when = c.measured ? new Date(c.measured).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "";
  b.innerHTML = `<div class="head-bubble"><i class="dot ${c.state}"></i><b>${escape(c.title)}</b><span>${escape(c.value)}</span>` +
    `<button type="button" class="close" title="Fermer">${icon("x")}</button></div>` +
    (c.muted ? `<p class="mute-bubble">${MUTED_ICON} ${escape(muteTitle(c).trim())} (réglable dans le tableau de bord)</p>` : "") +
    (c.detail ? `<pre>${escape(c.detail)}</pre>` : "") +
    `<div class="footer-bubble"><span>${when ? `Mesuré le ${when}` : ""}</span><a href="/" target="_top">Tableau de bord</a></div>`;
  b.querySelector(".close").addEventListener("click", closeBubbleSup);
  document.body.append(b);
  const r = row.getBoundingClientRect(), width = Math.min(560, innerWidth - 16);
  b.style.width = `${width}px`;
  b.style.left = `${Math.max(8, Math.min(r.left, innerWidth - width - 8))}px`;
  b.style.top = r.bottom + 6 + b.offsetHeight <= innerHeight ? `${r.bottom + 6}px` : `${Math.max(8, r.top - 6 - b.offsetHeight)}px`;
  bubbleSup = { el: b, key: c.key, module };
}
document.addEventListener("click", ev => { if (bubbleSup && !ev.target.closest(".bubble-sup")) closeBubbleSup(); });
document.addEventListener("keydown", ev => { if (ev.key === "Escape" && bubbleSup) closeBubbleSup(); });
addEventListener("resize", closeBubbleSup);

// One dot per severity (red: to handle, orange: to watch, grey: unknown state), with its
// number; nothing to watch: « tout va bien » in green.
function counters(toWatch, muted = 0) {
  const n = states => toWatch.filter(c => states.includes(c.state)).length;
  const items = [["critical", n(["critical", "offline"]), "à traiter"], ["warning", n(["warning", "slow"]), "à surveiller"],
                 ["unknown", n(["unknown"]), "inconnu"]].filter(([, num]) => num);
  const mutedHtml = muted ? `<span class="counter muted">${MUTED_ICON}${muted} en sourdine</span>` : "";
  if (!items.length) return '<span class="counter ok">tout va bien</span>' + mutedHtml;
  return items.map(([state, num, label]) => `<span class="counter ${state}">${num} ${label}</span>`).join("") + mutedHtml;
}

// ⟳ button: runs all the checks again (like « Relancer les contrôles » of the taskbar
// icon); the results arrive through the stream as they come. The wheel spins for 8 s.
async function rerunSupervision(el, button) {
  if (el._rerun) return;
  el._rerun = true;  // the module is redrawn meanwhile: the wheel is put back there
  button.classList.add("runs");
  try { await fetch("/api/rerun", { method: "POST" }); } catch { /* service unreachable: the stream will say so */ }
  await new Promise(r => setTimeout(r, 8000));
  el._rerun = false;
  updateSupervision(el, Events.opened ? lastState : undefined);
}

// Content of a group card, in sub-zones like the dashboard:
// - checks with "row" (guests): one frame per row, its state first, then its others
//   colonnes (sauvegarde, service…) en retrait ;
// - checks with "block" (Disks, Storages…): one subtitle per block, in order of appearance;
//   those without block first, without subtitle.
const worst = cs => cs.reduce((p, c) => !c.muted && SEVERITY[c.state] > SEVERITY[p] ? c.state : p, "ok");
function group(cs, key) {
  const m = new Map();
  for (const c of cs) { const k = key(c); if (!m.has(k)) m.set(k, []); m.get(k).push(c); }
  return [...m];
}
const noRepeat = (value, label) =>
  label && value.toLowerCase().startsWith(`dernière ${label.toLowerCase()} `) ? value.slice(label.length + 10) : value;
function bodyCard(checks, onlyProblems = false) {
  const toSee = c => !onlyProblems || c.state !== "ok";
  if (checks.some(c => c.row)) {
    return group(checks, c => c.row || c.title).filter(([, cs]) => cs.some(toSee)).map(([name, cs]) => {
      const head = cs.find(c => c.column === "État") || (cs.length === 1 ? cs[0] : null);
      const others = cs.filter(c => c !== head && toSee(c)).map(c =>
        `<span class="check" data-key="${escape(c.key)}" title="${escape(c.title)} : ${escape(c.value)}"><i class="dot ${c.state}"></i>` +
        `${escape(c.column || c.title)}<wbr><small>${valueNonbreaking(noRepeat(c.value, c.column))}</small></span>`).join("");
      return `<div class="sub-zone framed ${worst(cs)}"><span class="check head-row"${head ? ` data-key="${escape(head.key)}"` : ""}><i class="dot ${head ? head.state : worst(cs)}"></i>` +
        `${escape(name)}<wbr><small>${head ? valueNonbreaking(head.value) : ""}</small></span>${others ? `<div class="next">${others}</div>` : ""}</div>`;
    }).join("");
  }
  const blocks = group([...checks.filter(c => !c.block), ...checks.filter(c => c.block)].filter(toSee), c => c.block || "");
  return blocks.map(([block, cs]) => `<div class="sub-zone">${block ? `<span class="title-block">${escape(block)}</span>` : ""}` +
    cs.map(c => dotCheck(c)).join("") + "</div>").join("");
}

// Size (handles) and columns specific to each display mode of the supervision: when changing
// mode, those of the mode left are stored in "by_level", those of the chosen mode taken back (absent:
// automatiques).
const SETTINGS_BY_LEVEL = ["width", "height_max", "column_width", "column_width_details",
  "columns_top", "columns_top_count", "columns_bottom", "columns_bottom_count"];
function changeLevel(r, level) {
  const old = r.level || "groups";
  if (level === old) return;
  r.by_level ||= {};
  r.by_level[old] = Object.fromEntries(SETTINGS_BY_LEVEL.filter(k => r[k] !== undefined).map(k => [k, r[k]]));
  for (const k of SETTINGS_BY_LEVEL) delete r[k];
  Object.assign(r, r.by_level[level] || {});
  r.level = level;
}

// Column modes: auto (as many as fit, by the column width), fixed (N columns sharing the width),
// one (a single column, no wider than the set width), wide (a single
// column over the whole width).
const MODES_COLUMNS = { auto: "Auto", fixed: "Nombre fixe", one: "Une colonne limitée", wide: "Une colonne étendue" };
function gridColumns(mode, count, width) {
  if (mode === "fixed") return `repeat(${count || 2}, minmax(0, 1fr))`;
  if (mode === "one") return `minmax(0, ${width}em)`;
  if (mode === "wide") return "minmax(0, 1fr)";
  return `repeat(auto-fill, minmax(min(100%, ${width}em), 1fr))`;
}
function fieldColumns(r, where, label, keyWidth, fallback, min, max) {
  const mode = r[`columns_${where}`] || "auto", widthUnused = mode === "fixed" || mode === "wide";
  return field(label, `<div class="row">
      <select data-setting="columns_${where}">${Object.entries(MODES_COLUMNS).map(([v, n]) =>
        `<option value="${v}"${mode === v ? " selected" : ""}>${n}</option>`).join("")}</select>
      ${mode === "fixed" ? `<input type="number" min="2" max="8" data-setting="columns_${where}_count" value="${r[`columns_${where}_count`] || 2}" style="width:4.5em">` : ""}
    </div>
    <label class="${widthUnused ? "grey" : ""}">Largeur de colonne : <span>${r[keyWidth] || fallback} car.</span></label>
    <input type="range" min="${min}" max="${max}" step="1" data-setting="${keyWidth}" value="${r[keyWidth] || fallback}" ${widthUnused ? "disabled" : ""}>`);
}

let resizing = false;  // handle being pulled: no refresh of the supervision (it would recreate the handle)

// state: the one pushed by the stream; absent, it is read; null: service unreachable.
async function updateSupervision(el, state) {
  if (resizing) return;
  const r = R.modules.find(m => m.id === el.dataset.id)?.settings || {};
  const level = r.level || "groups", hidden = r.hidden || [];
  // Size set with the handles (lock open): the width sets the number of columns, the height
  // follows the content up to the maximum height (beyond, scrolling). Old « En colonne » setting
  // kept as long as no width is chosen.
  el.classList.toggle("column", !!r.column && !r.width);
  el.classList.toggle("sized", !!r.width);
  // Columns of the groups (top) and of the checks to watch (bottom): mode and width set in the panel.
  el.style.setProperty("--grid-top", gridColumns(r.columns_top, r.columns_top_count, r.column_width || 10));
  el.style.setProperty("--grid-bottom", gridColumns(r.columns_bottom, r.columns_bottom_count, r.column_width_details || 12));
  el.style.width = r.width ? `${r.width}px` : "";
  // Maximum height carried by the content (which scrolls), not by the frame (which keeps its handles).
  el.style.setProperty("--height-max", r.height_max ? `${r.height_max}px` : "none");
  const cards = level === "everything" || level === "cards_problems";
  el.classList.toggle("detailed", cards);
  try {
    const e = state === undefined ? await (await fetch("/api/state")).json() : state;
    if (!e) throw new Error("service injoignable");
    lastState = e;
    // Checks marked "tab = false" (for example network of the PC, already told by the connection dot)
    // removed; state of each group computed again without them.
    const groups = e.groups.filter(g => !hidden.includes(g.name)).map(g => {
      const checks = g.checks.filter(c => c.tab !== false);
      return { ...g, checks, state: worst(checks) };   // muted dots left out
    }).filter(g => g.checks.length);
    const toWatch = groups.flatMap(g => g.checks).filter(c => c.state !== "ok" && !c.muted);
    const mutedCount = groups.flatMap(g => g.checks).filter(c => c.muted).length;
    const global = groups.reduce((worst, g) => SEVERITY[g.state] > SEVERITY[worst] ? g.state : worst, "ok");
    const num = toWatch.length;
    // Discreet and nothing to watch: a single line, green dot, at its natural size.
    const reduced = !!r.discret && !num && !document.body.classList.contains("editing");
    el.classList.toggle("reduced", reduced);
    if (reduced) {
      el.classList.remove("sized", "detailed", "column");
      el.style.width = "";
    }
    // Header like the dashboard (logo tinted with the overall state, title, counter in a dot), except
    // in « État global seul » (or reduced) which keeps its simple line.
    let html = level === "global" || reduced
      ? `<span class="global"><i class="dot ${global}"></i>Supervision : ${num ? num + " à regarder" : "tout va bien"}</span>`
      : `<span class="global header-sup"><span class="logo-sup ${global}">${icon("activity")}</span>` +
        `<b>Supervision</b>${counters(toWatch, mutedCount)}</span>`;
    if (!reduced && (level === "groups" || level === "problems")) {
      html += groups.map(g => `<span title="${escape(g.checks.filter(c => c.state !== "ok" && !c.muted)
        .map(c => `${c.title} : ${c.value}`).join("\n") || "Tout est au vert")}"><i class="dot ${g.state}"></i>${escape(g.name)}</span>`).join("");
    }
    if (level === "problems" && num) html += `<div class="details">${toWatch.map(dotCheck).join("")}</div>`;
    if (cards && !reduced) {
      // One card per group, with its large icon (Proxmox, Syncthing logos…). « Cartes et
      // contrôles à regarder »: all the cards, but inside only the checks that are not
      // green, with their block subtitle or their guest.
      html += `<div class="details cards">${groups.map(g => [g, bodyCard(g.checks, level === "cards_problems")]).map(([g, body]) =>
        `<div class="group ${g.state}${body ? "" : " vide"}"><span class="name-group">` +
        `${svgLargeIcon(g.icon) ? `<span class="icon-group">${svgLargeIcon(g.icon)}</span>` : ""}` +
        `<span class="name">${escape(g.name)}</span><i class="dot ${g.state}"></i></span>` +
        body + "</div>").join("")}</div>`;
    }
    el.innerHTML = `<span class="actions-sup"><button type="button" class="rerun-sup${el._rerun ? " runs" : ""}" title="Relancer les contrôles maintenant">` +
                   `${icon("refresh-cw")}</button></span>` +
                   `<div class="content-sup">${html}</div>`;
    el.title = `Supervision : ${LABELS[global]}. Cliquer pour ouvrir le tableau de bord.`;
    el.querySelector(".rerun-sup").addEventListener("click", ev => rerunSupervision(el, ev.currentTarget));
    handlesModule(el, ".content-sup");
    stackCards(el);
    if (bubbleSup && bubbleSup.module === el) {
      const row = el.querySelector(`.check[data-key="${CSS.escape(bubbleSup.key)}"]`), c = checkOf(bubbleSup.key);
      if (row && c) openBubbleSup(el, row, c); else closeBubbleSup();
    }
  } catch {
    el.classList.remove("reduced");
    el.innerHTML = '<div class="content-sup"><span class="global"><i class="dot critical"></i>Supervision injoignable</span></div>';
    handlesModule(el, ".content-sup");
  }
}

// « Tout afficher » in columns: one card per group, stacked without holes (each card takes as many
// rows of 4 px as its height). Computed again when the width changes (handles, window).
function stackCards(el) {
  const d = el.querySelector(".details.cards");
  el._observer?.disconnect();
  if (!d) return;
  const fit = () => {
    const cards = [...d.children];
    if (!el.classList.contains("sized")) { cards.forEach(c => c.style.gridRowEnd = ""); return; }
    const gap = parseFloat(getComputedStyle(d).columnGap) || 0;
    for (const c of cards) c.style.gridRowEnd = `span ${Math.ceil((c.getBoundingClientRect().height + gap) / 4)}`;
  };
  fit();
  el._observer = new ResizeObserver(fit);
  el._observer.observe(d);
}

// Size of a module declared with `resize` (see Tab.module): width of the frame, maximum height of its
// content (selector), which scrolls beyond; handles. The supervision does the same in updateSupervision.
function sizeModule(el, m) {
  const selector = TYPES_MODULES[m.type]?.resize;
  if (!selector) return;
  const r = m.settings || {};
  el.classList.add("resizable");
  el.classList.toggle("sized", !!r.width);
  el.style.width = r.width ? `${r.width}px` : "";
  el.style.setProperty("--height-max", r.height_max ? `${r.height_max}px` : "none");
  el.querySelector(selector)?.classList.add("resize-content");
  handlesModule(el, selector);
}

// Handles (lock open only), one gesture each: middle of the right edge → width; middle of the
// top edge (pull up) or of the bottom one (down) → maximum height of the content (selector), shown by a dotted
// line that follows the mouse, even beyond the content (room planned for the days with more dots). Up to the
// edge of the screen: free height. Double-click: automatic width and height.
function handlesModule(el, selector) {
  el.querySelectorAll(":scope > .handle-sup, :scope > .info-height").forEach(x => x.remove());
  for (const direction of ["width", "top", "bottom"]) {
    const p = document.createElement("span");
    p.className = `handle-sup ${direction}`;
    p.title = direction === "width" ? "Tirer à gauche / à droite : largeur (double-clic : automatique)"
      : "Tirer : hauteur maximale (double-clic : automatique)";
    p.addEventListener("dblclick", ev => {
      ev.stopPropagation();
      const m = R.modules.find(x => x.id === el.dataset.id);
      if (direction === "width") delete m.settings.width;
      else delete m.settings.height_max;
      change(false, m);
    });
    p.addEventListener("pointerdown", ev => {
      ev.preventDefault();
      ev.stopPropagation();
      const m = R.modules.find(x => x.id === el.dataset.id), r0 = el.getBoundingClientRect();
      const content = el.querySelector(selector) || el, r1 = content.getBoundingClientRect();
      const natural = content.scrollHeight;
      const x0 = ev.clientX, y0 = ev.clientY, l0 = r0.width, h0 = r1.height;
      const marker = document.createElement("span");
      marker.className = `marker-height ${direction}`;
      marker.hidden = direction === "width";
      const tag = document.createElement("span");
      tag.className = "tag";
      marker.append(tag);
      el.querySelector(".info-height")?.remove();
      el.append(marker);
      el.draggable = false;
      resizing = true;
      p.setPointerCapture(ev.pointerId);
      const move = e => {
        if (direction === "width") {
          m.settings.width = Math.max(140, Math.min(innerWidth - 40, Math.round(l0 + e.clientX - x0)));
          el.classList.add("sized");
          el.classList.remove("column");
          el.style.width = `${m.settings.width}px`;
          placeSoon();
          return;
        }
        const h = Math.round(direction === "bottom" ? h0 + e.clientY - y0 : h0 - (e.clientY - y0));
        if (!m.settings.width) {  // the maximum height assumes a fixed width: the current one is kept
          m.settings.width = Math.round(l0);
          el.classList.add("sized");
          el.classList.remove("column");
          el.style.width = `${m.settings.width}px`;
        }
        const free = direction === "bottom" ? e.clientY > innerHeight - 12 : e.clientY < 12;
        if (free) { delete m.settings.height_max; el.style.setProperty("--height-max", "none"); tag.textContent = "hauteur libre"; }
        else {
          m.settings.height_max = Math.max(60, h);
          el.style.setProperty("--height-max", `${m.settings.height_max}px`);
          tag.textContent = `hauteur max ${m.settings.height_max} px`;
        }
        // Line at the chosen height, counted from the opposite edge of the content (it follows the mouse).
        const y = free ? e.clientY : direction === "bottom" ? r1.top + Math.max(60, h) : r1.bottom - Math.max(60, h);
        marker.style.top = `${y - el.getBoundingClientRect().top}px`;
        placeSoon();
      };
      const finish = () => {
        p.removeEventListener("pointermove", move);
        marker.remove();
        resizing = false;
        el.draggable = unlocked;
        delete m.settings.column;
        change(false, m);
      };
      p.addEventListener("pointermove", move);
      p.addEventListener("pointerup", finish, { once: true });
      p.addEventListener("pointercancel", finish, { once: true });
    });
    el.append(p);
  }
  // Lock open: reminder of the maximum height in force, under the zone.
  const r = R.modules.find(x => x.id === el.dataset.id)?.settings || {};
  const info = document.createElement("span");
  info.className = "info-height";
  info.textContent = r.height_max ? `hauteur max ${r.height_max} px` : "hauteur libre";
  el.append(info);
}

// State of the checks pushed by the service (events.js): when the tab opens, then on each change.
function ifVisible(f) { return () => { if (document.visibilityState === "visible") f(); }; }
Events.subscribe("state", e => { document.querySelectorAll(".mod-supervision").forEach(el => updateSupervision(el, e)); }, "/api/state");

// --- Photo de fond -------------------------------------------------------------------------------
// The old photo disappears right away (black background + wheel); on failure, new attempt every 10 s,
// and right away when the connection comes back. The next photo is preloaded.

let photoWanted = null, trial = null, pause = false;

// Like Tabliss: width = screen × pixel density, between 1920 and 3840, rounded up to the multiple of 240,
// quality 85. Same parameters as all the users of Tabliss: photos often already
// ready in the cache of Unsplash, so faster.
function urlScreen(photo) {
  if (!photo.resizable) return photo.url;
  const w = Math.ceil(Math.min(3840, Math.max(1920, innerWidth * devicePixelRatio)) / 240) * 240;
  return `${photo.url}&w=${w}&q=85`;
}

function loadPhoto(url) {
  if (url === photoWanted && !document.body.classList.contains("no-photo")) return;  // already shown
  photoWanted = url;
  clearTimeout(trial);
  const waiting = setTimeout(() => {  // no fading to black when the photo arrives quickly (cache)
    document.body.classList.add("no-photo");
    $("#loading").hidden = false;
  }, 150);
  const pre = new Image();
  pre.onload = () => {
    clearTimeout(waiting);
    if (url !== photoWanted) return;  // another photo was asked for meanwhile
    $("#photo").style.backgroundImage = `url("${url}")`;
    document.body.classList.remove("no-photo");
    $("#loading").hidden = true;
    preload();
  };
  pre.onerror = () => {
    clearTimeout(waiting);
    if (url !== photoWanted) return;
    document.body.classList.add("no-photo");
    $("#loading").hidden = false;
    $("#loading p").textContent = "Photo indisponible, nouvel essai dans 10 s…";
    trial = setTimeout(() => loadPhoto(url), 10000);
  };
  $("#loading p").textContent = "Chargement de la photo…";
  pre.src = url;
}

function photoPending() {
  return photoWanted && document.body.classList.contains("no-photo");
}

async function preload() {
  try {
    const { photo } = await (await fetch("/api/background/upcoming")).json();
    if (photo) new Image().src = urlScreen(photo);
  } catch {}
}

// Response of the server: { photo, pause, previous } (see statusdots/backgrounds.py).
function background(f) {
  const img = f && f.photo;
  $("#photos").hidden = !f;
  $("#previous").innerHTML = icon("arrow-left");
  $("#next").innerHTML = icon("arrow-right");
  if (f) {
    pause = f.pause;
    $("#pause").innerHTML = icon(f.pause ? "play" : "pause");
    $("#pause").title = f.pause ? "Reprendre : nouvelle photo à chaque onglet" : "Garder cette photo";
    $("#previous").disabled = !f.previous;
  }
  updateGestures(f);
  if (!img) return;
  loadPhoto(urlScreen(img));
  // « Photo » → page of the photo, name → page of the artist, then the description.
  const credit = $("#credit");
  const link = (url, text) => url ? `<a href="${escape(url)}">${escape(text)}</a>` : escape(text);
  if (img.source === "Locale") {
    // Image dropped by hand, or downloaded favourite (credit kept in its .json file).
    credit.innerHTML = img.credit
      ? `${link(img.photo_link, "Photo")}, ${link(img.author_link, img.credit)} · image locale${img.title ? ` · ${escape(img.title)}` : ""}`
      : `Image locale · ${escape(img.name || img.title)}`;
  } else if (img.source === "Unsplash") {
    credit.innerHTML = `${link(img.photo_link, "Photo")}, ${link(img.author_link, img.credit)}, ` +
      `${link(img.source_link, "Unsplash")}${img.title ? ` · ${escape(img.title)}` : ""}`;
  } else {
    // Bing: the credit already contains the description and the photographer (« Lieu (© Auteur/Agence) »).
    credit.innerHTML = `${link(img.photo_link, "Photo")}, Bing · ${escape(img.credit)}`;
  }
}

// --- Favourite, "do not show again" / delete, excluded photos ----------------------------------------------

let photoCurrent = null;

function updateGestures(f) {
  const img = f && f.photo;
  photoCurrent = img || null;
  $("#gestures").hidden = !img || !img.id;  // old photos without identifier: no gesture possible
  if (!img) return;
  const local = img.source === "Locale";
  const favorite = $("#favorite"), exclude = $("#exclude");
  favorite.hidden = local;
  favorite.classList.toggle("active", !!f.favorite);
  favorite.innerHTML = icon("star");
  favorite.title = f.favorite ? "Favori (copie dans les images locales) : cliquer pour retirer la copie"
                          : "Favori : télécharger cette photo dans les images locales";
  exclude.innerHTML = icon(local ? "trash-2" : "eye-off");
  exclude.title = local ? "Supprimer cette image du disque (vers la Corbeille)" : "Ne plus voir cette photo";
  $("#filters").hidden = local;
  $("#filters").innerHTML = icon("filter");
  $("#images-folder").hidden = !local && !f.favorite;
  $("#images-folder").innerHTML = icon("folder");
}

async function gesture(path, button) {
  button.disabled = true;
  try { background(await post(path, { id: photoCurrent.id })); }
  catch (e) { alert(e.message); }
  finally { button.disabled = false; }
}

$("#favorite").addEventListener("click", ev => gesture("/api/background/favorite", ev.currentTarget));
$("#exclude").addEventListener("click", ev => {
  if (photoCurrent?.source === "Locale") {
    if (R.background.confirm_deletion !== false &&
        !confirm(`Mettre « ${photoCurrent.name} » à la Corbeille ?`)) return;
    return gesture("/api/background/delete", ev.currentTarget);
  }
  gesture("/api/background/exclude", ev.currentTarget);
});

$("#images-folder").addEventListener("click", () => post("/api/images/open").catch(e => alert(e.message)));

async function displayExclusions() {
  const win = $("#win-exclusions");
  const items = await (await fetch("/api/exclusions")).json();
  win.querySelector("h2").textContent = `Photos exclues (${items.length})`;
  win.querySelector("ul").innerHTML = items.map(e => `<li data-id="${escape(e.id)}">
      ${e.thumbnail ? `<img src="${escape(e.thumbnail)}" alt="" loading="lazy">` : "<img alt=\"\">"}
      <div class="details">
        <div>${e.photo_link ? `<a href="${escape(e.photo_link)}" target="_blank" rel="noopener">${escape(e.title || "Photo")}</a>` : escape(e.title || "Photo")}</div>
        <div>${e.author_link ? `<a href="${escape(e.author_link)}" target="_blank" rel="noopener">${escape(e.credit)}</a>` : escape(e.credit || "")}</div>
        <small>${escape(e.source || "")} · exclue le ${escape(e.date || "?")}</small>
      </div>
      <button type="button" data-action="remove">Ne plus exclure</button></li>`).join("") ||
    '<li style="display:block">Aucune photo exclue.</li>';
  win.hidden = false;
}

$("#filters").addEventListener("click", displayExclusions);
$("#win-exclusions").addEventListener("click", async ev => {
  const b = ev.target.closest("button[data-action]");
  if (!b) return;
  if (b.dataset.action === "close") { $("#win-exclusions").hidden = true; return; }
  await post(`/api/exclusions/${encodeURIComponent(b.closest("li").dataset.id)}/remove`);
  displayExclusions();
});
$("#win-exclusions [data-action=close]").innerHTML = icon("x");
document.addEventListener("mousedown", ev => {
  if (!$("#win-exclusions").hidden && !ev.target.closest("#win-exclusions, #filters")) $("#win-exclusions").hidden = true;
});

function applyBackgroundSettings() {
  const f = R.background;
  $("#veil").style.opacity = f.darken ?? 0.2;
  $("#photo").style.filter = f.blur ? `blur(${f.blur}px)` : "";
  $("#photo").classList.toggle("blur", !!f.blur);
  document.documentElement.style.setProperty("--credit-width", `${f.credit_width || 420}px`);
}

// Width of the caption set with the handle (lock open): the size set by the browser becomes the setting.
// The handle (bottom right corner) must not start moving the module.
$("#credit").addEventListener("mousedown", ev => {
  const r = ev.currentTarget.getBoundingClientRect();
  if (unlocked && ev.clientX > r.right - 18 && ev.clientY > r.bottom - 18) ev.currentTarget.closest(".module").draggable = false;
});
document.addEventListener("mouseup", () => {
  enableMove();
  const credit = $("#credit");
  if (!credit.style.width) return;
  R.background.credit_width = Math.round(credit.getBoundingClientRect().width);
  credit.style.width = "";
  change();
});

async function changePhoto(action) {
  background(await post("/api/background/" + action));
}

for (const action of ["previous", "pause", "next"]) {
  document.getElementById(action).addEventListener("click", () => changePhoto(action));
}
// New photo on a tab left open, only when it is visible and not paused.
setInterval(() => {
  const minutes = R?.background?.change_minutes;
  if (!minutes || pause || document.visibilityState !== "visible") return;
  if (Date.now() - (window.lastChange || 0) >= minutes * 60000) {
    window.lastChange = Date.now();
    changePhoto("next");
  }
}, 30000);

// --- Moving the modules (lock) -------------------------------------------------------------
// Unlocked: drag a module to one of the 9 zones; where it is dropped in the zone gives its alignment.

let unlocked = false;

function updateLock() {
  $("#lock").innerHTML = icon(unlocked ? "unlock" : "lock");
  $("#lock").title = unlocked ? "Verrouiller les modules" : "Déverrouiller pour déplacer les modules";
  $("#lock").classList.toggle("active", unlocked);
  document.body.classList.toggle("editing", unlocked);
  if (!unlocked) { endDrag(); $("#popup-module").hidden = true; popupModule = null; }
  enableMove();
  placeGears();
}

// --- ⚙ gear of each module (lock open) and floating window of its settings ----------------------
// The gear goes above the module when there is room, otherwise below, left or right. A click
// opens a movable window (by its header) with only the settings of this module.
let popupModule = null;

function placeGears() {
  const zone = $("#gears");
  zone.replaceChildren();
  if (!unlocked) return;
  const T = 26, E = 6;
  for (const el of document.querySelectorAll("#scene .module")) {
    const r = el.getBoundingClientRect();
    if (!r.width) continue;
    const spots = [
      [r.right - T, r.top - T - E], [r.right - T, r.bottom + E],
      [r.left - T - E, r.top], [r.right + E, r.top],
    ];
    const [x, y] = spots.find(([x, y]) => x >= 2 && y >= 2 && x + T <= innerWidth - 2 && y + T <= innerHeight - 2)
      || [Math.min(r.right - T, innerWidth - T - 2), Math.max(2, r.top)];
    const b = document.createElement("button");
    b.type = "button";
    b.className = "gear-module";
    b.innerHTML = icon("settings");
    const m = R.modules.find(x => x.id === el.dataset.id);
    b.title = `Réglages : ${nameType(m?.type) || ""}${m?.settings?.title ? ` · ${m.settings.title}` : ""}`;
    Object.assign(b.style, { left: `${x}px`, top: `${y}px` });
    b.addEventListener("click", ev => { ev.stopPropagation(); openPopup(el.dataset.id, b); });
    zone.append(b);
  }
}

function openPopup(id, near) {
  popupModule = id;
  const p = $("#popup-module");
  p.hidden = false;
  drawPopup();
  // Last position where the window was placed, when the browser window has the same width;
  // otherwise, near the gear.
  let memo = null;
  try { memo = JSON.parse(localStorage.getItem("tab-popup-position") || "null"); } catch { /* stockage indisponible */ }
  const w = p.offsetWidth, h = p.offsetHeight;
  if (memo && memo.width === innerWidth) {
    p.style.left = `${Math.max(0, Math.min(memo.x, innerWidth - w))}px`;
    p.style.top = `${Math.max(0, Math.min(memo.y, innerHeight - 40))}px`;
  } else if (near) {
    const r = near.getBoundingClientRect();
    p.style.left = `${Math.max(8, Math.min(r.left - w / 2, innerWidth - w - 8))}px`;
    p.style.top = `${Math.max(8, Math.min(r.bottom + 6, innerHeight - h - 8))}px`;
  }
}

function drawPopup() {
  const p = $("#popup-module");
  const m = popupModule && R.modules.find(x => x.id === popupModule);
  if (!m || p.hidden) { p.hidden = true; return; }
  const scrolling = p.querySelector(".body-popup")?.scrollTop || 0;
  p.innerHTML = `<div class="head-popup" title="Glisser pour déplacer">${icon("settings")}<span>${nameType(m.type)}${m.settings?.title ? ` · ${escape(m.settings.title)}` : ""}</span>
      <button class="small" data-action="close-popup" title="Fermer">${icon("x")}</button></div>
    <div class="body-popup"><div class="card" data-module="${m.id}">${fieldsModule(m)}</div></div>`;
  p.querySelector(".body-popup").scrollTop = scrolling;
  // Moving by the header
  const head = p.querySelector(".head-popup");
  head.addEventListener("pointerdown", ev => {
    if (ev.target.closest("button")) return;
    const r = p.getBoundingClientRect(), dx = ev.clientX - r.left, dy = ev.clientY - r.top;
    head.setPointerCapture(ev.pointerId);
    const move = e => {
      p.style.left = `${Math.max(0, Math.min(e.clientX - dx, innerWidth - 60))}px`;
      p.style.top = `${Math.max(0, Math.min(e.clientY - dy, innerHeight - 40))}px`;
    };
    head.addEventListener("pointermove", move);
    head.addEventListener("pointerup", () => {
      head.removeEventListener("pointermove", move);
      const r2 = p.getBoundingClientRect();
      try {
        localStorage.setItem("tab-popup-position", JSON.stringify({ x: Math.round(r2.left), y: Math.round(r2.top), width: innerWidth }));
      } catch { /* stockage indisponible : position non retenue */ }
    }, { once: true });
  });
}
addEventListener("resize", () => placeGears());

function enableMove() {
  document.querySelectorAll(".module").forEach(m => { m.draggable = unlocked; });
}

$("#lock").addEventListener("click", () => { unlocked = !unlocked; updateLock(); });

let drag = null;
document.addEventListener("dragstart", ev => {
  const m = ev.target.closest?.(".module");
  if (!unlocked || !m) return;
  drag = m.dataset.id;
  m.classList.add("moved");
  ev.dataTransfer.effectAllowed = "move";
  ev.dataTransfer.setData("text/plain", drag);
});
// Also called on drop and on locking: after a drop, the modules are redrawn, the dragged
// element no longer exists and "dragend" does not arrive.
function endDrag() {
  document.querySelectorAll(".moved, .hover").forEach(e => e.classList.remove("moved", "hover"));
  $("#marker").hidden = true;
  drag = null;
}
document.addEventListener("dragend", endDrag);
// The drop point gives the zone (third of the window) and the alignment (third of the zone), shown by
// #marker. The moved module goes to the top of the list: placed first, it takes the targeted place and
// the others move (at the top of its stack when it joins other modules at the same place).
const NAMES_V = ["top", "middle", "bottom"], NAMES_H = ["left", "center", "right"];
function targetRepo(ev) {
  const W = innerWidth, H = innerHeight;
  const cx = Math.min(8, Math.max(0, Math.floor(ev.clientX / W * 9))), cy = Math.min(8, Math.max(0, Math.floor(ev.clientY / H * 9)));
  return { position: `${NAMES_V[Math.floor(cy / 3)]}-${NAMES_H[Math.floor(cx / 3)]}`, alignment: `${NAMES_V[cy % 3]}-${NAMES_H[cx % 3]}`,
           x: cx * W / 9, y: cy * H / 9, w: W / 9, h: H / 9 };
}
document.addEventListener("dragover", ev => {
  if (!drag) return;
  ev.preventDefault();
  const c = targetRepo(ev), r = $("#marker");
  Object.assign(r.style, { left: `${c.x}px`, top: `${c.y}px`, width: `${c.w}px`, height: `${c.h}px` });
  r.hidden = false;
  document.querySelectorAll(".location").forEach(e => e.classList.toggle("hover", e.dataset.position === c.position));
});
document.addEventListener("drop", ev => {
  if (!drag) return;
  ev.preventDefault();
  const c = targetRepo(ev), moved = R.modules.find(m => m.id === drag);
  R.modules = [moved, ...R.modules.filter(m => m !== moved)];
  Object.assign(moved, { position: c.position, alignment: c.alignment });
  endDrag();
  change(true);
});
// While editing, the clicks do not follow the links.
document.addEventListener("click", ev => {
  if (unlocked && ev.target.closest(".module")) ev.preventDefault();
}, true);

// --- Enregistrement -----------------------------------------------------------------------------

let timerBackup = null;

// structure: the list of modules changed (addition, deletion, order) → the panel is redrawn.
function change(structure = false, module = null) {
  module && !structure ? redrawModule(module) : displayModules(true);
  if (module && structure) redrawModule(module);
  if (structure && !$("#panel").hidden) drawPanel();
  if (structure) drawPopup();  // settings window of a module (for example link moved up): updated too
  saveSoon();
}

let savePending = false;   // change not saved yet: the received settings wait

function saveSoon() {
  clearTimeout(timerBackup);
  savePending = true;
  timerBackup = setTimeout(async () => {
    try { await post("/api/tab/settings", R); } catch (e) { alert("Réglages non enregistrés : " + e.message); }
    savePending = false;
  }, 400);
}

// Settings saved from another tab (stream, "tab" topic): applied here, except during a
// change in this tab (lock open, panel or module window open, save pending).
function settingsReceived(d) {
  if (!d || !R) return;
  if (savePending || document.body.classList.contains("editing")
      || !$("#panel").hidden || !$("#popup-module").hidden) return;
  const before = R, json = JSON.stringify(before);
  R = structuredClone(d.settings);
  completeSettings();
  if (JSON.stringify(R) === json) { R = before; return; }     // nothing new (or our own save)
  displayModules(true);
  applyBackgroundSettings();
}

// Background setting changed (source, collection, switch): save first, so that the service
// draws the next photo with the new settings.
async function saveThenChangePhoto() {
  clearTimeout(timerBackup);
  displayModules(true);
  try { await post("/api/tab/settings", R); } catch (e) { return alert("Réglages non enregistrés : " + e.message); }
  finally { savePending = false; }
  changePhoto("next");
}

// Online / local switch (bottom left), disabled when the source is "local" or "none".
function updateToggle() {
  const f = R.background, blocked = f.source === "local" || f.source === "none";
  const mode = f.source === "local" ? "local" : f.mode || "remote";
  document.querySelectorAll("#toggle button").forEach(b => {
    b.classList.toggle("chosen", b.dataset.mode === mode);
    b.disabled = blocked;
  });
  $("#toggle").title = blocked ? "Source choisie dans les réglages : bascule désactivée" : "Photos en ligne ou images locales";
}
document.querySelectorAll("#toggle button").forEach(b => b.addEventListener("click", () => {
  if (R.background.mode === b.dataset.mode) return;
  R.background.mode = b.dataset.mode;
  saveThenChangePhoto();
}));

// --- Settings panel -------------------------------------------------------------------------

const POSITIONS = ["top-left", "top-center", "top-right", "middle-left", "middle-center",
                   "middle-right", "bottom-left", "bottom-center", "bottom-right"];
const openedItems = new Set();  // modules whose settings are expanded

function field(tag, html, hint = "") {
  return `<label>${tag}</label>${html}${hint ? `<p class="hint">${hint}</p>` : ""}`;
}

function drawPanel() {
  drawPopup();
  const p = $("#panel");
  const f = R.background;
  p.innerHTML = `
    <div class="header"><h2>Fond</h2><button class="small" data-action="close" title="Fermer">${icon("x")}</button></div>
    <div class="card">
      ${field("Source", `<select data-background="source">
        <option value="unsplash"${f.source === "unsplash" ? " selected" : ""}>Unsplash : une photo par onglet</option>
        <option value="bing"${f.source === "bing" ? " selected" : ""}>Bing : photos du jour</option>
        <option value="local"${f.source === "local" ? " selected" : ""}>Images locales uniquement</option>
        <option value="none"${f.source === "none" ? " selected" : ""}>Aucune photo</option></select>`,
        f.source === "local" ? "La bascule en ligne / locales du bas de page est alors désactivée." : "")}
      ${f.source === "unsplash" ? field("Collection Unsplash", `<div class="row"><input type="text" data-background="collection" value="${escape(f.collection || "")}" style="flex:1">
        <button class="button" data-action="collection-default" title="Collection officielle de Tabliss (1053828)">Par défaut</button></div>`,
        "Numéro de collection (dans son adresse unsplash.com/collections/<b>numéro</b>/…). Par défaut : 1053828, la collection officielle de Tabliss.") : ""}
      ${field("Images locales", `<div class="row"><span data-info-images class="hint" style="flex:1;margin:0">…</span>
        <button class="button" data-action="open-images">${icon("folder")} Ouvrir le dossier</button></div>`,
        "Déposez-y vos photos : format paysage, au moins 1920 × 1080 px (idéalement 3840 × 2160 pour un écran haute densité), " +
        "en JPEG ou WebP, de préférence sous 5 Mo pour un affichage rapide. Les favoris (★) y sont aussi téléchargés.")}
      <label class="case"><input type="checkbox" data-background="confirm_deletion" ${f.confirm_deletion !== false ? "checked" : ""}>
        Demander confirmation avant de supprimer une image locale</label>
      ${field(`Assombrir : <span>${Math.round((f.darken ?? 0) * 100)} %</span>`, `<input type="range" min="0" max="0.8" step="0.05" data-background="darken" value="${f.darken ?? 0.2}">`)}
      ${field(`Flou : <span>${f.blur || 0} px</span>`, `<input type="range" min="0" max="20" step="1" data-background="blur" value="${f.blur || 0}">`)}
      ${field("Nouvelle photo sur un onglet ouvert, toutes les (minutes)", `<input type="number" min="0" max="1440" data-background="change_minutes" value="${f.change_minutes ?? 15}">`, "0 : jamais.")}
    </div>

    <h2>Modules</h2>
    <div class="card row">
      <select data-action="type-add">${Object.values(TYPES_MODULES).filter(d => !MODULES_FIXED.includes(d.type)).map(d => `<option value="${d.type}">${d.name}</option>`).join("")}</select>
      <button class="button" data-action="add-module">Ajouter</button>
    </div>
    ${R.modules.map((m, i) => cardModule(m, i)).join("")}

    <h2>CSS personnalisé</h2>
    <div class="card">
      <textarea data-css spellcheck="false" placeholder=".mod-heure { font-weight: 300; }">${escape(R.css || "")}</textarea>
      <p class="hint">Appliqué tel quel à la page. Classes utiles : <code>.mod-liens</code>, <code>.mod-heure</code>, <code>.mod-meteo</code>,
        <code>.mod-tasks</code>, <code>.mod-supervision</code>, <code>.mod-connection</code>, <code>.mod-photo-details</code>, <code>#credit</code>, <code>.mod-photo-commands</code>.</p>
    </div>

    <h2>Emplacements</h2>
    <div class="card" data-location="data">
      <div class="title-card"><span class="name-fixed">Données</span></div>
      <p class="hint">Réglages de cette page, tâches, historique et état de la supervision.</p>
      <p class="path" data-path>…</p>
      <div class="row"><button class="button" data-action="location-choose">${icon("folder")} Changer…</button></div>
      <div class="choice"></div>
    </div>
    <div class="card" data-location="images">
      <div class="title-card"><span class="name-fixed">Images locales</span></div>
      <p class="path" data-path>…</p>
      <div class="row">
        <button class="button" data-action="location-choose">${icon("folder")} Changer…</button>
        <button class="button" data-action="open-images">${icon("external-link")} Ouvrir</button>
      </div>
      <div class="choice"></div>
    </div>
    <p class="hint">Conseil : choisissez un dossier couvert par vos sauvegardes.</p>

    <h2>Réglages</h2>
    <div class="card">
      ${field("Thème de ce panneau", `<select data-theme-panel>
        ${[["auto", "Comme le système"], ["light", "Clair"], ["dark", "Sombre"]].map(([v, n]) =>
          `<option value="${v}"${(R.theme_panel || "auto") === v ? " selected" : ""}>${n}</option>`).join("")}</select>`)}
    </div>
    <div class="card row">
      <button class="button" data-action="export">Exporter</button>
      <button class="button" data-action="import">Importer</button>
      <button class="button danger" data-action="reset">Réinitialiser</button>
      <input type="file" accept="application/json,.json" data-file hidden>
    </div>
    <p class="hint">Enregistrés par le service de supervision : les mêmes dans tous les navigateurs.</p>`;
  fetch("/api/images").then(r => r.json()).then(i => {
    const info = p.querySelector("[data-info-images]");
    if (info) info.textContent = `${i.count} image${i.count > 1 ? "s" : ""} dans ${i.folder}`;
  });
  fetch("/api/data").then(r => r.json()).then(d => {
    for (const what of ["data", "images"]) {
      const c = p.querySelector(`[data-location="${what}"] [data-path]`);
      if (c) c.textContent = d[what];
    }
  });
}

// --- Change of location of the data or of the images --------------------------------------------
// 1. Windows folder picker (opened by the service); 2. analysis of the chosen folder; 3. choice
// offered by its content; 4. the service applies then restarts, the page reloads.

async function chooseLocation(card) {
  const what = card.dataset.location, zone = card.querySelector(".choice");
  zone.innerHTML = '<p class="hint">Choisissez le dossier dans la fenêtre de Windows (elle peut s\'ouvrir derrière le navigateur)…</p>';
  try {
    const { path } = await post("/api/data/choose", { what });
    if (!path) { zone.innerHTML = ""; return; }
    propose(card, what, await post("/api/data/analyze", { what, path }));
  } catch (e) { zone.innerHTML = `<p class="hint error">${escape(e.message)}</p>`; }
}

function propose(card, what, info) {
  const zone = card.querySelector(".choice");
  const button = (action, text, cls = "") => `<button class="button ${cls}" data-action="location-apply" data-choice="${action}">${text}</button>`;
  const cancel = '<button class="button" data-action="location-cancel">Annuler</button>';
  let html = `<p class="path">${escape(info.path)}</p>`;
  if (info.error) html += `<p class="hint error">${escape(info.error)}</p>${cancel}`;
  else if (info.same) html += `<p class="hint">C'est déjà l'emplacement actuel.</p>${cancel}`;
  else if (what === "data" && info.contains_data) {
    html += `<p class="hint">Ce dossier contient déjà des données de l'application.</p><div class="row">
      ${button("use", "Utiliser ces données")}${button("replace", "Les remplacer par les actuelles", "danger")}${cancel}</div>
      <p class="hint">« Utiliser » : les données actuelles restent où elles sont. « Remplacer » : les fichiers du dossier sont gardés sous un autre nom (.avant-date).</p>`;
  } else if (what === "data") {
    html += `<p class="hint">Les données seront déplacées dans ce dossier${info.empty ? "" : " (les autres fichiers qu'il contient ne seront pas touchés)"}.</p>
      <div class="row">${button("move", "Déplacer les données")}${cancel}</div>`;
  } else {
    html += `<p class="hint">${info.exists ? `${info.images} image${info.images > 1 ? "s" : ""} déjà dans ce dossier.` : "Le dossier sera créé."}</p>
      <div class="row">${button("merge", "Y déplacer mes images")}${button("use", "L'utiliser tel quel")}${cancel}</div>
      <p class="hint">« Y déplacer » : vos images actuelles y sont ajoutées ; un nom déjà pris est renommé, rien n'est écrasé.</p>`;
  }
  zone.innerHTML = html;
  zone.dataset.path = info.path;
}

async function applyLocation(card, action) {
  const what = card.dataset.location, zone = card.querySelector(".choice");
  zone.querySelectorAll("button").forEach(b => { b.disabled = true; });
  try {
    const r = await post("/api/data/apply", { what, path: zone.dataset.path, action });
    zone.innerHTML = `<p class="hint">${escape(r.message)}<br>Redémarrage du service…</p>`;
    // The service comes back in a few seconds: the page reloads as soon as it answers.
    await new Promise(ok => setTimeout(ok, 1500));
    for (let i = 0; i < 40; i++) {
      try { await fetch("/api/data"); location.reload(); return; } catch { await new Promise(ok => setTimeout(ok, 1000)); }
    }
    zone.innerHTML = '<p class="hint error">Le service ne répond plus : relancez-le depuis le menu Démarrer (raccourci Supervision).</p>';
  } catch (e) {
    zone.innerHTML = `<p class="hint error">${escape(e.message)}</p>`;
  }
}

function cardModule(m, i) {
  const [tmin, tmax] = sizesType(m.type);
  const opened = openedItems.has(m.id);
  return `<div class="card" data-module="${m.id}">
    <div class="title-card">
      <input type="checkbox" data-field="active" ${m.active ? "checked" : ""} title="Afficher ce module">
      <button class="name" data-action="expand" title="Afficher les réglages du module">${nameType(m.type)}${m.settings?.title ? ` · ${escape(m.settings.title)}` : ""}</button>
      <button class="small" data-action="raise" title="Monter" ${i === 0 ? "disabled" : ""}>${icon("arrow-up")}</button>
      <button class="small" data-action="lower" title="Descendre" ${i === R.modules.length - 1 ? "disabled" : ""}>${icon("arrow-down")}</button>
      <button class="small" data-action="expand" title="Réglages du module">${icon(opened ? "chevron-up" : "settings")}</button>
      ${MODULES_FIXED.includes(m.type) ? "" : `<button class="small" data-action="delete-module" title="Supprimer ce module">${icon("trash-2")}</button>`}
    </div>
    ${opened ? fieldsModule(m) : ""}
  </div>`;
}

function fieldsModule(m) {
  const [tmin, tmax] = sizesType(m.type);
  return `
      ${field("Zone", `<div class="positions">${POSITIONS.map(p =>
        `<button data-position="${p}" title="${p}" class="${m.position === p ? "chosen" : ""}"></button>`).join("")}</div>`)}
      ${field("Alignement dans la zone", `<div class="positions">${POSITIONS.map(p =>
        `<button data-alignment="${p}" title="${p}" class="${m.alignment === p ? "chosen" : ""}"></button>`).join("")}</div>`,
        "Plusieurs modules de même zone et même alignement s'empilent dans l'ordre de la liste. En cas de manque de place, le plus bas dans la liste cède ; un module déposé à la souris passe en tête de liste.")}
      ${field(`Taille : <span>${m.size} px</span>`, `<input type="range" min="${tmin}" max="${tmax}" data-field="size" value="${m.size}">`)}
      ${field(`Fond : <span>${Math.round(backgroundModule(m) * 100)} %</span>`, `<input type="range" min="0" max="0.9" step="0.05" data-field="background" value="${backgroundModule(m)}">`)}
      <label class="case"><input type="checkbox" data-field="background_blur" ${m.background_blur === false ? "" : "checked"}> Flouter la photo derrière le fond</label>
      ${settingsModule(m)}`;
}

function settingsModule(m) {
  const r = m.settings || {};
  if (m.type === "supervision") {
    const levels = { global: "État global seul", groups: "Groupes", problems: "Groupes et contrôles à regarder",
      cards_problems: "Cartes et contrôles à regarder", everything: "Tous les contrôles" };
    const groups = lastState ? lastState.groups.map(g => g.name) : [];
    return `${field("Affichage", `<select data-setting="level">${Object.entries(levels).map(([v, n]) =>
        `<option value="${v}"${(r.level || "groups") === v ? " selected" : ""}>${n}</option>`).join("")}</select>`)}
      ${field("Groupes affichés", groups.map(name => `<label class="case"><input type="checkbox" data-group="${escape(name)}"
        ${(r.hidden || []).includes(name) ? "" : "checked"}> ${escape(name)}</label>`).join("") || '<p class="hint">Service injoignable.</p>',
        "Un groupe masqué ne compte pas non plus dans l'état global.")}
      <label class="case"><input type="checkbox" data-setting="discret" ${r.discret ? "checked" : ""}> Réduire à une pastille quand tout va bien</label>
      ${fieldColumns(r, "top", "Colonnes des groupes (en haut)", "column_width", 10, 6, 24)}
      ${fieldColumns(r, "bottom", "Colonnes des contrôles à regarder (en bas)", "column_width_details", 12, 8, 40)}
      <p class="hint">Les colonnes s'appliquent quand la zone a une largeur réglée aux poignées ; les lignes trop
        longues passent à la ligne.</p>
      <p class="hint">Taille : verrou ouvert, poignée du milieu du bord droit pour la largeur (elle règle le nombre de
        colonnes) ; poignées du milieu des bords haut et bas pour la hauteur maximale (la hauteur suit le contenu
        jusque-là, puis la zone défile). Double-clic sur une poignée : automatique.</p>`;
  }
  return TYPES_MODULES[m.type]?.settings?.(m) || "";
}

function moduleOf(el) {
  const card = el.closest("[data-module]");
  return card && R.modules.find(m => m.id === card.dataset.module);
}

// Input: applied right away to the page, without redrawing the panel (the cursor stays in place).
for (const target of [$("#panel"), $("#popup-module")]) target.addEventListener("input", ev => {
  const t = ev.target, m = moduleOf(t);
  const value = t.type === "checkbox" ? t.checked : t.type === "range" || t.type === "number" ? Number(t.value) : t.value;
  const tag = t.previousElementSibling?.querySelector?.("span");
  if (t.dataset.background) {
    R.background[t.dataset.background] = value;
    if (tag) tag.textContent = t.dataset.background === "darken" ? `${Math.round(value * 100)} %` : `${value} px`;
    if (t.dataset.background === "source") { drawPanel(); saveThenChangePhoto(); }
    else change();
  } else if (t.dataset.themePanel !== undefined) {
    R.theme_panel = t.value;
    change();
  } else if (t.dataset.css !== undefined) {
    R.css = t.value;
    change();
  } else if (t.dataset.field && m) {
    m[t.dataset.field] = value;
    if (tag) tag.textContent = t.dataset.field === "background" ? `${Math.round(value * 100)} %` : `${value} px`;
    const el = t.dataset.field === "active" ? null : elementModule(m);
    if (el) { styleModule(el, m); placeSoon(); saveSoon(); }   // size, background, blur: nothing to rebuild
    else change();
  } else if (t.dataset.setting === "level" && m) {
    changeLevel(m.settings, value);
    change(false, m);
    drawPanel();
  } else if (t.dataset.setting && m) {
    m.settings[t.dataset.setting] = value;
    const label = t.previousElementSibling?.querySelector?.("span") || t.previousElementSibling?.matches?.("label") && t.previousElementSibling.querySelector("span");
    if (label && t.dataset.setting.startsWith("column_width")) label.textContent = `${value} car.`;
    change(false, m);
    if (/^colonnes_(haut|bas)$/.test(t.dataset.setting)) drawPanel();
  } else if (t.dataset.group !== undefined && m) {
    const hidden = new Set(m.settings.hidden || []);
    t.checked ? hidden.delete(t.dataset.group) : hidden.add(t.dataset.group);
    m.settings.hidden = [...hidden];
    change(false, m);
  } else if (m) {
    TYPES_MODULES[m.type]?.input?.(t, m);
  }
});

// Unsplash collection changed: new photo once the input is over.
for (const target of [$("#panel"), $("#popup-module")]) target.addEventListener("change", ev => {
  if (ev.target.dataset.background === "collection") saveThenChangePhoto();
});

for (const target of [$("#panel"), $("#popup-module")]) target.addEventListener("click", async ev => {
  const b = ev.target.closest("button[data-action], button[data-position], button[data-alignment]");
  if (!b) return;
  const m = moduleOf(b);
  const a = b.dataset.action;
  if (b.dataset.position && m) { m.position = m.alignment = b.dataset.position; change(); drawPanel(); return; }
  if (b.dataset.alignment && m) { m.alignment = b.dataset.alignment; change(); drawPanel(); return; }
  if (a === "close") { $("#panel").hidden = true; return; }
  if (a === "close-popup") { $("#popup-module").hidden = true; popupModule = null; return; }
  if (a === "collection-default") {
    R.background.collection = "1053828";
    drawPanel();
    return saveThenChangePhoto();
  }
  if (a === "open-images") return post("/api/images/open");
  if (a === "location-choose") return chooseLocation(b.closest("[data-location]"));
  if (a === "location-apply") return applyLocation(b.closest("[data-location]"), b.dataset.choice);
  if (a === "location-cancel") { b.closest(".choice").innerHTML = ""; return; }
  if (a === "expand") { openedItems.has(m.id) ? openedItems.delete(m.id) : openedItems.add(m.id); drawPanel(); return; }
  if (a === "raise" || a === "lower") {
    const i = R.modules.indexOf(m), j = a === "raise" ? i - 1 : i + 1;
    [R.modules[i], R.modules[j]] = [R.modules[j], R.modules[i]];
    return change(true);
  }
  if (a === "delete-module") {
    if (!confirm(`Supprimer le module « ${nameType(m.type)} » ?`)) return;
    R.modules = R.modules.filter(x => x !== m);
    return change(true);
  }
  if (a === "add-module") {
    const type = $("#panel [data-action=type-add]").value;
    const id = `${type}-${Date.now().toString(36)}`;
    R.modules.push({ id, type, active: true, position: "middle-center", ...structuredClone(TYPES_MODULES[type].fallback) });
    openedItems.add(id);
    return change(true);
  }
  const action = m && TYPES_MODULES[m.type]?.actions?.[a];
  if (action) return action(b, m);
  if (a === "export") {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([JSON.stringify(R, null, 2)], { type: "application/json" }));
    link.download = `new-tab-${new Date().toISOString().slice(0, 10)}.json`;
    link.click();
    return;
  }
  if (a === "import") return $("#panel [data-file]").click();
  if (a === "reset") {
    if (!confirm("Revenir aux réglages de départ (config.toml) ? Les modifications faites ici seront perdues.")) return;
    R = await post("/api/tab/reset");
    displayModules();
    drawPanel();
  }
});

for (const target of [$("#panel"), $("#popup-module")]) target.addEventListener("change", async ev => {
  if (ev.target.dataset.file === undefined) return;
  const file = ev.target.files[0];
  if (!file) return;
  try {
    R = await post("/api/tab/settings", JSON.parse(await file.text()));
    displayModules();
    drawPanel();
  } catch (e) { alert("Import impossible : " + e.message); }
});

$("#open-settings").innerHTML = icon("settings");
$("#open-settings").addEventListener("click", () => {
  const p = $("#panel");
  p.hidden = !p.hidden;
  if (!p.hidden) drawPanel();
});
// A click outside the panel closes it. A click in the panel can redraw it: the clicked element is
// then no longer in the page (isConnected), this is not a click outside.
document.addEventListener("click", ev => {
  const p = $("#panel");
  if (p.hidden || !ev.target.isConnected || ev.target.closest("#panel, #open-settings, #choice-icon")) return;
  p.hidden = true;
});
// Same thing for the floating settings window of a module (its gear opens it without going through here).
document.addEventListener("click", ev => {
  const p = $("#popup-module");
  if (p.hidden || !ev.target.isConnected || ev.target.closest("#popup-module, .gear-module, #choice-icon")) return;
  p.hidden = true;
  popupModule = null;
});
document.addEventListener("keydown", ev => {
  if (ev.key === "Escape") for (const s of ["#panel", "#choice-icon", "#win-exclusions", "#popup-module"]) $(s).hidden = true;
});

// --- Startup ------------------------------------------------------------------------------------

// page.js and page.css files of the active modules; a file that does not load does not prevent the page from showing.
async function loadModulesPage() {
  const pages = await fetch("/api/tab/pages").then(r => r.json());
  const load = (el, parent) => new Promise(ok => { el.onload = el.onerror = ok; parent(el); });
  await Promise.all(pages.filter(p => p.css).map(p => load(Object.assign(document.createElement("link"), { rel: "stylesheet", href: p.css }),
                                                              el => $("#custom-css").before(el))));     // the custom CSS stays last
  for (const p of pages.filter(p => p.js)) {
    await load(Object.assign(document.createElement("script"), { src: p.js }), el => document.head.append(el));
  }
}

async function start() {
  updateLock();
  await loadModulesPage();
  const tab = await fetch("/api/tab").then(r => r.json());
  R = tab.settings;
  await Promise.all(Object.values(TYPES_MODULES).map(d => Promise.resolve().then(() => d.load?.()).catch(() => {})));
  displayModules();
  background(tab.background_image);
  window.lastChange = Date.now();
  Events.subscribe("tab", settingsReceived);
  for (const d of Object.values(TYPES_MODULES)) d.ready?.();
}

start();
