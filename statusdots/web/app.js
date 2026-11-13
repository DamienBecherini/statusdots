"use strict";

const LABELS = { ok: "Tout va bien", unknown: "État unknown", warning: "À surveiller", critical: "À traiter" };
const COLORS = { ok: "#2e9e5b", unknown: "#8a8f98", warning: "#e8a33d", critical: "#d64545" };
const openedItems = new Set();  // contrôles dépliés, conservés d'une actualisation à l'autre

// Groupes dépliés ou repliés par l'utilisateur (mémorisé dans ce navigateur) ; sans choix : un groupe
// tout vert est replié, les autres dépliés.
let choiceGroups = {};
try { choiceGroups = JSON.parse(localStorage.getItem("supervision-groups") || "{}"); } catch { /* stockage indisponible */ }
// Vue choisie (Liste, Schéma ou Sauvegardes), mémorisée dans ce navigateur.
let view = "list";
try { view = localStorage.getItem("supervision-view") || "list"; } catch { /* stockage indisponible */ }
view = new URLSearchParams(location.search).get("view") || view;  // lien direct : /?vue=schema
// Petit écran (téléphone) : pas de vue Schéma, illisible (bouton masqué par style.css) ; la liste à la place,
// sans effacer le choix mémorisé (il revient sur un écran plus large).
const SMALL_SCREEN = matchMedia("(max-width: 700px)");
const viewShown = () => (view === "schema" && SMALL_SCREEN.matches ? "list" : view);
SMALL_SCREEN.addEventListener("change", () => { if (view === "schema" && last) display(last, true); });
document.querySelectorAll(".views button").forEach(b => b.addEventListener("click", () => {
  view = b.dataset.view;
  try { localStorage.setItem("supervision-view", view); } catch { /* idem */ }
  display(last, true);
}));

// forces : groupes ouverts le temps d'y conduire depuis un point à regarder (non mémorisé).
const forced = new Set();
const groupOpened = g => forced.has(g.name) || (choiceGroups[g.name] ?? g.state !== "ok");
function toggleGroup(g) {
  choiceGroups[g.name] = !groupOpened(g);
  forced.delete(g.name);
  try { localStorage.setItem("supervision-groups", JSON.stringify(choiceGroups)); } catch { /* idem */ }
  display(last, true);
}

const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
};

function since(iso) {
  const s = (Date.now() - new Date(iso)) / 1000;
  if (s < 90) return "à l'instant";
  if (s < 5400) return `il y a ${Math.round(s / 60)} min`;
  if (s < 172800) return `il y a ${Math.round(s / 3600)} h`;
  return `il y a ${Math.round(s / 86400)} j`;
}

const clock = iso => new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });

function favicon(state) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><circle cx="8" cy="8" r="7" fill="${COLORS[state]}"/></svg>`;
  document.getElementById("favicon").href = "data:image/svg+xml," + encodeURIComponent(svg);
}

// Historique par contrôle, gardé en mémoire : une zone dépliée se redessine aussitôt avec la dernière
// version connue, puis se met à jour en arrière-plan (pas de liste vide qui clignote).
const histories = new Map();

function fillHistory(items, events) {
  items.replaceChildren(...events.slice(0, 10).map(e =>
    el("li", "", `${clock(e.t)} : ${LABELS[e.from] ?? "—"} → ${LABELS[e.to]} (${e.value})`)));
  if (!items.children.length) items.append(el("li", "", "Aucun changement enregistré."));
}

async function loadHistory(key, items) {
  if (histories.has(key)) fillHistory(items, histories.get(key));
  const events = await (await fetch("/api/history?key=" + encodeURIComponent(key))).json();
  if (JSON.stringify(events) === JSON.stringify(histories.get(key))) return;
  histories.set(key, events);
  fillHistory(items, events);
}

// Action d'un contrôle (tâche planifiée Windows déclarée dans la configuration, ex. relancer une
// sauvegarde). Avec « confirmer » : un 1er clic affiche l'avertissement, un 2e dans les 6 s lance.
// « En cours » vient du service, jusqu'à la fin de la tâche ; la pastille est alors recalculée.
// Un résultat peut en avoir plusieurs (c.actions, ex. « Lancer » et « Déverrouiller ») : un bouton chacune.
const actionsOf = c => c.actions || (c.action ? [c.action] : []);
function buttonAction(c, a = c.action) {
  const repos = a.running ? "En cours…" : a.label || "Lancer";
  const b = el("button", "action" + (a.running ? " en-cours" : ""), repos);
  b.type = "button";
  b.disabled = a.running;
  b.title = a.confirm || (a.host ? `Lance « ${a.task} » sur ${a.host}` : `Lance la tâche planifiée « ${a.task} »`);
  b.addEventListener("click", async ev => {
    ev.stopPropagation();
    if (a.confirm && !b.dataset.armed) {
      b.dataset.armed = "1";
      b.classList.add("armed");
      b.textContent = `${a.confirm} Cliquer à nouveau pour lancer.`;
      setTimeout(() => { delete b.dataset.armed; b.classList.remove("armed"); b.textContent = repos; }, 6000);
      return;
    }
    b.disabled = true;
    b.textContent = "Lancement…";
    const r = await fetch("/api/action", { method: "POST", headers: { "Content-Type": "application/json" },
                                           body: JSON.stringify({ task: a.task }) });
    if (!r.ok) {
      b.textContent = "Échec : " + ((await r.json().catch(() => ({}))).error || r.status);
      b.disabled = false;
      return;
    }
    refresh();
  });
  return b;
}

// Parties repliables du détail (fiche matériel, changements d'état) : un choix vaut pour toutes les
// pastilles, mémorisé dans ce navigateur.
let partsCollapsed = {};
try { partsCollapsed = JSON.parse(localStorage.getItem("supervision-parts") || "{}"); } catch { /* stockage indisponible */ }
function part(id, title, ...content) {
  const p = el("details", "part-detail");
  p.open = !partsCollapsed[id];
  p.append(el("summary", "", title), ...content);
  p.addEventListener("toggle", () => {
    partsCollapsed[id] = !p.open;
    try { localStorage.setItem("supervision-parts", JSON.stringify(partsCollapsed)); } catch { /* idem */ }
  });
  return p;
}

function detail(c) {
  const d = el("div", "detail");
  if (c.note) d.append(el("p", "note", c.note));
  if (c.detail) d.append(el("pre", "", c.detail));
  const hardware = runbookHardware(c.key, last);
  if (hardware) d.append(part("hardware", "Matériel et usages", hardware));
  if (actionsOf(c).length) { const p = el("p", "actions"); p.append(...actionsOf(c).map(a => buttonAction(c, a))); d.append(p); }
  d.append(el("p", "discret", `Mesuré le ${clock(c.measured)}${c.duration != null ? ` en ${c.duration} s` : ""}.`));
  if (c.runbook) {
    const p = el("p"), a = el("a", "", "Ouvrir la fiche de procédure");
    a.href = c.runbook;
    p.append(a);
    d.append(p);
  }
  const ol = el("ol");
  d.append(part("history", "Changements d'état", ol));
  loadHistory(c.key, ol);
  return d;
}

// Icônes (Feather, licence MIT) devant les noms : champ « icone » des résultats.
const ICONS = {
  folder: '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>',
  device: TRACES.device,
  trash: '<polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
  drive: TRACES.drive,
  ssd: '<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><line x1="9" y1="1" x2="9" y2="4"/><line x1="15" y1="1" x2="15" y2="4"/><line x1="9" y1="20" x2="9" y2="23"/><line x1="15" y1="20" x2="15" y2="23"/>',
  storage: '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"/><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/>',
  server: '<rect x="2" y="2" width="20" height="8" rx="2"/><rect x="2" y="14" width="20" height="8" rx="2"/><line x1="6" y1="6" x2="6.01" y2="6"/><line x1="6" y1="18" x2="6.01" y2="18"/>',
  ct: TRACES.ct,
  vm: '<rect x="2" y="3" width="20" height="14" rx="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/>',
  alert: '<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
  package: '<line x1="16.5" y1="9.4" x2="7.5" y2="4.21"/><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/>',
  backup: '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 12a9 3 0 0 0 5 2.69"/><path d="M21 9.3V5"/><path d="M3 5v14a9 3 0 0 0 6.47 2.88"/><path d="M12 12v4h4"/><path d="M13 20a5 5 0 0 0 9-3 4.5 4.5 0 0 0-4.5-4.5c-1.33 0-2.54.54-3.41 1.41L12 16"/>',
  history: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
  globe: '<circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>',
  share: '<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><line x1="8.59" y1="13.51" x2="15.42" y2="17.49"/><line x1="15.41" y1="6.51" x2="8.59" y2="10.49"/>',
};
// Petits logos (Simple Icons, CC0) : remplis de la couleur de la marque.
const MARKS = {
  duplicati: { c: "#5b8def", d: "M8.571 1.286A1.72 1.72 0 0 0 6.857 3v10.286c0 .634.353 1.183.868 1.48.251.144.538.234.846.234h13.715A1.72 1.72 0 0 0 24 13.286V3a1.72 1.72 0 0 0-1.714-1.714Zm.56 12.087zm3.166 0zm-10.583-.087A1.72 1.72 0 0 0 0 15v6a1.72 1.72 0 0 0 1.714 1.714h8.572a1.715 1.715 0 0 0 1.473-.857c.148-.253.241-.544.241-.857v-4.286H8.571c-.296 0-.582-.042-.857-.114a3.439 3.439 0 0 1-2.571-3.314Zm18 3.428h-6V21H18a1.72 1.72 0 0 0 1.714-1.714z" },
  keepass: { c: "#6CAC4D", d: "M12 0C5.378 0 0 5.378 0 12c0 6.623 5.378 12 12 12 6.623 0 12-5.377 12-12 0-6.622-5.377-12-12-12zm0 .791a11.203 11.203 0 0 1 11.209 11.21A11.202 11.202 0 0 1 12 23.208 11.203 11.203 0 0 1 .791 12 11.203 11.203 0 0 1 12.001.791zm0 1.871a9.356 9.356 0 0 0-1.705.162A1.746 1.746 0 0 0 12 4.95a1.746 1.746 0 0 0 1.706-2.126A9.342 9.342 0 0 0 12 2.662zM7.2 4a9.338 9.338 0 0 0-4.54 8 9.338 9.338 0 0 0 18.677 0 9.338 9.338 0 0 0-4.54-7.998 4.888 4.888 0 0 1-2.701 5.365l-.12 2.066 1.482 1.483-1.483 1.482.989.989-.989.988.12 1.857L12 20.328l-2.096-2.096V9.367A4.89 4.89 0 0 1 7.2 4zm3.4 6.543v6.99h.7v-6.99z" },
  ubuntu: { c: "#E95420", d: "M17.61.455a3.41 3.41 0 0 0-3.41 3.41 3.41 3.41 0 0 0 3.41 3.41 3.41 3.41 0 0 0 3.41-3.41 3.41 3.41 0 0 0-3.41-3.41zM12.92.8C8.923.777 5.137 2.941 3.148 6.451a4.5 4.5 0 0 1 .26-.007 4.92 4.92 0 0 1 2.585.737A8.316 8.316 0 0 1 12.688 3.6 4.944 4.944 0 0 1 13.723.834 11.008 11.008 0 0 0 12.92.8zm9.226 4.994a4.915 4.915 0 0 1-1.918 2.246 8.36 8.36 0 0 1-.273 8.303 4.89 4.89 0 0 1 1.632 2.54 11.156 11.156 0 0 0 .559-13.089zM3.41 7.932A3.41 3.41 0 0 0 0 11.342a3.41 3.41 0 0 0 3.41 3.409 3.41 3.41 0 0 0 3.41-3.41 3.41 3.41 0 0 0-3.41-3.41zm2.027 7.866a4.908 4.908 0 0 1-2.915.358 11.1 11.1 0 0 0 7.991 6.698 11.234 11.234 0 0 0 2.422.249 4.879 4.879 0 0 1-.999-2.85 8.484 8.484 0 0 1-.836-.136 8.304 8.304 0 0 1-5.663-4.32zm11.405.928a3.41 3.41 0 0 0-3.41 3.41 3.41 3.41 0 0 0 3.41 3.41 3.41 3.41 0 0 0 3.41-3.41 3.41 3.41 0 0 0-3.41-3.41z" },
  veeam: { svg: '<rect x="2" y="2" width="20" height="20" rx="5" fill="#00B336"/><path d="M6.5 7l5.5 10.5L17.5 7" fill="none" stroke="#fff" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>' },  // le logo officiel est un logo-texte, illisible en petit
  invoiceninja: { c: "currentColor", d: "M16.247 10.326a1.164 1.164 0 11-2.328 0 1.164 1.164 0 012.328 0zm-6.288 0a1.164 1.164 0 11-2.329 0 1.164 1.164 0 012.329 0zm-.14 13.52c-4.712-.98-8.227-4.257-9.482-8.842-.421-1.537-.421-4.49 0-6.027C1.506 4.709 4.73 1.485 8.997.316c1.538-.421 4.49-.421 6.028 0 4.267 1.169 7.492 4.393 8.66 8.66.24.874.294 1.43.294 3.014 0 1.584-.054 2.14-.293 3.014-1.17 4.271-4.439 7.536-8.661 8.65-1.391.367-3.916.46-5.206.192zm6.64-9.315c-3.047-1.348-4.054-1.737-4.5-1.737-.446 0-1.433.38-4.38 1.684-2.091.926-3.828 1.76-3.86 1.79h16.663zm-9.873-.361c1.621-.729 3.06-1.387 3.196-1.464.258-.145.337-.09-5.285-3.682-.56-.358-1.023-.698-1.025-.65V15.564a790.1 790.1 0 003.114-1.394zm14.078-2.194V8.417c0-.11-1.676.993-3.496 2.12-3 1.854-3.281 2.06-3.004 2.185 1.345.611 6.42 2.862 6.5 2.872zm-8.169.11c.545.125.643.104 1.226-.263.349-.22.655-.419.681-.442.026-.024-.05-.181-.167-.35-.118-.168-.215-.5-.215-.739V9.86l-.569.21c-.726.267-2.28.27-3 .005l-.556-.205.013.452c.007.26-.088.563-.225.715-.232.256-.22.276.45.726.64.432.725.455 1.23.327a2.349 2.349 0 011.132-.002zm-4.23-2.65c-.105-.113-2.97-.954-3.033-.891-.03.03.504.414 1.186.854l1.24.8.34-.344c.186-.188.307-.377.268-.42zm9.76-.373c.473-.306.8-.555.728-.555-.155 0-2.877.804-3.027.894-.057.034.033.229.2.433l.304.37.47-.293c.257-.162.854-.544 1.326-.85zm-1.636-.555c2.11-.59 3.867-1.102 3.904-1.139H3.59c.187.187 7.779 2.195 8.323 2.202.41.005 2.014-.376 4.476-1.063z" },
};
function icon(name) {
  if (MARKS[name]) {
    const m = el("span", "icon mark");
    const g = MARKS[name];
    m.innerHTML = g.svg ? `<svg viewBox="0 0 24 24" aria-hidden="true">${g.svg}</svg>`
      : `<svg viewBox="0 0 24 24" aria-hidden="true" style="fill:${g.c}"><path d="${g.d}"/></svg>`;
    return m;
  }
  const s = el("span", "icon");
  if (ICONS[name]) s.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[name]}</svg>`;
  return s;
}

