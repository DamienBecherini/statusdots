"use strict";
/* Page « Nouvel onglet » : modules (liens, heure, météo, tâches, supervision, connexion, photo) ancrés dans
   9 zones sans se chevaucher (moteur de placement), photo de fond, panneau de réglages (roue crantée) et
   déplacement des modules (cadenas). Les réglages sont enregistrés par le service (/api/onglet/reglages). */

// --- Outils -----------------------------------------------------------------------------------

const $ = s => document.querySelector(s);
const escape = t => String(t ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
// Icônes Feather (MIT), livrées avec la page (web/vendor/feather.min.js).
const icon = name => (feather.icons[name] || feather.icons.link).toSvg({ class: "icon", "aria-hidden": "true" });
const NAMES_ICONS = Object.keys(feather.icons);

// Page affichée dans le cadre de l'extension firefox/extension (nouvel onglet à barre d'adresse vide) :
// les liens ouvrent l'onglet entier, pas le cadre.
if (window.top !== window) document.head.append(Object.assign(document.createElement("base"), { target: "_top" }));

async function post(path, body) {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" },
                                  body: body === undefined ? "{}" : JSON.stringify(body) });
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || r.statusText);
  return d;
}

let R = null;  // réglages : { modules: [...], fond: {...}, css }

// Types de modules : ceux du cœur plus bas, les autres déclarés par le page.js de leur module.
// Onglet.module({ type, nom, tailles: [min, max], defaut: { taille, reglages }, rendre(el, reglages, module),
//   reglages(module) : HTML du panneau, saisie(cible, module), actions: { nom: (bouton, module) => … },
//   charger() : avant le premier affichage, pret() : après. })
// Un type absent garde ses réglages et n'est simplement pas affiché.
const TYPES_MODULES = {};
const Tab = { module(d) { TYPES_MODULES[d.type] = d; } };
const nameType = type => TYPES_MODULES[type]?.name || `${type} (module absent)`;
const sizesType = type => TYPES_MODULES[type]?.sizes || [9, 40];
const MODULES_FIXED = ["photo-details", "photo-commands"];  // ni ajoutés ni supprimés, seulement masqués

function displayErrorModule(el, text) {
  const z = el.querySelector(".error-ai");
  z.hidden = !text;
  z.textContent = text || "";
}

// --- Affichage des modules ----------------------------------------------------------------------

