"use strict";
// Vue « Sauvegardes » (sauvegardes.toml, reçu dans etat.page.sauvegardes) : le matériel imbriqué (lieu,
// machine, disque, volume), les données qui comptent, et les flux qui les copient. Trois présentations :
//   Schéma : les volumes reliés par des flèches, colorées selon la pastille du flux ; un clic sur une
//            donnée, un volume, un disque, une machine ou une flèche met en avant ce qui le concerne et
//            l'explique à droite.
//   Flux   : le tableau de tous les flux (de, vers, outil, rythme, conservation, chiffrement).
//   3-2-1  : pour chaque donnée, ses exemplaires, supports, copie hors de la maison et historique.
// Utilise les fonctions de app.js (el, grandeIcone, ORDRE, LIBELLES), appelées après le chargement.

let tabBackup = "schema";
try { tabBackup = localStorage.getItem("supervision-backups") || "schema"; } catch { /* stockage indisponible */ }
tabBackup = new URLSearchParams(location.search).get("backup") || tabBackup;  // lien direct : /?vue=sauvegardes&sauv=321
let selectionBackup = null;  // { type: "donnee" | "flux" | "volume" | "disque" | "machine", id }
{ // lien direct vers une sélection : &sel=donnee:coffre
  const [type, id] = (new URLSearchParams(location.search).get("selection") || "").split(":");
  if (id && ["dataset", "flow", "volume", "drive", "machine"].includes(type)) selectionBackup = { type, id };
}

const MODES = {
  backup: "sauvegarde avec historique", copy: "copie des dernières versions", sync: "synchronisation (sans versions)",
  git: "dépôt git (historique complet)", mirror: "miroir git",
};

// Index de la description : machines, disques, volumes par id ; lieu d'un volume ; flux par donnée.
function indexer(s) {
  const by = items => new Map((items || []).map(x => [x.id, x]));
  const ix = { machines: by(s.machine), drives: by(s.drive), volumes: by(s.volume), data: by(s.dataset),
               flow: s.flow || [], places: s.place || [] };
  ix.driveOf = v => ix.drives.get(ix.volumes.get(v)?.drive);
  ix.machineOf = v => ix.machines.get(ix.driveOf(v)?.machine);
  ix.offsite = v => (ix.machineOf(v)?.place || "home") !== "home";
  return ix;
}