function largeIcon(name) {
  const s = el("span", "large-icon");
  s.innerHTML = svgLargeIcon(name);
  return s;
}

// Barres de remplissage (champ « jauges ») : couleur selon les seuils, texte dans la barre.
const size = o => o >= 1e12 ? `${(o / 1e12).toFixed(1).replace(".", ",")} To`
  : o >= 1e10 ? `${Math.round(o / 1e9)} Go` : `${(o / 1e9).toFixed(1).replace(".", ",")} Go`;
function gauges(items) {
  const block = el("span", "gauges");
  for (const j of items) {
    const [o, r] = j.thresholds || [101, 101];
    const state = j.neutral ? "neutral" : j.pct >= r ? "critical" : j.pct >= o ? "warning" : "ok";
    const b = el("span", "gauge " + state), filled = el("span", "filled");
    filled.style.width = `${Math.max(0, Math.min(100, j.pct))}%`;
    const text = j.text || `${Math.round(j.pct)} %${j.total ? ` de ${size(j.total)}` : ""}`;
    b.append(filled, el("span", "text", (j.name ? j.name + " " : "") + text));
    b.title = (j.name ? j.name + " : " : "") + text;
    block.append(b);
  }
  return block;
}

const toggle = key => { openedItems.has(key) ? openedItems.delete(key) : openedItems.add(key); display(last, true); };
const nameCheck = c => c.row ? `${c.row} : ${c.column.toLowerCase()}` : c.title;