const RENDERED = {
  supervision(el) {
    // Un clic sur une ligne de contrôle ouvre sa bulle de détail (ex. quels dépôts git) ; ailleurs dans la
    // zone, le tableau de bord (pas en édition, ni sur le bouton ⟳ ou les poignées).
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
  // Les éléments existent une fois pour toutes (événements branchés au démarrage) : le module les accueille.
  "photo-details"(el) { el.append($("#toggle"), $("#credit"), $("#gestures")); },
  "photo-commands"(el) { el.append($("#photos")); },
};
Tab.module({ type: "supervision", name: "Supervision", sizes: [10, 28], render: RENDERED.supervision,
                fallback: { size: 14, settings: { level: "groups", hidden: [], discret: false } } });
Tab.module({ type: "photo-details", name: "Photo : informations", sizes: [10, 20], render: RENDERED["photo-details"], fallback: { size: 12, settings: {} } });
Tab.module({ type: "photo-commands", name: "Photo : commandes", sizes: [10, 24], render: RENDERED["photo-commands"], fallback: { size: 14, settings: {} } });

// Fond noir semi-transparent derrière le module (0 : aucun) ; la supervision en a un par défaut.
const backgroundModule = m => m.background ?? (m.type === "supervision" ? 0.5 : 0);

// Réglages d'avant le moteur de placement : alignement = zone ; modules photo ajoutés en tête de liste
// (empilés contre le bord, sous la supervision).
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
  if (background > 0) el.style.setProperty("--fond", background); else el.style.removeProperty("--fond");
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

// Réglage propre à un module : lui seul est redessiné, les autres ne bougent pas.
function redrawModule(m) {
  const old = elementModule(m), type = TYPES_MODULES[m.type];
  if (!old || !type) return;
  const el = createModule(m);
  el.draggable = old.draggable;
  old.replaceWith(el);
  type.render(el, m.settings || {}, m);
  observer.observe(el);
  placeSoon();
}

// reutiliser : les modules déjà affichés gardent leur élément et leur contenu, ils sont seulement replacés.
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
    // Les modules photo accueillent des éléments remis en réserve plus haut : ils les reprennent, sans rien recharger.
    if (!resumed || MODULES_FIXED.includes(m.type)) type.render(el, m.settings || {}, m);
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
// Chaque groupe (.ancre : modules de même zone et même alignement) vise son point d'ancrage : coin,
// milieu de bord ou centre de sa zone (un tiers de la fenêtre). Empilement : contre le bord d'ancrage
// (haut : vers le bas ; bas : vers le haut) ; au milieu, le premier module est centré et les suivants
// dessous. Les groupes sont posés un par un, par priorité (rang dans la liste des modules ; roue crantée
// et cadenas d'abord) : à leur place si elle est libre, sinon à la place libre la plus proche, bord à bord
// avec ceux déjà posés et dans la fenêtre. Sans place libre, le groupe rétrécit en hauteur (défilement)
// jusqu'à HAUTEUR_MIN ; en dernier recours il chevauche.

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

// Place libre la plus proche de (x0, y0) pour une boîte w × h : positions candidates bord à bord avec
// les boîtes posées (et la position voulue), dans la fenêtre, sans chevauchement.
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
    // Position voulue pour une hauteur h (le bord ou le centre d'ancrage reste au même endroit).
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
const LABELS = { ok: "tout va bien", unknown: "état unknown", warning: "à surveiller", critical: "à traiter" };

// Réglages du module : niveau (global : pastille seule ; groupes ; problemes : groupes + contrôles à
// regarder ; tout : tous les contrôles), masques (groupes non affichés, exclus aussi de l'état global),
// discret (quand tout va bien, module réduit à une pastille « Supervision : tout va bien », sauf en
// déplacement ; il n'est plus caché : on voit qu'il fonctionne), colonne (disposition verticale).
const SEVERITY = { ok: 0, unknown: 1, warning: 2, critical: 3 };
let lastState = null;  // pour la liste des groupes du panneau de réglages

// Valeur coupée seulement entre ses morceaux séparés par « , » (« 17 avertissement(s) » / « il y a
// 20 h ») : pas de « 17 » seul en bout de ligne. Espaces insécables dans chaque morceau (des <span>
// en nowrap se placent mal avec le retrait négatif des lignes) ; un morceau trop long reste sécable.
const valueNonbreaking = v => String(v ?? "").split(", ")
  .map(m => escape(m.length > 40 ? m : m.replace(/ /g, " "))).join(", ");

const dotCheck = c =>
  `<span class="check" data-key="${escape(c.key)}" title="${escape(c.title)} : ${escape(c.value)}"><i class="dot ${c.state}"></i>${escape(c.title)}` +
  `<wbr><small>${valueNonbreaking(c.value)}</small></span>`;

// Bulle de détail d'une pastille (clic sur sa ligne dans le module) : titre, valeur, détail complet tel
// que le tableau de bord le montre (ex. la liste des dépôts git), heure de la mesure, lien vers le tableau
// de bord. Une seule à la fois ; fermée par un clic ailleurs, Échap, le × ou un nouveau clic sur la ligne.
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

// Une pastille par gravité (rouge : à traiter, orange : à surveiller, gris : état inconnu), avec son
// nombre ; rien à regarder : « tout va bien » en vert.
function counters(toWatch) {
  const n = states => toWatch.filter(c => states.includes(c.state)).length;
  const items = [["critical", n(["critical", "offline"]), "à traiter"], ["warning", n(["warning", "slow"]), "à surveiller"],
                 ["unknown", n(["unknown"]), "unknown"]].filter(([, num]) => num);
  if (!items.length) return '<span class="counter ok">tout va bien</span>';
  return items.map(([state, num, label]) => `<span class="counter ${state}">${num} ${label}</span>`).join("");
}

// Bouton ⟳ : relance tous les contrôles (comme « Relancer les contrôles » de l'icône de la barre des
// tâches) ; les résultats arrivent par le flux à mesure qu'ils tombent. La roue tourne 8 s.
async function rerunSupervision(el, button) {
  if (el._rerun) return;
  el._rerun = true;  // le module est redessiné entre-temps : la roue y est remise
  button.classList.add("runs");
  try { await fetch("/api/rerun", { method: "POST" }); } catch { /* service injoignable : le flux le dira */ }
  await new Promise(r => setTimeout(r, 8000));
  el._rerun = false;
  updateSupervision(el, Events.opened ? lastState : undefined);
}

// Contenu d'une carte de groupe, en sous-zones comme le tableau de bord :
// - contrôles avec « ligne » (invités) : un encadré par ligne, son état en tête, puis ses autres
//   colonnes (sauvegarde, service…) en retrait ;
// - contrôles avec « bloc » (Disques, Stockages…) : un intertitre par bloc, dans l'ordre d'apparition ;
//   ceux sans bloc d'abord, sans intertitre.
const worst = cs => cs.reduce((p, c) => SEVERITY[c.state] > SEVERITY[p] ? c.state : p, "ok");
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

// Taille (poignées) et colonnes propres à chaque mode d'affichage de la supervision : en changeant de
// mode, celles du mode quitté sont rangées dans « par_niveau », celles du mode choisi reprises (absentes :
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

// Modes de colonnes : auto (autant qu'il en tient, d'après la largeur de colonne), fixe (N colonnes
// qui se partagent la largeur), une (une colonne, pas plus large que la largeur réglée), etendue (une
// colonne sur toute la largeur).
const MODES_COLUMNS = { auto: "Auto", fixed: "Nombre fixe", a: "Une colonne limitée", extent: "Une colonne étendue" };
function gridColumns(mode, count, width) {
  if (mode === "fixed") return `repeat(${count || 2}, minmax(0, 1fr))`;
  if (mode === "a") return `minmax(0, ${width}em)`;
  if (mode === "extent") return "minmax(0, 1fr)";
  return `repeat(auto-fill, minmax(min(100%, ${width}em), 1fr))`;
}
function fieldColumns(r, where, label, keyWidth, fallback, min, max) {
  const mode = r[`colonnes_${where}`] || "auto", widthUnused = mode === "fixed" || mode === "extent";
  return field(label, `<div class="row">
      <select data-setting="colonnes_${where}">${Object.entries(MODES_COLUMNS).map(([v, n]) =>
        `<option value="${v}"${mode === v ? " selected" : ""}>${n}</option>`).join("")}</select>
      ${mode === "fixed" ? `<input type="number" min="2" max="8" data-setting="colonnes_${where}_nombre" value="${r[`colonnes_${where}_nombre`] || 2}" style="width:4.5em">` : ""}
    </div>
    <label class="${widthUnused ? "grey" : ""}">Largeur de colonne : <span>${r[keyWidth] || fallback} car.</span></label>
    <input type="range" min="${min}" max="${max}" step="1" data-setting="${keyWidth}" value="${r[keyWidth] || fallback}" ${widthUnused ? "disabled" : ""}>`);
}

let resizeSup = false;  // poignée tirée : pas de rafraîchissement du module (il recréerait la poignée)

// etat : celui poussé par le flux ; absent, il est lu ; null : service injoignable.
async function updateSupervision(el, state) {
  if (resizeSup) return;
  const r = R.modules.find(m => m.id === el.dataset.id)?.settings || {};
  const level = r.level || "groups", hidden = r.hidden || [];
  // Taille réglée aux poignées (verrou ouvert) : la largeur fixe le nombre de colonnes, la hauteur
  // suit le contenu jusqu'à la hauteur maximale (au-delà, défilement). Ancien réglage « En colonne »
  // gardé tant qu'aucune largeur n'est choisie.
  el.classList.toggle("column", !!r.column && !r.width);
  el.classList.toggle("sized", !!r.width);
  // Colonnes des groupes (en haut) et des contrôles à regarder (en bas) : mode et largeur réglés au panneau.
  el.style.setProperty("--grille-haut", gridColumns(r.columns_top, r.columns_top_count, r.column_width || 10));
  el.style.setProperty("--grille-bas", gridColumns(r.columns_bottom, r.columns_bottom_count, r.column_width_details || 12));
  el.style.width = r.width ? `${r.width}px` : "";
  // Hauteur maximale portée par le contenu (qui défile), pas par le cadre (qui garde ses poignées).
  el.style.setProperty("--hauteur-max", r.height_max ? `${r.height_max}px` : "none");
  const cards = level === "everything" || level === "cards_problems";
  el.classList.toggle("detailed", cards);
  try {
    const e = state === undefined ? await (await fetch("/api/state")).json() : state;
    if (!e) throw new Error("service injoignable");
    lastState = e;
    // Contrôles marqués « onglet = false » (ex. réseau du PC, déjà dit par la pastille de connexion)
    // retirés ; état de chaque groupe recalculé sans eux.
    const groups = e.groups.filter(g => !hidden.includes(g.name)).map(g => {
      const checks = g.checks.filter(c => c.tab !== false);
      return { ...g, checks, state: checks.reduce((p, c) => SEVERITY[c.state] > SEVERITY[p] ? c.state : p, "ok") };
    }).filter(g => g.checks.length);
    const toWatch = groups.flatMap(g => g.checks).filter(c => c.state !== "ok");
    const global = groups.reduce((worst, g) => SEVERITY[g.state] > SEVERITY[worst] ? g.state : worst, "ok");
    const num = toWatch.length;
    // Discret et rien à regarder : une seule ligne, pastille verte, à sa taille naturelle.
    const reduced = !!r.discret && !num && !document.body.classList.contains("editing");
    el.classList.toggle("reduced", reduced);
    if (reduced) {
      el.classList.remove("sized", "detailed", "column");
      el.style.width = "";
    }
    // En-tête façon tableau de bord (logo teinté de l'état général, titre, compteur en pastille), sauf
    // en « État global seul » (ou réduit) qui garde sa ligne simple.
    let html = level === "global" || reduced
      ? `<span class="global"><i class="dot ${global}"></i>Supervision : ${num ? num + " à regarder" : "tout va bien"}</span>`
      : `<span class="global header-sup"><span class="logo-sup ${global}">${icon("activity")}</span>` +
        `<b>Supervision</b>${counters(toWatch)}</span>`;
    if (!reduced && (level === "groups" || level === "problems")) {
      html += groups.map(g => `<span title="${escape(g.checks.filter(c => c.state !== "ok")
        .map(c => `${c.title} : ${c.value}`).join("\n") || "Tout est au vert")}"><i class="dot ${g.state}"></i>${escape(g.name)}</span>`).join("");
    }
    if (level === "problems" && num) html += `<div class="details">${toWatch.map(dotCheck).join("")}</div>`;
    if (cards && !reduced) {
      // Une carte par groupe, avec sa grande icône (logos Proxmox, Syncthing…). « Cartes et
      // contrôles à regarder » : toutes les cartes, mais dedans seulement les contrôles qui ne sont pas
      // au vert, avec leur intertitre de bloc ou leur invité.
      html += `<div class="details cards">${groups.map(g => [g, bodyCard(g.checks, level === "cards_problems")]).map(([g, body]) =>
        `<div class="group ${g.state}${body ? "" : " vide"}"><span class="name-group">` +
        `${svgLargeIcon(g.icon) ? `<span class="icon-group">${svgLargeIcon(g.icon)}</span>` : ""}` +
        `<span class="name">${escape(g.name)}</span><i class="dot ${g.state}"></i></span>` +
        body + "</div>").join("")}</div>`;
    }
    el.innerHTML = `<span class="actions-sup"><button type="button" class="rerun-sup${el._rerun ? " runs" : ""}" title="Relancer les contrôles maintenant">` +
                   `${icon("refresh-cw")}</button></span>` +
                   `<div class="content-sup">${html}</div>`;
    el.title = `Supervision : ${LABELS[global]}. Cliquer pour ouvrir le table de bord.`;
    el.querySelector(".rerun-sup").addEventListener("click", ev => rerunSupervision(el, ev.currentTarget));
    handlesSupervision(el);
    stackCards(el);
    if (bubbleSup && bubbleSup.module === el) {
      const row = el.querySelector(`.check[data-key="${CSS.escape(bubbleSup.key)}"]`), c = checkOf(bubbleSup.key);
      if (row && c) openBubbleSup(el, row, c); else closeBubbleSup();
    }
  } catch {
    el.classList.remove("reduced");
    el.innerHTML = '<div class="content-sup"><span class="global"><i class="dot critical"></i>Supervision injoignable</span></div>';
    handlesSupervision(el);
  }
}

// « Tout afficher » en colonnes : une carte par groupe, empilées sans trous (chaque carte occupe autant
// de rangées de 4 px que sa hauteur). Recalculé quand la largeur change (poignées, fenêtre).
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

// Poignées (verrou ouvert seulement), un geste chacune : milieu du bord droit → largeur ; milieu du
// bord haut (tirer vers le haut) ou du bas (vers le bas) → hauteur maximale, montrée par un trait en pointillés qui suit la souris, même au-delà du contenu (place
// prévue pour les jours où il y a plus de pastilles). Jusqu'au bord de l'écran : hauteur libre.
// Double-clic : largeur et hauteur automatiques.
function handlesSupervision(el) {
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
      const content = el.querySelector(".content-sup"), r1 = content.getBoundingClientRect();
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
      resizeSup = true;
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
        if (!m.settings.width) {  // la hauteur maximale suppose une largeur fixée : on garde l'actuelle
          m.settings.width = Math.round(l0);
          el.classList.add("sized");
          el.classList.remove("column");
          el.style.width = `${m.settings.width}px`;
        }
        const free = direction === "bottom" ? e.clientY > innerHeight - 12 : e.clientY < 12;
        if (free) { delete m.settings.height_max; el.style.setProperty("--hauteur-max", "none"); tag.textContent = "hauteur libre"; }
        else {
          m.settings.height_max = Math.max(60, h);
          el.style.setProperty("--hauteur-max", `${m.settings.height_max}px`);
          tag.textContent = `hauteur max ${m.settings.height_max} px`;
        }
        // Trait à la hauteur choisie, compté depuis le bord opposé du contenu (il suit la souris).
        const y = free ? e.clientY : direction === "bottom" ? r1.top + Math.max(60, h) : r1.bottom - Math.max(60, h);
        marker.style.top = `${y - el.getBoundingClientRect().top}px`;
        placeSoon();
      };
      const finish = () => {
        p.removeEventListener("pointermove", move);
        marker.remove();
        resizeSup = false;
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
  // Verrou ouvert : rappel de la hauteur maximale en vigueur, sous la zone.
  const r = R.modules.find(x => x.id === el.dataset.id)?.settings || {};
  const info = document.createElement("span");
  info.className = "info-height";
  info.textContent = r.height_max ? `hauteur max ${r.height_max} px` : "hauteur libre";
  el.append(info);
}

// État des contrôles poussé par le service (flux.js) : à l'ouverture de l'onglet, puis à chaque changement.
function ifVisible(f) { return () => { if (document.visibilityState === "visible") f(); }; }
Events.subscribe("state", e => { document.querySelectorAll(".mod-supervision").forEach(el => updateSupervision(el, e)); }, "/api/state");

// --- Photo de fond -------------------------------------------------------------------------------
// L'ancienne photo disparaît aussitôt (fond noir + roue) ; en cas d'échec, nouvel essai toutes les 10 s,
// et tout de suite quand la connexion revient. La photo suivante est préchargée.

let photoWanted = null, trial = null, pause = false;

// Comme Tabliss : largeur = écran × densité de pixels, entre 1920 et 3840, arrondie au multiple de 240
// supérieur, qualité 85. Mêmes paramètres que tous les utilisateurs de Tabliss : photos souvent déjà
// prêtes dans le cache d'Unsplash, donc plus rapides.
function urlScreen(photo) {
  if (!photo.resizable) return photo.url;
  const w = Math.ceil(Math.min(3840, Math.max(1920, innerWidth * devicePixelRatio)) / 240) * 240;
  return `${photo.url}&w=${w}&q=85`;
}

function loadPhoto(url) {
  if (url === photoWanted && !document.body.classList.contains("no-photo")) return;  // déjà affichée
  photoWanted = url;
  clearTimeout(trial);
  const waiting = setTimeout(() => {  // pas de passage au noir si la photo arrive vite (cache)
    document.body.classList.add("no-photo");
    $("#loading").hidden = false;
  }, 150);
  const pre = new Image();
  pre.onload = () => {
    clearTimeout(waiting);
    if (url !== photoWanted) return;  // une autre photo a été demandée entre-temps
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

// Réponse du serveur : { photo, pause, precedente } (voir supervision/fonds.py).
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
  // « Photo » → page de la photo, nom → page de l'artiste, puis la description.
  const credit = $("#credit");
  const link = (url, text) => url ? `<a href="${escape(url)}">${escape(text)}</a>` : escape(text);
  if (img.source === "Locale") {
    // Image déposée à la main, ou favori téléchargé (crédit gardé dans son fichier .json).
    credit.innerHTML = img.credit
      ? `${link(img.photo_link, "Photo")}, ${link(img.author_link, img.credit)} · image locale${img.title ? ` · ${escape(img.title)}` : ""}`
      : `Image locale · ${escape(img.name || img.title)}`;
  } else if (img.source === "Unsplash") {
    credit.innerHTML = `${link(img.photo_link, "Photo")}, ${link(img.author_link, img.credit)}, ` +
      `${link(img.source_link, "Unsplash")}${img.title ? ` · ${escape(img.title)}` : ""}`;
  } else {
    // Bing : le crédit contient déjà la description et le photographe (« Lieu (© Auteur/Agence) »).
    credit.innerHTML = `${link(img.photo_link, "Photo")}, Bing · ${escape(img.credit)}`;
  }
}

// --- Favori, « ne plus voir » / supprimer, photos exclues ----------------------------------------------

let photoCurrent = null;

function updateGestures(f) {
  const img = f && f.photo;
  photoCurrent = img || null;
  $("#gestures").hidden = !img || !img.id;  // anciennes photos sans identifiant : pas de geste possible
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
  document.documentElement.style.setProperty("--largeur-credit", `${f.credit_width || 420}px`);
}

// Largeur de la légende réglée à la poignée (cadenas ouvert) : la taille posée par le navigateur devient le réglage.
// La poignée (coin bas droit) ne doit pas lancer le déplacement du module.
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
// Nouvelle photo sur un onglet resté ouvert, seulement s'il est visible et hors pause.
setInterval(() => {
  const minutes = R?.background?.change_minutes;
  if (!minutes || pause || document.visibilityState !== "visible") return;
  if (Date.now() - (window.lastChange || 0) >= minutes * 60000) {
    window.lastChange = Date.now();
    changePhoto("next");
  }
}, 30000);

// --- Déplacement des modules (cadenas) -------------------------------------------------------------
// Déverrouillé : glisser un module vers l'une des 9 zones ; l'endroit du dépôt dans la zone donne son alignement.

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

// --- Roue ⚙ de chaque module (verrou ouvert) et fenêtre flottante de ses réglages ----------------------
// La roue se place au-dessus du module s'il y a la place, sinon dessous, à gauche ou à droite. Un clic
// ouvre une fenêtre déplaçable (par son en-tête) avec seulement les réglages de ce module.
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
  // Dernière position où la fenêtre a été posée, si la fenêtre du navigateur a la même largeur ;
  // sinon, près de la roue.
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
  // Déplacement par l'en-tête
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
// Aussi appelée au dépôt et au verrouillage : après un dépôt, les modules sont redessinés, l'élément
// glissé n'existe plus et « dragend » n'arrive pas.
function endDrag() {
  document.querySelectorAll(".moved, .hover").forEach(e => e.classList.remove("moved", "hover"));
  $("#marker").hidden = true;
  drag = null;
}
document.addEventListener("dragend", endDrag);
// Le point de dépôt donne la zone (tiers de la fenêtre) et l'alignement (tiers de la zone), montré par
// #repere. Le module déplacé passe en tête de liste : posé en premier, il prend la place visée et ce
// sont les autres qui se décalent (en haut de sa pile s'il rejoint d'autres modules au même endroit).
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
// Pendant l'édition, les clics ne suivent pas les liens.
document.addEventListener("click", ev => {
  if (unlocked && ev.target.closest(".module")) ev.preventDefault();
}, true);

// --- Enregistrement -----------------------------------------------------------------------------

let timerBackup = null;

// structure : la liste des modules a changé (ajout, suppression, ordre) → le panneau est redessiné.
function change(structure = false, module = null) {
  module && !structure ? redrawModule(module) : displayModules(true);
  if (module && structure) redrawModule(module);
  if (structure && !$("#panel").hidden) drawPanel();
  if (structure) drawPopup();  // fenêtre de réglages d'un module (ex. lien monté) : elle aussi à jour
  saveSoon();
}

let savePending = false;   // modification pas encore enregistrée : les réglages reçus attendent

function saveSoon() {
  clearTimeout(timerBackup);
  savePending = true;
  timerBackup = setTimeout(async () => {
    try { await post("/api/tab/settings", R); } catch (e) { alert("Réglages non enregistrés : " + e.message); }
    savePending = false;
  }, 400);
}

// Réglages enregistrés depuis un autre onglet (flux, sujet « onglet ») : appliqués ici, sauf pendant une
// modification dans cet onglet (cadenas ouvert, panneau ou fenêtre de module ouverts, enregistrement en attente).
function settingsReceived(d) {
  if (!d || !R) return;
  if (savePending || document.body.classList.contains("editing")
      || !$("#panel").hidden || !$("#popup-module").hidden) return;
  const before = R, json = JSON.stringify(before);
  R = structuredClone(d.settings);
  completeSettings();
  if (JSON.stringify(R) === json) { R = before; return; }     // rien de neuf (ou notre propre enregistrement)
  displayModules(true);
  applyBackgroundSettings();
}

// Réglage du fond changé (source, collection, bascule) : enregistrer d'abord, pour que le service
// tire la photo suivante avec les nouveaux réglages.
async function saveThenChangePhoto() {
  clearTimeout(timerBackup);
  displayModules(true);
  try { await post("/api/tab/settings", R); } catch (e) { return alert("Réglages non enregistrés : " + e.message); }
  finally { savePending = false; }
  changePhoto("next");
}

// Bascule en ligne / locales (bas gauche), désactivée si la source est « locales » ou « aucun ».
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

// --- Panneau de réglages -------------------------------------------------------------------------

const POSITIONS = ["top-left", "top-center", "top-right", "middle-left", "middle-center",
                   "middle-right", "bottom-left", "bottom-center", "bottom-right"];
const openedItems = new Set();  // modules dont les réglages sont dépliés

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
        <code>.mod-taches</code>, <code>.mod-supervision</code>, <code>.mod-connexion</code>, <code>.mod-photo-infos</code>, <code>#credit</code>, <code>.mod-photo-commands</code>.</p>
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

// --- Changement d'emplacement des données ou des images --------------------------------------------
// 1. sélecteur de dossiers de Windows (ouvert par le service) ; 2. analyse du dossier choisi ; 3. choix
// proposé selon son contenu ; 4. le service applique puis redémarre, la page se recharge.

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
    // Le service revient en quelques secondes : on recharge la page dès qu'il répond.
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

// Saisie : appliquée tout de suite à la page, sans redessiner le panneau (le curseur reste en place).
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
    if (el) { styleModule(el, m); placeSoon(); saveSoon(); }   // taille, fond, flou : rien à reconstruire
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

// Collection Unsplash modifiée : nouvelle photo une fois la saisie terminée.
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
    link.download = `nouvel-onglet-${new Date().toISOString().slice(0, 10)}.json`;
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
// Un clic hors du panneau le ferme. Un clic dans le panneau peut le redessiner : l'élément cliqué n'est
// alors plus dans la page (isConnected), ce n'est pas un clic à l'extérieur.
document.addEventListener("click", ev => {
  const p = $("#panel");
  if (p.hidden || !ev.target.isConnected || ev.target.closest("#panel, #open-settings, #choice-icon")) return;
  p.hidden = true;
});
// Même chose pour la fenêtre flottante des réglages d'un module (sa roue l'ouvre sans passer par ici).
document.addEventListener("click", ev => {
  const p = $("#popup-module");
  if (p.hidden || !ev.target.isConnected || ev.target.closest("#popup-module, .gear-module, #choice-icon")) return;
  p.hidden = true;
  popupModule = null;
});
document.addEventListener("keydown", ev => {
  if (ev.key === "Escape") for (const s of ["#panel", "#choice-icon", "#win-exclusions", "#popup-module"]) $(s).hidden = true;
});

// --- Démarrage ------------------------------------------------------------------------------------

// Fichiers page.js et page.css des modules actifs ; un fichier qui ne se charge pas n'empêche pas la page de s'afficher.
async function loadModulesPage() {
  const pages = await fetch("/api/tab/pages").then(r => r.json());
  const load = (el, parent) => new Promise(ok => { el.onload = el.onerror = ok; parent(el); });
  await Promise.all(pages.filter(p => p.css).map(p => load(Object.assign(document.createElement("link"), { rel: "stylesheet", href: p.css }),
                                                              el => $("#custom-css").before(el))));     // le CSS personnalisé reste le dernier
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