// Pastilles : la clé telle quelle, ou avec / sans « distant/ » (page du PC ou du serveur).
function dotsBackup(state) {
  const m = new Map(state.groups.flatMap(g => g.checks).map(c => [c.key, c]));
  return key => m.get(key) || m.get("remote/" + key) || m.get(key.replace(/^distant\//, ""));
}
const worstBackup = states => states.sort((a, b) => ORDER.indexOf(b) - ORDER.indexOf(a))[0] || "unknown";
function stateFlow(f, find) {
  const cs = (f.dots || []).map(find).filter(Boolean);
  return { state: cs.length ? worstBackup(cs.map(c => c.state)) : "unknown", checks: cs };
}

// Règle 3-2-1 d'une donnée : exemplaires (volumes distincts), supports (disques), hors de la maison,
// historique (au moins un flux qui n'est pas une simple synchro).
function analyze(d, ix) {
  const flow = ix.flow.filter(f => (f.data || []).includes(d.id));
  const volumes = [...new Set([d.volume, ...flow.map(f => f.to)])];
  const supports = new Set(volumes.map(v => ix.driveOf(v)?.id).filter(Boolean)).size;
  const outside = volumes.some(v => ix.offsite(v));
  const history = flow.some(f => f.mode !== "sync");
  const missed = [];
  if (volumes.length < 3) missed.push(`${volumes.length} exemplaire${volumes.length > 1 ? "s" : ""} sur 3`);
  if (supports < 2) missed.push("un seul support");
  if (!outside) missed.push("rien hors de la maison");
  if (!history) missed.push("pas d'historique");
  // hors_regle = "raison" : donnée sans enjeu (en sommeil, se reconstruit) ; ses manques ne comptent pas.
  if (d.off_rule) return { flow, volumes, supports, outside, history, missed: [], state: "ok", offRule: d.off_rule };
  const state = volumes.length < 2 ? "critical" : missed.length ? "warning" : "ok";
  return { flow, volumes, supports, outside, history, missed, state };
}

function buildBackups(state) {
  const zone = document.getElementById("backups");
  const s = state.page?.backups;
  if (!s) { zone.replaceChildren(el("p", "discret", "Pas de description des sauvegardes (sauvegardes.toml absent).")); return; }
  const ix = indexer(s), find = dotsBackup(state);
  const analyses = new Map([...ix.data.values()].map(d => [d.id, analyze(d, ix)]));
  const runbook = f => f && state.page.runbooks ? state.page.runbooks + encodeURIComponent(f) : null;
  const ctx = { ix, find, analyses, runbook, state };
  ctxBackup = ctx;

  // Barre : présentations, puis le bilan 3-2-1 en une ligne.
  const bar = el("div", "barre-backup");
  const choice = el("div", "views");
  for (const [id, name] of [["schema", "Schéma"], ["flow", "Flux"], ["321", "Règle 3-2-1"]]) {
    const b = el("button", id === tabBackup ? "chosen" : "", name);
    b.type = "button";
    b.addEventListener("click", () => {
      tabBackup = id;
      try { localStorage.setItem("supervision-backups", id); } catch { /* idem */ }
      buildBackups(last);
    });
    choice.append(b);
  }
  const summary = el("p", "discret summary-backup");
  const n = e => [...analyses.values()].filter(a => a.state === e).length;
  summary.append(`${analyses.size} données : `, el("span", "count-321 ok", `${n("ok")} conformes`), ", ",
    el("span", "count-321 warning", `${n("warning")} à améliorer`), ", ",
    el("span", "count-321 critical", `${n("critical")} en un seul exemplaire`), ` · ${ix.flow.length} flux`);
  bar.append(choice, summary);

  const body = tabBackup === "flow" ? tableFlow(ctx) : tabBackup === "321" ? table321(ctx) : schemaBackup(ctx);
  zone.replaceChildren(bar, body);
  if (tabBackup === "schema") requestAnimationFrame(() => drawFlow(ctx));
}

// --- Schéma -------------------------------------------------------------------------------------------

function schemaBackup(ctx) {
  const { ix, find } = ctx;
  const frame = el("div", "schema-backup");
  const plan = el("div", "plan-backup");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.classList.add("arrows-backup");
  plan.append(svg);
  for (const place of ix.places) {
    const machines = [...ix.machines.values()].filter(m => (m.place || "home") === place.id);
    if (!machines.length) continue;
    const block = el("section", "place-backup " + (place.id === "home" ? "home" : "outside"));
    block.append(el("h3", "", place.name));
    // Colonnes de machines (champ colonne, sinon une par machine) : les flèches passent entre elles.
    const grid = el("div", "machines-backup"), columns = new Map();
    machines.forEach((m, i) => {
      const k = m.column ?? 100 + i;
      if (!columns.has(k)) columns.set(k, el("div", "column-backup"));
    });
    [...columns.keys()].sort((a, b) => a - b).forEach(k => grid.append(columns.get(k)));
    for (const [i, m] of machines.entries()) {
      const card = el("div", "machine-backup");
      const head = el("div", "head-machine-backup"), titles = el("div", "titles-node");
      titles.append(el("strong", "", m.name));
      if (m.subtitle) titles.append(el("small", "discret", m.subtitle));
      head.append(largeIcon(m.icon), titles);
      clickable(head, "machine", m.id, ctx);
      card.append(head);
      for (const d of [...ix.drives.values()].filter(x => x.machine === m.id)) {
        const drive = el("div", "drive-backup");
        const td = el("div", "head-drive-backup");
        const p = d.dot && find(d.dot);
        td.append(el("span", "dot " + (p ? p.state : "unknown")), el("span", "", d.name));
        if (!p) td.firstChild.classList.add("no");
        if (d.detail) td.title = d.detail;
        clickable(td, "drive", d.id, ctx);
        drive.append(td);
        const hardware = [d.wiring, d.support, d.size].filter(Boolean).join(" · ");
        if (hardware || d.role) {
          const badges = el("div", "badges-drive");
          if (hardware) badges.append(el("span", "badge-backup", hardware));
          if (d.role) badges.append(el("span", "badge-backup role", d.role));
          drive.append(badges);
        }
        for (const v of [...ix.volumes.values()].filter(x => x.drive === d.id)) drive.append(volumeBackup(v, ctx));
        card.append(drive);
      }
      columns.get(m.column ?? 100 + i).append(card);
    }
    block.append(grid);
    plan.append(block);
  }
  const info = el("aside", "info-backup");
  fillInfo(info, ctx);
  frame.append(plan, info);
  return frame;
}

// En-tête de machine ou de disque : sélectionnable à la souris et au clavier.
function clickable(e, type, id, ctx) {
  e.classList.add("selectable");
  e.dataset.selection = type + ":" + id;
  e.tabIndex = 0;
  e.setAttribute("role", "button");
  e.addEventListener("click", () => chooseBackup(type, id, ctx));
  e.addEventListener("keydown", ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); chooseBackup(type, id, ctx); } });
}