// Une ligne : pastille, nom, résumé ; un clic déplie le détail. contexte : groupe (bloc « À traiter »).
// Carte d'un point à regarder : un clic ouvre son groupe, fait défiler jusqu'à la pastille et la
// met en évidence (ainsi que son cadre) quelques secondes.
const kinds = new Map();  // ligne d'invité → "ct" ou "vm"
const NAMES_KINDS = { ct: "Conteneur LXC", vm: "Machine virtuelle" };
function cardProblem(c, group) {
  // Avec une action, la carte contient un bouton : elle ne peut pas en être un elle-même.
  const b = el(c.action ? "div" : "button", "card-issue " + c.state);
  if (c.action) {
    b.setAttribute("role", "button");
    b.tabIndex = 0;
    b.addEventListener("keydown", e => { if (e.target === b && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); goA(c.key, group); } });
  } else b.type = "button";
  b.title = "Voir dans la page";
  const text = el("span", "text-issue");
  const name = el("span", "name-issue");
  const ico = c.icon || kinds.get(c.row);
  if (ico) name.append(icon(ico));
  name.append(nameCheck(c));
  text.append(el("small", "context", group), name, el("span", "value-issue", c.value));
  if (actionsOf(c).length) {
    const buttons = el("span", "actions-issue");
    buttons.append(...actionsOf(c).map(a => buttonAction(c, a)));
    text.append(buttons);
  }
  b.append(el("span", "dot " + c.state), text);
  b.addEventListener("click", () => goA(c.key, group));
  return b;
}