// Volumes d'une machine, d'un disque ou d'un volume sélectionné.
function volumesOf(type, id, ix) {
  const vols = [...ix.volumes.values()];
  if (type === "volume") return [id];
  if (type === "drive") return vols.filter(v => v.drive === id).map(v => v.id);
  return vols.filter(v => ix.drives.get(v.drive)?.machine === id).map(v => v.id);
}

function volumeBackup(v, ctx) {
  const { ix, analyses } = ctx;
  const b = el("div", "volume-backup");
  b.dataset.vol = v.id;
  const head = el("button", "head-volume-backup");
  head.type = "button";
  const p = v.dot && ctx.find(v.dot);
  if (p) head.append(el("span", "dot " + p.state));
  head.append(el("span", "name-volume", v.name));
  head.title = v.detail || "";
  head.addEventListener("click", () => chooseBackup("volume", v.id, ctx));
  b.append(head);
  if (v.layer) b.append(el("small", "layer-volume", v.layer));
  if (v.detail) b.append(el("small", "discret detail-volume", v.detail));
  // Données dont l'original est ici : une puce colorée selon la règle 3-2-1.
  const origins = [...ix.data.values()].filter(d => d.volume === v.id);
  if (origins.length) {
    const bullets = el("div", "bullets-backup");
    for (const d of origins) {
      const a = analyses.get(d.id);
      const could = el("button", "bullet-dataset " + a.state, d.name);
      could.type = "button";
      could.dataset.dataset = d.id;
      could.title = `${d.name} : ${a.offRule ? "hors règle, " + a.offRule : a.missed.length ? a.missed.join(", ") : "règle 3-2-1 respectée"}`;
      could.addEventListener("click", e => { e.stopPropagation(); chooseBackup("dataset", d.id, ctx); });
      bullets.append(could);
    }
    b.append(bullets);
  }
  return b;
}

// Un clic ailleurs que sur un élément du schéma (vide, page, autre cadre) ou Échap : plus de sélection.
// Le panneau d'explication garde la sienne (ses liens en changent).
let ctxBackup = null;
const deselect = () => {
  if (!selectionBackup || !ctxBackup) return;
  selectionBackup = null;
  applySelection(ctxBackup);
  fillInfo(document.querySelector("#backups .info-backup"), ctxBackup);
};
document.addEventListener("click", e => {
  if (view !== "backups" || tabBackup !== "schema") return;
  if (!e.target.closest(".head-volume-backup, .selectable, .bullet-dataset, .arrow-backup, .info-backup, .barre-backup")) deselect();
});
document.addEventListener("keydown", e => { if (e.key === "Escape" && view === "backups") deselect(); });

function chooseBackup(type, id, ctx) {
  selectionBackup = selectionBackup && selectionBackup.type === type && selectionBackup.id === id ? null : { type, id };
  applySelection(ctx);
  fillInfo(document.querySelector("#backups .info-backup"), ctx);
}

// Ce que la sélection concerne : flux, volumes et donnée mis en avant, le reste estompé.
function concerned(ctx) {
  const { ix, analyses } = ctx;
  if (!selectionBackup) return null;
  if (selectionBackup.type === "dataset") {
    const a = analyses.get(selectionBackup.id);
    return { flow: new Set(a.flow.map(f => f.id)), volumes: new Set(a.volumes), dataset: selectionBackup.id };
  }
  if (selectionBackup.type === "flow") {
    const f = ix.flow.find(x => x.id === selectionBackup.id);
    return { flow: new Set([f.id]), volumes: new Set([f.from, f.to]) };
  }
  const here = new Set(volumesOf(selectionBackup.type, selectionBackup.id, ix));
  const fl = ix.flow.filter(f => here.has(f.from) || here.has(f.to));
  return { flow: new Set(fl.map(f => f.id)), volumes: new Set([...here, ...fl.flatMap(f => [f.from, f.to])]) };
}

function applySelection(ctx) {
  const c = concerned(ctx), zone = document.querySelector("#backups .schema-backup");
  if (!zone) return;
  zone.classList.toggle("with-selection", !!c);
  zone.querySelectorAll("[data-vol]").forEach(e => {
    e.classList.toggle("concerns", !!c && c.volumes.has(e.dataset.vol));
    e.classList.toggle("chosen", !!selectionBackup && selectionBackup.type === "volume" && selectionBackup.id === e.dataset.vol);
  });
  zone.querySelectorAll("[data-selection]").forEach(e =>
    e.classList.toggle("chosen", !!selectionBackup && e.dataset.selection === selectionBackup.type + ":" + selectionBackup.id));
  zone.querySelectorAll("[data-flow]").forEach(e => e.classList.toggle("concerns", !!c && c.flow.has(e.dataset.flow)));
  zone.querySelectorAll(".bullet-dataset").forEach(e => e.classList.toggle("chosen", !!c && c.dataset === e.dataset.dataset));
}