function goA(key, group) {
  if (view === "backups") view = "list";  // les pastilles n'y sont pas : retour à la liste (non mémorisé)
  const inSchema = viewShown() === "schema";
  if (inSchema && frameOf.has(key)) forcedFrames.add(frameOf.get(key));
  else forced.add(group);
  display(last, true);
  const target = [...document.querySelectorAll(inSchema ? "#schema [data-key]" : "#groups [data-key]")].find(e => e.dataset.key === key);
  if (!target) return;
  const frame = target.closest(inSchema ? ".frame, .mini" : ".group");
  target.scrollIntoView({ behavior: "smooth", block: "center" });
  for (const e of [target, frame]) {
    e.classList.remove("highlight");
    void e.offsetWidth;  // relance l'animation si on clique deux fois
    e.classList.add("highlight");
  }
  setTimeout(() => { target.classList.remove("highlight"); frame?.classList.remove("highlight"); }, 2600);
}

// Lignes dont la valeur est passée sous le nom (pas la place à droite) : alignée à gauche. À refaire
// quand la largeur change (rendu, fenêtre, poignées) ; le changement d'alignement ne bouge rien d'autre.
function markRecoveries() {
  for (const b of document.querySelectorAll(".check > button.row")) {
    const t = b.querySelector(".title"), v = b.querySelector(".value");
    // Sur la même ligne, la valeur (calée sur la ligne de base du nom) commence dans la hauteur de sa
    // première ligne ; passée dessous, elle commence après.
    if (!t || !v) continue;
    const cs = getComputedStyle(t), lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.2;
    b.classList.toggle("recovery", v.offsetTop >= t.offsetTop + lh * .8);
  }
}
addEventListener("resize", () => requestAnimationFrame(markRecoveries));

function row(c, context) {
  const li = el("li", "check " + c.state);
  li.dataset.key = c.key;
  const b = el("button", "row " + c.state);
  b.type = "button";
  b.setAttribute("aria-expanded", openedItems.has(c.key));
  const title = el("span", "title");
  if (context) title.append(el("small", "context", context));
  const name = el("span", "name-check");
  if (c.icon) name.append(icon(c.icon));
  name.append(nameCheck(c));
  if (c.link) name.append(externalLink(c.link, c.title));  // ex. le site testé, dans un nouvel onglet
  title.append(name);
  if (c.content && !context) title.append(el("small", "content", c.content));
  const right = el("span", "value");
  // Dans le bloc des points à regarder : toujours le texte ; ailleurs, les barres s'il y en a.
  // Texte et barres (disques physiques) : le texte à droite du nom, les barres dessous, sur toute la
  // largeur après la pastille.
  let below = null;
  if (c.gauges?.length && !context) {
    if (c.with_value) {
      right.textContent = c.value;
      below = el("span", "gauges-below");
      below.append(gauges(c.gauges));
    } else right.append(gauges(c.gauges));
  } else right.textContent = c.value;
  b.append(el("span", "dot " + c.state), title, right);
  if (below) b.append(below);
  b.title = `${LABELS[c.state]} : ${c.value}`;
  b.addEventListener("click", () => toggle(c.key));
  li.append(b);
  if (openedItems.has(c.key)) li.append(detail(c));
  return li;
}

// Résultats d'un groupe qui ont une « ligne » (ex. invités) : une fiche par ligne. En-tête : pastille,
// nom, type (CT/VM), puis une puce par colonne sans barres (« sauvegarde il y a 9 h ») ; dessous, les
// barres des colonnes qui en ont (RAM, disque), côte à côte. Un clic déplie le détail sous la fiche.
function table(checks) {
  const tiers = new Map();
  for (const c of checks) {
    if (!tiers.has(c.row)) tiers.set(c.row, []);
    tiers.get(c.row).push(c);
  }
  const items = el("ul", "runbooks");
  for (const [name, cases] of tiers) {
    const li = el("li", "runbook"), head = el("div", "head");
    const worst = cases.map(c => c.state).sort((a, b) => ORDER.indexOf(b) - ORDER.indexOf(a))[0];
    const kind = cases.find(c => ["ct", "vm"].includes(c.icon))?.icon;
    head.append(el("span", "dot " + worst));
    if (kind) { const i = icon(kind); i.classList.add("kind"); i.title = NAMES_KINDS[kind]; head.append(i); }
    head.append(el("span", "name", name));
    const bullets = el("span", "bullets"), bars = el("div", "bars");
    let opened = null;
    for (const c of cases) {
      const b = el("button", "case " + c.state);
      b.type = "button";
      b.dataset.key = c.key;
      b.title = `${c.column} : ${LABELS[c.state]}, ${c.value}`;
      b.setAttribute("aria-expanded", openedItems.has(c.key));
      b.addEventListener("click", () => toggle(c.key));
      if (c.gauges?.length) { b.append(gauges(c.gauges)); bars.append(b); }
      else { b.append(el("span", "dot " + c.state), el("span", "", c.value.toLowerCase().includes(c.column.toLowerCase()) ? c.value : `${c.column.toLowerCase()} ${c.value}`)); bullets.append(b); }
      if (openedItems.has(c.key)) opened = c;
    }
    head.append(bullets);
    li.append(head);
    if (bars.children.length) li.append(bars);
    if (opened) li.append(el("strong", "title-detail", nameCheck(opened)), detail(opened));
    items.append(li);
  }
  return items;
}