// Flèches : de volume à volume. Côté de sortie et d'entrée selon la position relative ; plusieurs flux
// sur un même côté d'un volume sont répartis sur sa hauteur ; deux volumes dans la même colonne sont
// reliés par une boucle sur la droite.
function drawFlow(ctx) {
  const { ix, find } = ctx;
  const plan = document.querySelector("#backups .plan-backup");
  if (!plan) return;
  const svg = plan.querySelector("svg.arrows-backup");
  const base = plan.getBoundingClientRect();
  svg.setAttribute("width", plan.scrollWidth);
  svg.setAttribute("height", plan.scrollHeight);
  const box = id => {
    const e = plan.querySelector(`[data-vol="${CSS.escape(id)}"]`);
    if (!e) return null;
    const r = e.getBoundingClientRect();
    return { g: r.left - base.left, d: r.right - base.left, h: r.top - base.top, b: r.bottom - base.top };
  };
  // Côtés : pour chaque extrémité, « g » ou « d » ; puis répartition sur la hauteur.
  const traces = [];
  for (const f of ix.flow) {
    const a = box(f.from), b = box(f.to);
    if (!a || !b) continue;
    const ca = (a.g + a.d) / 2, cb = (b.g + b.d) / 2;
    const same = Math.abs(ca - cb) < 40;
    const its = same ? "d" : cb > ca ? "d" : "g", sb = same ? "d" : cb > ca ? "g" : "d";
    traces.push({ f, a, b, its, sb, same });
  }
  const bySide = new Map();
  const record = (vol, side, t, end) => {
    const k = vol + "|" + side;
    if (!bySide.has(k)) bySide.set(k, []);
    bySide.get(k).push([t, end]);
  };
  for (const t of traces) { record(t.f.from, t.its, t, "ya"); record(t.f.to, t.sb, t, "yb"); }
  for (const [k, items] of bySide) {
    const [vol] = k.split("|"), r = box(vol);
    // Ordre vertical : selon la hauteur de l'autre extrémité, pour limiter les croisements.
    items.sort((x, y) => (x[1] === "ya" ? x[0].b.h : x[0].a.h) - (y[1] === "ya" ? y[0].b.h : y[0].a.h));
    const top = r.h + 10, bottom = Math.max(r.h + 12, r.b - 8);
    items.forEach(([t, end], i) => { t[end] = items.length === 1 ? (r.h + Math.min(r.b, r.h + 40)) / 2 : top + (bottom - top) * i / (items.length - 1); });
  }
  const ns = "http://www.w3.org/2000/svg";
  const defs = document.createElementNS(ns, "defs");
  for (const e of ["ok", "unknown", "warning", "critical"]) {
    const m = document.createElementNS(ns, "marker");
    Object.entries({ id: "tip-" + e, viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: "auto-start-reverse" })
      .forEach(([k, v]) => m.setAttribute(k, v));
    const p = document.createElementNS(ns, "path");
    p.setAttribute("d", "M0,0 L10,5 L0,10 z");
    p.setAttribute("class", "tip-backup " + e);
    m.append(p);
    defs.append(m);
  }
  svg.replaceChildren(defs);
  traces.forEach((t, i) => {
    const { f, a, b } = t;
    const xa = t.its === "d" ? a.d : a.g, xb = t.sb === "d" ? b.d : b.g;
    const gap = t.same ? 36 + (i % 4) * 10 : Math.max(40, Math.abs(xb - xa) / 2.4);
    const c1 = xa + (t.its === "d" ? gap : -gap), c2 = xb + (t.sb === "d" ? gap : -gap);
    const d = `M${xa},${t.ya} C${c1},${t.ya} ${c2},${t.yb} ${xb},${t.yb}`;
    const { state } = stateFlow(f, find);
    const g = document.createElementNS(ns, "g");
    g.dataset.flow = f.id;
    g.setAttribute("class", "arrow-backup " + state + (f.mode === "sync" ? " sync" : "") + (f.to_check ? " to-check" : ""));
    const zone = document.createElementNS(ns, "path");  // large et invisible : plus facile à viser
    zone.setAttribute("d", d);
    zone.setAttribute("class", "zone-arrow");
    const line = document.createElementNS(ns, "path");
    line.setAttribute("d", d);
    line.setAttribute("class", "line-arrow");
    line.setAttribute("marker-end", `url(#tip-${state})`);
    if (f.mode === "sync") line.setAttribute("marker-start", `url(#tip-${state})`);
    const title = document.createElementNS(ns, "title");
    title.textContent = `${f.name} : ${f.tool}, ${f.schedule || ""}`;
    g.append(title, zone, line);
    g.addEventListener("click", () => chooseBackup("flow", f.id, ctx));
    svg.append(g);
  });
  applySelection(ctx);
}

// Fiche d'un disque ou d'un volume dans le panneau : les champs renseignés dans sauvegardes.toml.
const FIELDS_DRIVE = [["wiring", "Connectique"], ["support", "Support"], ["size", "Taille"], ["role", "Rôle"]];
const FIELDS_VOLUME = [["layer", "Couche"], ["mount", "Monté"], ["guests", "Invités"], ["content", "Contenu"],
  ["tools", "Écrit par"], ["protection", "Protégé par"]];
function runbookBackup(o, fields) {
  const dl = el("dl", "runbook-backup");
  for (const [k, title] of fields) {
    const v = o[k];
    if (!v || (Array.isArray(v) && !v.length)) continue;
    const dd = el("dd");
    if (Array.isArray(v)) {
      const ul = el("ul");
      ul.append(...v.map(x => el("li", "", x)));
      dd.append(ul);
    } else dd.textContent = v;
    dl.append(el("dt", "", title), dd);
  }
  return dl;
}

// Détail d'une pastille (vues Liste et Schéma) : si c'est celle d'un disque ou d'un volume de
// sauvegardes.toml, sa fiche (et celles des volumes d'un disque). Clés avec ou sans « distant/ ».
function runbookHardware(key, state) {
  const s = state?.page?.backups;
  if (!s) return null;
  const same = p => p && (p === key || p === "remote/" + key || "remote/" + p === key);
  const b = el("div", "hardware-detail");
  const d = (s.drive || []).find(x => same(x.dot));
  if (d) {
    b.append(runbookBackup(d, FIELDS_DRIVE));
    for (const v of (s.volume || []).filter(x => x.drive === d.id)) b.append(el("strong", "", v.name), runbookBackup(v, FIELDS_VOLUME));
    return b;
  }
  const v = (s.volume || []).find(x => same(x.dot));
  if (!v) return null;
  b.append(runbookBackup(v, FIELDS_VOLUME));
  return b;
}

// Panneau de droite : explication de la sélection, ou légende et données à risque.
function fillInfo(info, ctx) {
  if (!info) return;
  const { ix, analyses, find } = ctx;
  const nameVol = v => `${ix.machineOf(v)?.name || ""} · ${ix.volumes.get(v)?.name || v}`;
  if (!selectionBackup) {
    const worst = [...ix.data.values()].filter(d => analyses.get(d.id).state !== "ok")
      .sort((x, y) => ORDER.indexOf(analyses.get(y.id).state) - ORDER.indexOf(analyses.get(x.id).state) || !!y.essential - !!x.essential);
    const l = el("ul", "items-backup");
    l.append(...worst.slice(0, 8).map(d => {
      const li = el("li"), a = analyses.get(d.id), b = el("button", "link-backup", d.name);
      b.type = "button";
      b.addEventListener("click", () => chooseBackup("dataset", d.id, ctx));
      li.append(el("span", "dot " + a.state), b, el("small", "discret", " " + a.missed.join(", ")));
      return li;
    }));
    info.replaceChildren(el("h3", "", "Lire le schéma"),
      el("p", "discret", "Chaque flèche est un flux de copie, colorée selon sa pastille (gris : non surveillé). Pointillés : synchronisation, sans historique. Les puces sont les données dont l'original est dans ce volume, colorées selon la règle 3-2-1."),
      el("p", "discret", "Cliquer sur une donnée, un volume ou une flèche pour voir son chemin."),
      el("h3", "", "Données à améliorer"), l);
    return;
  }
  const blocks = [];
  if (selectionBackup.type === "dataset") {
    const d = ix.data.get(selectionBackup.id), a = analyses.get(d.id);
    blocks.push(el("h3", "", d.name));
    if (d.detail) blocks.push(el("p", "discret", d.detail));
    blocks.push(verdict321(a));
    const l = el("ol", "items-backup");
    l.append(el("li", "", `Original : ${nameVol(d.volume)}`));
    for (const f of a.flow)
      l.append(el("li", f.to === d.volume ? "discret" : "", `${nameVol(f.to)} : ${f.name} (${f.tool}, ${f.schedule || "?"})${f.to === d.volume ? ", même volume que l'original" : ""}`));
    blocks.push(el("h4", "", "Exemplaires"), l);
  } else if (selectionBackup.type === "flow") {
    blocks.push(...detailFlow(ix.flow.find(f => f.id === selectionBackup.id), ctx));
  } else {
    // Volume, disque ou machine : les flux qui sortent de ses volumes, qui y entrent, ou qui restent dedans.
    const { type, id } = selectionBackup;
    const obj = type === "volume" ? ix.volumes.get(id) : type === "drive" ? ix.drives.get(id) : ix.machines.get(id);
    blocks.push(el("h3", "", type === "volume" ? nameVol(id) : type === "drive" ? `${ix.machines.get(obj.machine)?.name} · ${obj.name}` : obj.name));
    if (obj.detail || obj.subtitle) blocks.push(el("p", "discret", obj.detail || obj.subtitle));
    const here = new Set(volumesOf(type, id, ix));
    // Du matériel aux usages : le disque (connectique, rôle), puis chaque volume (couche, montage,
    // invités, contenu, outils qui y écrivent).
    if (type === "drive") {
      blocks.push(runbookBackup(obj, FIELDS_DRIVE));
      for (const v of here) {
        const vol = ix.volumes.get(v), b = el("button", "link-backup title-runbook-volume", vol.name);
        b.type = "button";
        b.addEventListener("click", () => chooseBackup("volume", v, ctx));
        const h = el("h4");
        h.append(b);
        blocks.push(h, runbookBackup(vol, FIELDS_VOLUME));
      }
    } else if (type === "volume") {
      const d = ix.drives.get(obj.drive);
      blocks.push(el("p", "discret", `Sur ${d.name}` + (d.wiring ? ` (${[d.wiring, d.support].filter(Boolean).join(", ")})` : "") + (d.role ? `, rôle : ${d.role}` : "")),
        runbookBackup(obj, FIELDS_VOLUME));
    } else {
      const l = el("ul", "items-backup");
      l.append(...[...ix.drives.values()].filter(d => d.machine === id).map(d => {
        const li = el("li"), b = el("button", "link-backup", d.name);
        b.type = "button";
        b.addEventListener("click", () => chooseBackup("drive", d.id, ctx));
        li.append(b, el("small", "discret", " " + [d.wiring, d.role].filter(Boolean).join(" · ")));
        return li;
      }));
      blocks.push(el("h4", "", "Disques"), l);
    }
    const outgoing = ix.flow.filter(f => here.has(f.from) && !here.has(f.to)), incoming = ix.flow.filter(f => here.has(f.to) && !here.has(f.from));
    const internal = ix.flow.filter(f => here.has(f.from) && here.has(f.to) && type !== "volume");
    const items = (title, fl, other) => {
      if (!fl.length) return [];
      const l = el("ul", "items-backup");
      l.append(...fl.map(f => {
        const li = el("li"), b = el("button", "link-backup", f.name);
        b.type = "button";
        b.addEventListener("click", () => chooseBackup("flow", f.id, ctx));
        li.append(el("span", "dot " + stateFlow(f, find).state), b, el("small", "discret", " " + nameVol(f[other])));
        return li;
      }));
      return [el("h4", "", title), l];
    };
    blocks.push(...items("Copié vers", outgoing, "to"), ...items("Reçoit", incoming, "from"),
      ...items(type === "machine" ? "Dans la machine" : "Dans le disque", internal, "to"));
    if (!outgoing.length && !incoming.length && !internal.length) blocks.push(el("p", "discret", "Aucun flux déclaré."));
  }
  const close = el("button", "close-backup", "×");
  close.type = "button";
  close.title = "Fermer";
  close.addEventListener("click", () => { selectionBackup = null; applySelection(ctx); fillInfo(info, ctx); });
  info.replaceChildren(close, ...blocks);
}