const ORDER = ["ok", "unknown", "warning", "critical"];

function summary(g) {
  const n = { ok: 0, unknown: 0, warning: 0, critical: 0 };
  g.checks.forEach(c => { n[c.state]++; });
  const chunks = [];
  if (n.critical) chunks.push(`${n.critical} à traiter`);
  if (n.warning) chunks.push(`${n.warning} à surveiller`);
  if (n.unknown) chunks.push(`${n.unknown} unknown${n.unknown > 1 ? "s" : ""}`);
  chunks.push(`${n.ok} OK`);
  return chunks.join(" · ");
}

let last = null;
let lastFingerprint = null;

// Thème : choix de ce navigateur (bouton ◐, gardé dans localStorage) ; « auto » (par défaut) suit le thème de l'appareil.
const THEMES = { auto: ["◐", "Thème automatique (celui de l'appareil)"], light: ["☀", "Thème clair"],
                 dark: ["☾", "Thème sombre"] };
function themeChosen() { try { return localStorage.getItem("statusdots.theme"); } catch { return null; } }
function applyTheme() {
  const t = THEMES[themeChosen()] ? themeChosen() : "auto";
  if (t === "auto") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = t;
  const b = document.getElementById("theme");
  if (b) { b.textContent = THEMES[t][0]; b.title = THEMES[t][1] + " : cliquer pour changer (ce navigateur seulement)"; }
}
document.getElementById("theme")?.addEventListener("click", () => {
  const order = Object.keys(THEMES);
  const current = THEMES[themeChosen()] ? themeChosen() : "auto";
  try { localStorage.setItem("statusdots.theme", order[(order.indexOf(current) + 1) % order.length]); } catch { /* navigation privée */ }
  applyTheme();
});

// Liens vers un service local (127.0.0.1, localhost : page Nouvel onglet et tableau de bord du PC) : ils ne mènent
// quelque part que sur l'appareil qui fait tourner ce service. Vus d'ailleurs (téléphone, autre PC), on vérifie
// qu'ils répondent (1,5 s au plus) et on les masque sinon. Réponse opaque (no-cors) : seule la joignabilité compte.
const LOCAL = new Set(["127.0.0.1", "localhost", "[::1]"]);
function hideLinksLocalUnreachable(nav) {
  if (LOCAL.has(location.hostname)) return;
  for (const a of nav.querySelectorAll("a")) {
    let url;
    try { url = new URL(a.href); } catch { continue; }
    if (!LOCAL.has(url.hostname)) continue;
    a.hidden = true;                                   // visible seulement une fois la réponse obtenue
    fetch(url.origin + "/", { mode: "no-cors", cache: "no-store", signal: AbortSignal.timeout(1500) })
      .then(() => { a.hidden = false; }).catch(() => { /* service absent sur cet appareil : lien masqué */ });
  }
}