function verdict321(a) {
  const p = el("p", "verdict-321 " + a.state);
  p.append(el("span", "dot " + a.state),
    a.offRule ? `Hors règle 3-2-1 : ${a.offRule}.` : a.missed.length ? `À améliorer : ${a.missed.join(", ")}.` : "Règle 3-2-1 respectée.");
  return p;
}

function detailFlow(f, ctx) {
  const { ix, find, runbook } = ctx;
  const nameVol = v => `${ix.machineOf(v)?.name || ""} · ${ix.volumes.get(v)?.name || v}`;
  const { state, checks } = stateFlow(f, find);
  const dl = el("dl", "fields-backup");
  const field = (k, v) => { if (v) dl.append(el("dt", "", k), el("dd", "", v)); };
  field("De", nameVol(f.from));
  field("Vers", nameVol(f.to));
  field("Outil", f.tool);
  field("Mode", MODES[f.mode] || f.mode);
  field("Rythme", f.schedule);
  field("Conservation", f.retention);
  field("Chiffré", f.digit === undefined ? "" : f.digit ? "oui" : "non");
  field("Données", (f.data || []).map(id => ix.data.get(id)?.name || id).join(", "));
  const blocks = [el("h3", "", f.name)];
  if (f.to_check) blocks.push(el("p", "verdict-321 warning", "Déclaré de mémoire : à vérifier."));
  blocks.push(dl);
  if (f.note) blocks.push(el("p", "discret", f.note));
  const stateP = el("p", "state-flow");
  stateP.append(el("span", "dot " + state),
    checks.length ? checks.map(c => `${c.title} : ${c.value}`).join(" · ") : "Pas de pastille pour ce flux.");
  blocks.push(stateP);
  const link = runbook(f.runbook);
  if (link) { const a = el("a", "", "Ouvrir la fiche"); a.href = link; blocks.push(el("p", "", "")); blocks.at(-1).append(a); }
  return blocks;
}

// --- Tableau des flux ---------------------------------------------------------------------------------

function tableFlow(ctx) {
  const { ix, find } = ctx;
  const nameVol = v => `${ix.machineOf(v)?.name || ""} · ${ix.volumes.get(v)?.name || v}`;
  const t = el("table", "table-backup");
  const head = el("tr");
  for (const c of ["", "Flux", "De → vers", "Outil", "Rythme", "Conservation", "Chiffré", "Données"]) head.append(el("th", "", c));
  t.append(el("thead"));
  t.tHead.append(head);
  const body = el("tbody");
  for (const f of ix.flow) {
    const tr = el("tr");
    const { state, checks } = stateFlow(f, find);
    const p = el("td");
    p.append(el("span", "dot " + state));
    p.title = checks.map(c => `${c.title} : ${c.value}`).join("\n") || "Pas de pastille";
    const name = el("td");
    name.append(el("strong", "", f.name));
    if (f.to_check) name.append(el("small", "to-check", " à vérifier"));
    if (f.note) name.append(el("small", "discret block", f.note));
    const path = el("td", "", `${nameVol(f.from)} → ${nameVol(f.to)}`);
    tr.append(p, name, path, el("td", "", f.tool || ""), el("td", "", f.schedule || ""), el("td", "", f.retention || ""),
      el("td", "", f.digit ? "oui" : "non"),
      el("td", "", (f.data || []).map(id => ix.data.get(id)?.name || id).join(", ")));
    if (f.mode === "sync") tr.classList.add("sync");
    body.append(tr);
  }
  t.append(body);
  const envelope = el("div", "scrolls-backup");
  envelope.append(t);
  return envelope;
}

// --- Règle 3-2-1 --------------------------------------------------------------------------------------

function table321(ctx) {
  const { ix, analyses } = ctx;
  const nameVol = v => `${ix.machineOf(v)?.name || ""} · ${ix.volumes.get(v)?.name || v}`;
  const t = el("table", "table-backup");
  const head = el("tr");
  for (const c of ["", "Donnée", "Exemplaires", "Supports", "Hors maison", "Historique", "Où"]) head.append(el("th", "", c));
  t.append(el("thead"));
  t.tHead.append(head);
  const body = el("tbody");
  const data = [...ix.data.values()].sort((x, y) =>
    ORDER.indexOf(analyses.get(y.id).state) - ORDER.indexOf(analyses.get(x.id).state) || !!y.essential - !!x.essential);
  const yes = (ok, text) => el("td", ok ? "yes-321" : "no-321", text);
  for (const d of data) {
    const a = analyses.get(d.id), tr = el("tr");
    const p = el("td");
    p.append(el("span", "dot " + a.state));
    const name = el("td");
    name.append(el("strong", "", d.name));
    if (d.essential) name.append(el("small", "essential", " essential"));
    if (d.detail) name.append(el("small", "discret block", d.detail));
    const where = el("td");
    const l = el("ul", "items-backup");
    l.append(el("li", "", `${nameVol(d.volume)} (original)`), ...a.flow.map(f =>
      el("li", f.to === d.volume ? "discret" : "", `${nameVol(f.to)} : ${f.name}${f.to === d.volume ? " (même volume que l'original : ne compte pas)" : ""}`)));
    where.append(l);
    tr.append(p, name, yes(a.volumes.length >= 3, `${a.volumes.length} / 3`), yes(a.supports >= 2, `${a.supports} / 2`),
      yes(a.outside, a.outside ? "oui" : "non"), yes(a.history, a.history ? "oui" : "non"), where);
    body.append(tr);
  }
  t.append(body);
  const envelope = el("div", "scrolls-backup");
  envelope.append(el("p", "discret", "Règle 3-2-1 : au moins 3 exemplaires, sur 2 supports différents, dont 1 hors de la maison ; et au moins une copie avec historique (une synchronisation recopie aussi les erreurs et les suppressions)."), t);
  return envelope;
}

// Les flèches suivent la mise en page : à retracer quand la fenêtre change de taille.
let timerBackup = null;
window.addEventListener("resize", () => {
  if (view !== "backups" || tabBackup !== "schema") return;
  clearTimeout(timerBackup);
  timerBackup = setTimeout(() => buildBackups(last), 150);
});