// force : redessiner même si rien n'a changé (dépliage d'une zone).
function display(state, force = false) {
  last = state;
  if ((drag || resize || dragNode || dragGroup) && !force) return;  // glisser-déposer en cours (schema.js, vue Liste) : ne pas redessiner sous la souris
  // Rien de changé (hors heure d'actualisation) : on ne touche pas à la page, donc pas de clignotement.
  const fingerprint = JSON.stringify([state.groups, [...openedItems]]);
  document.getElementById("global-subtitle").textContent = `${state.host} · actualisé ${clock(state.updated)}`;
  const page = state.page || {};
  document.getElementById("page-title").textContent = page.title || "Supervision";
  document.getElementById("page-description").textContent = page.description || "";
  // Onglets vers les autres tableaux de bord (PC, serveur) ; celui de cette page en surbrillance.
  const nav = document.getElementById("pages");
  if (!nav.children.length && page.home) {  // ← : retour à la page Nouvel onglet, même fenêtre
    const a = el("a", "home", "←");
    a.href = page.home;
    a.title = "Revenir à la page Nouvel onglet";
    nav.append(a);
  }
  if (nav.children.length < 2 && (page.pages || []).length > 1) {
    nav.append(...page.pages.map(p => {
      const a = el("a", new URL(p.url).host === location.host ? "current" : "", p.name);
      a.href = p.url;
      return a;
    }));
    hideLinksLocalUnreachable(nav);
  }
  if (!force && fingerprint === lastFingerprint) {
    document.querySelectorAll(".check .age[data-measured]").forEach(s => { s.textContent = since(s.dataset.measured); });
    return;
  }
  lastFingerprint = fingerprint;
  applyTheme();
  // Un compteur par gravité (rouge : à traiter, orange : à surveiller) plutôt qu'un total.
  const all = state.groups.flatMap(g => g.checks);
  const counts = [["critical", "à traiter"], ["warning", "à surveiller"]]
    .map(([e, label]) => [e, all.filter(c => c.state === e).length, label]).filter(([, n]) => n);
  document.getElementById("global-dot").className = "dot large " + state.global;
  const title = document.getElementById("global-title");
  if (counts.length) title.replaceChildren(...counts.map(([e, n, label]) => el("span", "counter " + e, `${n} ${label}`)));
  else title.textContent = LABELS[state.global];
  const summaryTitle = counts.map(([, n, label]) => `${n} ${label}`).join(", ") || LABELS[state.global];
  document.title = `${summaryTitle} · ${(state.page || {}).title || "Supervision"}`;
  favicon(state.global);

  // En tête : tout ce qui n'est pas vert, du plus grave au moins grave.
  kinds.clear();
  state.groups.flatMap(g => g.checks).forEach(c => { if (c.row && ["ct", "vm"].includes(c.icon)) kinds.set(c.row, c.icon); });
  const problems = state.groups.flatMap(g => g.checks.filter(c => c.state !== "ok").map(c => [c, g.name]))
    .sort((a, b) => ORDER.indexOf(b[0].state) - ORDER.indexOf(a[0].state));
  const block = document.getElementById("to-handle");
  block.hidden = !problems.length;
  block.querySelector(".cards-issue").replaceChildren(...problems.map(([c, g]) => cardProblem(c, g)));

  requestAnimationFrame(markRecoveries);
  const v = viewShown();
  document.querySelectorAll(".views button").forEach(b => b.classList.toggle("chosen", b.dataset.view === v));
  document.getElementById("columns").hidden = v !== "list";
  document.getElementById("schema").hidden = v !== "schema";
  document.getElementById("backups").hidden = v !== "backups";
  if (v === "schema") { buildSchema(state); return; }
  if (v === "backups") { buildBackups(state); return; }

  const model = document.getElementById("model-group");
  const sections = new Map(state.groups.map(g => {
    const s = model.content.firstElementChild.cloneNode(true), opened = groupOpened(g);
    s.dataset.name = g.name;
    const h2 = s.querySelector("h2");
    h2.draggable = true;
    h2.title = "Glisser pour déplacer ce cadre";
    h2.addEventListener("dragstart", e => {
      dragGroup = g.name;
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", g.name);
      requestAnimationFrame(() => s.classList.add("moved"));
    });
    h2.addEventListener("dragend", () => { dragGroup = null; display(last, true); });
    const b = s.querySelector("button.header-group");
    b.setAttribute("aria-expanded", opened);
    b.querySelector(".large-icon").replaceWith(largeIcon(g.icon));
    s.classList.toggle("with-icon", !!LARGE[g.icon]);
    b.querySelector(".dot").className = "dot " + g.state;
    b.querySelector(".name").textContent = g.name;
    b.querySelector(".summary").textContent = summary(g);
    b.addEventListener("click", () => toggleGroup(g));
    s.classList.toggle("collapsed", !opened);
    if (opened) {
      // Un sous-titre par bloc (dans l'ordre d'apparition) ; dans chaque bloc, tableau puis lignes.
      const ul = s.querySelector("ul");
      ul.remove();
      for (const block of [...new Set(g.checks.map(c => c.block || ""))]) {
        const members = g.checks.filter(c => (c.block || "") === block);
        if (block) s.append(el("h3", "block", block));
        const inTable = members.filter(c => c.row), only = members.filter(c => !c.row);
        if (inTable.length) s.append(table(inTable));
        if (only.length) { const items = el("ul"); items.append(...only.map(c => row(c))); s.append(items); }
      }
    }
    return [g.name, s];
  }));
  document.getElementById("groups").replaceChildren(...columnsItems(state.groups).map((names, i) => {
    const col = el("div", "column-items");
    col.dataset.i = i;
    col.append(...names.map(n => sections.get(n)));
    return col;
  }));
}

// Vue Liste : colonnes fixes. Chaque cadre garde sa colonne et sa place, choisies en le glissant par son
// titre et mémorisées dans ce navigateur pour chaque nombre de colonnes (selon la largeur de la fenêtre) :
// déplier ou replier un cadre ne déplace pas les autres. Cadre nouveau : dans la colonne la moins chargée.
const COLUMN_WIDTH = 400, GAP_COLUMNS = 16;
let availableItems = {};
try { availableItems = JSON.parse(localStorage.getItem("supervision-items") || "{}"); } catch { /* stockage indisponible */ }
let dragGroup = null;  // cadre en cours de déplacement : pas de rafraîchissement automatique
const numColumns = () => Math.max(1, Math.floor((document.getElementById("columns").clientWidth + GAP_COLUMNS) / (COLUMN_WIDTH + GAP_COLUMNS)));
const saveItems = () => { try { localStorage.setItem("supervision-items", JSON.stringify(availableItems)); } catch { /* idem */ } };

function columnsItems(groups) {
  const n = numColumns(), names = groups.map(g => g.name);
  // Charge d'un cadre : à peu près son nombre de lignes s'il est déplié, une s'il est replié.
  const weight = name => { const g = groups.find(x => x.name === name); return groupOpened(g) ? 3 + g.checks.length : 1.5; };
  const cols = Array.from({ length: n }, (_, i) => (availableItems[n]?.[i] || []).filter(name => names.includes(name)));
  for (const name of names)
    if (!cols.some(c => c.includes(name))) {
      const loaded = cols.map(c => c.reduce((s, x) => s + weight(x), 0));
      cols[loaded.indexOf(Math.min(...loaded))].push(name);
    }
  availableItems[n] = cols;
  saveItems();
  columnsShown = n;
  return cols;
}

// Repère du glisser-déposer : un trait à l'endroit où le cadre va être posé.
const markerItems = el("div", "marker-items");
const zoneGroups = document.getElementById("groups");
zoneGroups.addEventListener("dragover", e => {
  const col = dragGroup && e.target.closest(".column-items");
  if (!col) return;
  e.preventDefault();
  const before = [...col.querySelectorAll(":scope > .group")]
    .find(s => { const r = s.getBoundingClientRect(); return e.clientY < r.top + r.height / 2; });
  col.insertBefore(markerItems, before || null);
});
zoneGroups.addEventListener("drop", e => {
  const col = markerItems.parentElement;
  if (!dragGroup || !col) return;
  e.preventDefault();
  const n = numColumns(), cols = availableItems[n].map(c => c.filter(x => x !== dragGroup));
  cols[+col.dataset.i] = [...col.children]
    .filter(x => x === markerItems || (x.classList.contains("group") && x.dataset.name !== dragGroup))
    .map(x => x === markerItems ? dragGroup : x.dataset.name);
  availableItems[n] = cols;
  saveItems();
  markerItems.remove();
});
document.getElementById("layout-default").addEventListener("click", () => {
  delete availableItems[numColumns()];
  saveItems();
  display(last, true);
});
// Fenêtre élargie ou rétrécie : redessiner seulement si le nombre de colonnes change.
let columnsShown = 0;
addEventListener("resize", () => {
  if (view !== "list" || !last || numColumns() === columnsShown) return;
  display(last, true);
});

// etat : celui poussé par le flux (flux.js) ; absent, il est lu ; null : service injoignable.
async function refresh(state) {
  try {
    const e = state === undefined ? await (await fetch("/api/state")).json() : state;
    if (!e) throw new Error("service injoignable");
    display(e);
    const h = await (await fetch("/api/history")).json();
    const items = document.getElementById("history");
    if (items.dataset.fingerprint !== JSON.stringify(h.slice(0, 15))) {
      items.dataset.fingerprint = JSON.stringify(h.slice(0, 15));
      items.replaceChildren(...h.slice(0, 15).map(e =>
        el("li", "", `${clock(e.t)} · ${e.title} : ${LABELS[e.from] ?? "—"} → ${LABELS[e.to]}`)));
    }
  } catch {
    // Service arrêté : le dire clairement plutôt que de laisser un vieil état affiché.
    document.getElementById("global-dot").className = "dot large critical";
    document.getElementById("global-title").textContent = "Service de supervision injoignable";
    favicon("critical");
  }
}

// Relance : on attend que tous les contrôles aient une mesure postérieure au clic (60 s au plus), en réaffichant
// au fur et à mesure. Une source indisponible (note, ex. WSL arrêté) garde sa mesure ancienne : on ne l'attend pas.
async function rerunChecks() {
  const start = Date.now();
  await fetch("/api/rerun", { method: "POST" });
  while (Date.now() - start < 60000) {
    await new Promise(ok => setTimeout(ok, 1500));
    if (!Events.opened) await refresh();    // avec le flux, les résultats arrivent seuls (dernier à jour)
    const checks = last ? last.groups.flatMap(g => g.checks) : [];
    if (checks.length && checks.every(c => c.note || new Date(c.measured) >= start - 1000)) break;
  }
}
document.getElementById("rerun").addEventListener("click", async e => {
  const button = e.currentTarget;
  button.disabled = true;
  button.textContent = "Contrôles en cours…";
  await rerunChecks();
  button.disabled = false;
  button.textContent = "Relancer les contrôles";
});

// État poussé par le service à la connexion puis à chaque changement (flux.js), au lieu d'une lecture toutes les 15 s.
refresh();
Events.subscribe("state", e => refresh(e), "/api/state");
