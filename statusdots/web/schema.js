"use strict";
// Vue « Schéma » : les machines (schema.toml, reçu dans etat.page.schema) rangées par rangs, reliées par
// des traits ; dans chaque machine, des mini-blocs avec leur pastille. Un mini-bloc replié montre
// l'essentiel (toutes ses pastilles s'il en a peu, sinon celles qui ne sont pas vertes et le nombre de
// vertes) ; un clic sur son en-tête le déplie (plus large, avec tout le détail), et la page s'en
// souvient. Option externe = true : le détail va dans un cadre sous la machine, relié par une flèche. Utilise les fonctions de app.js (el, ligne, icone, grandeIcone…),
// appelées seulement après le chargement des deux fichiers.

const MAX_INSIDE = 6;
let choiceFrames = {};
try { choiceFrames = JSON.parse(localStorage.getItem("supervision-frames") || "{}"); } catch { /* stockage indisponible */ }
// Ordre des mini-blocs choisi par glisser-déposer, par grille (machine, ou machine#zone d'invités).
let orders = {};
try { orders = JSON.parse(localStorage.getItem("supervision-order") || "{}"); } catch { /* stockage indisponible */ }
const sort = (grid, minis) => {
  const o = orders[grid] || [];
  const rank = m => { const i = o.indexOf(m.name); return i < 0 ? o.length + minis.indexOf(m) : i; };
  return [...minis].sort((a, b) => rank(a) - rank(b));
};
// Tailles choisies à la souris (poignée) ou par la roue d'une zone : { id du mini-bloc | "zone:<grille>" :
// { l, h } } ; elles priment sur largeur / hauteur de schema.toml.
let sizes = {};
try { sizes = JSON.parse(localStorage.getItem("supervision-sizes") || "{}"); } catch { /* stockage indisponible */ }
const save = () => {
  try {
    localStorage.setItem("supervision-sizes", JSON.stringify(sizes));
    localStorage.setItem("supervision-order", JSON.stringify(orders));
  } catch { /* idem */ }
};
let resize = false;  // poignée tirée : pas de rafraîchissement automatique
// Disposition des machines choisie à la souris : [[ids de la rangée 1], [rangée 2], …] ; sinon schema.toml.
let layout = null;
try { layout = JSON.parse(localStorage.getItem("supervision-layout") || "null"); } catch { /* idem */ }
let dragNode = null;  // machine en cours de déplacement
// Largeur d'une machine choisie à la poignée de son bord droit : { id : % de la largeur de sa rangée (ou
// de son côté, autour d'une machine centrée) } ; sinon partage automatique selon le nombre de blocs.
let widthsNodes = {};
try { widthsNodes = JSON.parse(localStorage.getItem("supervision-widths") || "{}"); } catch { /* idem */ }
// Machine à un seul bloc : bloc mis sous l'en-tête plutôt qu'à côté ({ id: true }), et, à côté, part de
// la largeur prise par l'en-tête ({ id: % }) ; sinon l'en-tête prend la place de son texte.
let blocksBelow = {}, shares = {};
try {
  blocksBelow = JSON.parse(localStorage.getItem("supervision-below") || "{}");
  shares = JSON.parse(localStorage.getItem("supervision-shares") || "{}");
} catch { /* idem */ }
const saveNodes = () => {
  try {
    localStorage.setItem("supervision-below", JSON.stringify(blocksBelow));
    localStorage.setItem("supervision-shares", JSON.stringify(shares));
  } catch { /* idem */ }
};

// Bouton de l'en-tête : bloc à côté (⇨) ou en dessous (⇩) de l'en-tête.
function buttonBelow(id, online) {
  const b = el("button", "button-below", online ? "⇩" : "⇨");
  b.type = "button";
  b.title = online ? "Mettre le bloc sous l'en-tête" : "Mettre le bloc à côté de l'en-tête";
  b.addEventListener("click", ev => {
    ev.stopPropagation();
    if (online) blocksBelow[id] = true; else delete blocksBelow[id];
    saveNodes();
    display(last, true);
  });
  return b;
}

// Poignée entre l'en-tête et le bloc d'une machine en ligne : part de l'en-tête, en % de la machine.
// Double-clic : automatique.
function handleShare(card, head, id) {
  const p = el("span", "handle-share");
  p.title = "Tirer pour partager la largeur entre l'en-tête et le bloc (double-clic : automatique)";
  p.addEventListener("dblclick", ev => {
    ev.stopPropagation();
    delete shares[id];
    saveNodes();
    display(last, true);
  });
  p.addEventListener("pointerdown", ev => {
    ev.preventDefault();
    ev.stopPropagation();
    const r = card.getBoundingClientRect();
    resize = true;
    p.setPointerCapture(ev.pointerId);
    let pct = null;
    const move = e => {
      pct = Math.round(Math.max(15, Math.min(80, (e.clientX - r.left) / r.width * 100)));
      head.style.flex = `0 0 ${pct}%`;
    };
    const finish = () => {
      p.removeEventListener("pointermove", move);
      resize = false;
      if (pct) { shares[id] = pct; saveNodes(); }
      display(last, true);
    };
    p.addEventListener("pointermove", move);
    p.addEventListener("pointerup", finish, { once: true });
    p.addEventListener("pointercancel", finish, { once: true });
  });
  return p;
}

// Rangées de machines : la disposition mémorisée (les machines nouvelles dans le fichier vont à leur rang
// d'origine), sinon les rangs de schema.toml.
function tiers(nodes) {
  const byRank = [...new Set(nodes.map(n => n.rank || 1))].sort((a, b) => a - b)
    .map(r => nodes.filter(n => (n.rank || 1) === r));
  if (!layout) return byRank;
  const rows = layout.map(ids => ids.map(id => nodes.find(n => n.id === id)).filter(Boolean));
  for (const n of nodes)
    if (!rows.some(l => l.includes(n))) {
      const i = Math.min((n.rank || 1) - 1, rows.length);
      if (!rows[i]) rows[i] = [];
      rows[i].push(n);
    }
  return rows.filter(l => l.length);
}
const forcedFrames = new Set();  // cadres ouverts le temps d'y conduire depuis un point à regarder
const frameOf = new Map();        // clé d'une pastille → id du cadre qui la montre (pour allerA)

const worstState = items => items.map(c => c.state).sort((a, b) => ORDER.indexOf(b) - ORDER.indexOf(a))[0] || "unknown";
const frameOpened = (id, state) => forcedFrames.has(id) || (choiceFrames[id] ?? state !== "ok");

function toggleFrame(id, state) {
  choiceFrames[id] = !frameOpened(id, state);
  forcedFrames.delete(id);
  try { localStorage.setItem("supervision-frames", JSON.stringify(choiceFrames)); } catch { /* idem */ }
  display(last, true);
}

// Répartit les pastilles dans les noeuds : d'abord les rattachements aux invités, puis les blocs dans
// l'ordre du fichier ; le reste va dans « Autres ».
function restart(state, schema) {
  const all = state.groups.flatMap(g => g.checks.map(c => ({ c, g: g.name })));
  const taken = new Set();
  const matches = (selection, x) => (!selection.group || x.g === selection.group) && (!selection.block || (x.c.block || "") === selection.block)
    && (!selection.title || x.c.title === selection.title);
  // copie = true : le bloc montre aussi des pastilles déjà placées ailleurs, sans les retirer de leur place
  // (ex. sauvegarde d'un site : avec le conteneur qui la fait, et dans la bulle du site qu'elle protège).
  const take = selection => all.filter(x => (selection.copy || !taken.has(x.c.key)) && matches(selection, x))
    .map(x => { if (!selection.copy) taken.add(x.c.key); return x.c; });

  const nodes = (schema.node || []).map(n => ({ ...n, attached: new Map(), minis: [] }));
  for (const n of nodes)
    for (const r of n.attach || []) {
      if (!n.attached.has(r.guest)) n.attached.set(r.guest, []);
      const items = take(r);
      if (items.length) n.attached.get(r.guest).push({ name: r.group || r.title, items });
    }
  for (const n of nodes)
    for (const b of n.blocks || []) {
      const items = take(b);
      if (!b.guests) {
        if (items.length) n.minis.push({ name: b.name, icon: b.icon, items, max: b.max_inside ?? MAX_INSIDE, external: b.external,
                                         width: b.width, height: b.height, link: b.link });
        continue;
      }
      // Un mini-bloc par invité : ses fiches (état, sauvegarde, service) et ce qui lui est rattaché.
      const byGuest = new Map();
      for (const c of items) {
        if (!byGuest.has(c.row)) byGuest.set(c.row, []);
        byGuest.get(c.row).push(c);
      }
      for (const [name, own] of byGuest) {
        const kind = own.find(c => ["ct", "vm"].includes(c.icon))?.icon;
        n.minis.push({ name, icon: kind, guest: true, zone: b.zone || b.name, zoneIcon: b.icon, items: own,
                       attached: n.attached.get(name) || [],
                       max: b.max_inside ?? MAX_INSIDE, external: b.external, width: b.width, height: b.height,
                       link: n.links_guests?.[name] });
      }
    }
  const remaining = all.filter(x => !taken.has(x.c.key)).map(x => x.c);
  return { nodes: nodes.filter(n => n.minis.length || !(n.blocks || []).length), remaining };
}

function frame(id, title, ico, items, withGuests) {
  const state = worstState(items), opened = frameOpened(id, state);
  const s = el("section", "frame " + state);
  s.dataset.frame = id;
  const b = el("button", "header-frame");
  b.type = "button";
  b.setAttribute("aria-expanded", opened);
  const name = el("span", "name-frame");
  if (ico) name.append(icon(ico));
  name.append(title);
  b.append(el("span", "dot " + state), name, el("span", "summary", summary({ checks: items })),
           el("span", "chevron", opened ? "▾" : "▸"));
  b.addEventListener("click", () => toggleFrame(id, state));
  s.append(b);
  items.forEach(c => frameOf.set(c.key, id));
  if (opened) {
    const inRunbooks = withGuests ? items.filter(c => c.row) : [], only = items.filter(c => !inRunbooks.includes(c));
    if (inRunbooks.length) s.append(table(inRunbooks));
    if (only.length) { const ul = el("ul"); ul.append(...only.map(c => row(c))); s.append(ul); }
  }
  return s;
}

// Icône « lien externe » : ouvre l'interface d'administration dans un nouvel onglet.
function externalLink(url, name) {
  const a = el("a", "external-link");
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener";
  a.title = `Ouvrir ${name} (${url})`;
  a.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>';
  a.addEventListener("click", e => e.stopPropagation());  // ne replie pas le bloc
  return a;
}

const allOf = m => [...m.items, ...(m.attached || []).flatMap(r => r.items)];

// Bouton d'action d'une pastille (ex. « Lancer la sauvegarde maintenant ») dans un mini-bloc : le même que
// dans la vue Liste (boutonAction, app.js). Le mini-bloc se glisse à la souris : le bouton ne doit pas
// démarrer de glisser-déposer ni replier le bloc.
function buttonSchema(c) {
  const b = buttonAction(c);
  b.classList.add("action-mini");
  b.draggable = false;
  // Le glisser-déposer part du mini-bloc entier : on le suspend tant que la souris est sur le bouton.
  b.addEventListener("pointerenter", () => { const m = b.closest(".mini"); if (m) m.draggable = false; });
  b.addEventListener("pointerleave", () => { const m = b.closest(".mini"); if (m) m.draggable = true; });
  b.addEventListener("pointerdown", ev => ev.stopPropagation());
  const p = el("div", "actions-mini");
  p.append(b);
  return p;
}

// Lignes d'un mini-bloc ; dans un invité, « 105 supervision : état » devient « État ».
function rowsMini(m, items) {
  const ul = el("ul", "compact");
  ul.append(...items.map(c => {
    const li = row(c);
    if (c.row && c.row === m.name) li.querySelector(".name-check").lastChild.textContent = c.column;
    if (c.action) li.append(buttonSchema(c));
    return li;
  }));
  return ul;
}

// Mini-bloc dans une machine : pastille, icône, nom, puis ses pastilles (repliées : l'essentiel).
function mini(n, m, frames) {
  const everything = allOf(m), state = worstState(everything), id = `${n.id}/${m.name}`;
  const d = el("div", "mini " + state);
  d.dataset.mini = id;
  d.dataset.name = m.name;
  d.draggable = true;
  // Taille dans la grille de la machine, en colonnes et rangées : choix à la souris, sinon celui de la
  // zone (invités), sinon schema.toml.
  const grid = m.zone ? `${n.id}#${m.zone}` : n.id;
  const t = sizes[id] || (m.zone && sizes[`zone:${grid}`]) || {};
  const width = t.l || m.width || 1, height = t.h || m.height || 1;
  if (width > 1) d.style.gridColumn = `span ${width}`;
  d.dataset.span = width;
  if (height > 1) d.style.gridRow = `span ${height}`;
  if (t.l || t.h || m.width || m.height) d.dataset.size = "chosen";
  d.append(handle(d, id, width, height));
  const head = el("div", "head-mini");
  head.append(el("span", "dot " + state));
  if (m.icon) head.append(icon(m.icon));
  head.append(el("span", "name-mini", m.name));
  if (m.link) head.append(externalLink(m.link, m.name));
  d.append(head);
  if (everything.length === 1 && !m.guest) {  // une seule pastille : sa valeur sous le nom
    const c = everything[0], v = el("div", "value-mini " + c.state);
    if (c.gauges?.length) v.append(gauges(c.gauges)); else v.textContent = c.value;
    d.dataset.key = c.key;
    d.title = `${c.title} : ${c.value}`;
    d.append(v);
    if (c.action) d.append(buttonSchema(c));
    return d;
  }
  if (m.external) return miniExternal(n, m, d, everything, frames);

  // Repliable si le détail est long (trop de pastilles, ou un contenu de disque à montrer).
  const detailed = everything.some(c => c.content);
  const collapsible = everything.length > m.max || detailed || (m.attached || []).some(r => r.items.length > 2);
  const opened = collapsible && frameOpened(id, "ok");
  everything.forEach(c => frameOf.set(c.key, id));
  d.classList.toggle("expanded", opened);
  // Déplié sans taille choisie : 2 colonnes ; avec une taille choisie (poignée, roue, fichier), on la garde.
  if (opened && !d.style.gridColumn && !d.dataset.size) { d.style.gridColumn = "span 2"; d.dataset.span = 2; }
  d.classList.toggle("collapsible", collapsible);
  if (collapsible) {
    head.classList.add("clickable");
    head.title = opened ? "Replier" : "Déplier";
    head.append(el("span", "chevron", opened ? "▾" : "▸"));
    head.addEventListener("click", () => toggleFrame(id, "ok"));
  }
  const essential = items => (opened || items.length <= m.max ? items : items.filter(c => c.state !== "ok"));
  const own = m.guest ? m.items : essential(m.items);
  if (own.length) d.append(rowsMini(m, own));
  let caches = m.guest ? 0 : m.items.length - own.length;
  for (const r of m.attached || []) {
    const seen = opened || r.items.length <= 2 ? r.items : r.items.filter(c => c.state !== "ok");
    d.append(el("div", "sub-mini", `${r.name} · ${summary({ checks: r.items })}`));
    if (seen.length) d.append(rowsMini(m, seen));
    caches += r.items.length - seen.length;
  }
  if (caches) {
    const more = el("button", "to-frame", `+ ${caches} OK ▸`);
    more.type = "button";
    more.title = "Déplier";
    more.addEventListener("click", () => toggleFrame(id, "ok"));
    d.append(more);
  }
  return d;
}

// Option externe : un résumé dans la machine, le détail dans un cadre dessous (flèche). Un clic sur
// le mini-bloc amène le cadre à l'écran ; « ↑ » dans le cadre ramène au mini-bloc.
function miniExternal(n, m, d, everything, frames) {
  const inside = everything.length <= m.max ? everything : m.guest ? m.items : [];
  const outside = everything.filter(c => !inside.includes(c));
  if (inside.length) d.append(rowsMini(m, inside));
  if (!outside.length) return d;
  const id = `${n.id}/${m.name}`;
  d.dataset.to = id;
  d.classList.add("with-frame");
  const go = () => {
    forcedFrames.add(id);
    display(last, true);
    highlight(document.querySelector(`.frame[data-frame="${CSS.escape(id)}"]`));
  };
  const link = el("button", "to-frame", `${summary({ checks: outside })} ↓`);
  link.type = "button";
  link.title = "Voir le détail";
  link.addEventListener("click", go);
  d.querySelector(".head-mini").classList.add("clickable");
  d.querySelector(".head-mini").addEventListener("click", go);
  d.append(link);
  const c = frame(id, `${m.name}${m.guest ? "" : ` · ${n.name}`}`, m.icon, outside, false);
  const recovery = el("button", "recovery-mini", "↑");
  recovery.type = "button";
  recovery.title = "Revenir au bloc dans la machine";
  recovery.addEventListener("click", () => highlight(document.querySelector(`.mini[data-to="${CSS.escape(id)}"]`)));
  c.querySelector(".header-frame").after(recovery);
  frames.push(c);
  return d;
}

function highlight(e) {
  if (!e) return;
  e.scrollIntoView({ behavior: "smooth", block: "nearest" });
  e.classList.remove("highlight");
  void e.offsetWidth;
  e.classList.add("highlight");
  setTimeout(() => e.classList.remove("highlight"), 2600);
}

function buildSchema(state) {
  const schema = state.page?.schema;
  const zone = document.getElementById("schema");
  frameOf.clear();
  if (!schema) { zone.replaceChildren(el("p", "discret", "Pas de schéma (schema.toml absent).")); return; }
  const { nodes, remaining } = restart(state, schema);
  const rows = tiers(nodes);
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.classList.add("links");
  const content = [svg];
  rows.forEach((ofRank, number) => {
    content.push(repoRank(number));
    const rank = el("div", "rank");
    const center = ofRank.findIndex(n => n.center);
    const sides = center < 0 ? null : [el("div", "side left"), el("div", "side right")];
    for (const n of ofRank) {
      const col = el("div", "column-node"), frames = [];
      const card = el("section", "node " + worstState(n.minis.flatMap(m => allOf(m))));
      card.dataset.node = n.id;
      if (!n.minis.length) card.classList.add("simple");
      const head = el("div", "head-node"), titles = el("div", "titles-node");
      head.draggable = true;
      head.title = "Glisser pour déplacer la machine";
      titles.append(el("strong", "", n.name));
      if (n.subtitle) titles.append(el("small", "discret", n.subtitle));
      head.append(largeIcon(n.icon), titles);
      if (n.link) head.append(externalLink(n.link, n.name));
      // Machine à un seul bloc (box, Internet) : en-tête et bloc côte à côte (large et bas), sauf
      // en_ligne = false (ex. le PC sur la page du serveur, qui n'y a que son signe de vie) ou si on a
      // choisi le bloc en dessous (bouton ⇩ / ⇨ de l'en-tête, mémorisé dans ce navigateur).
      const aBlock = n.minis.length === 1 && n.online !== false;
      const online = aBlock && !blocksBelow[n.id];
      card.classList.toggle("online", online);
      if (aBlock) head.append(buttonBelow(n.id, online));
      if (n.minis.length) head.prepend(el("span", "dot " + worstState(n.minis.flatMap(m => allOf(m)))));
      card.append(head);
      if (n.minis.length) {
        // Mini-blocs de la machine, puis une sous-zone encadrée par groupe d'invités (conteneurs et VM).
        const own = n.minis.filter(m => !m.zone);
        if (own.length) {
          const minis = el("div", "minis");
          minis.dataset.grid = n.id;
          minis.append(...sort(n.id, own).map(m => mini(n, m, frames)));
          // En ligne : poignée entre l'en-tête et le bloc, pour régler leur partage de la largeur.
          if (online) {
            card.append(handleShare(card, head, n.id));
            if (shares[n.id]) { head.style.flex = `0 0 ${shares[n.id]}%`; head.classList.add("share-chosen"); }
          }
          card.append(minis);
        }
        for (const z of [...new Set(n.minis.filter(m => m.zone).map(m => m.zone))]) {
          const ofZ = n.minis.filter(m => m.zone === z), all = ofZ.flatMap(m => allOf(m));
          const zone = el("section", "zone-guests " + worstState(all)), tz = el("div", "head-zone");
          tz.append(el("span", "dot " + worstState(all)));
          if (ofZ[0].zoneIcon) tz.append(icon(ofZ[0].zoneIcon));
          tz.append(el("span", "name-zone", z), el("span", "summary", summary({ checks: all })),
                    gearZone(`${n.id}#${z}`, ofZ.map(m => `${n.id}/${m.name}`)));
          const minis = el("div", "minis");
          minis.dataset.grid = `${n.id}#${z}`;
          minis.append(...sort(minis.dataset.grid, ofZ).map(m => mini(n, m, frames)));
          zone.append(tz, minis);
          card.append(zone);
        }
      }
      if (n.minis.length > 1) col.style.flexGrow = n.minis.length;
      else col.classList.add("narrow");
      if (card.classList.contains("online")) col.classList.add("large");
      // Largeur choisie : sans plafond (sinon une machine étroite retomberait à sa largeur maximale au relâcher).
      if (widthsNodes[n.id]) { col.style.flex = `0 0 ${widthsNodes[n.id]}%`; col.style.maxWidth = "none"; col.classList.add("width-chosen"); }
      card.append(handleNode(col, n.id));
      col.append(card);
      if (frames.length) { const zc = el("div", "frames"); zc.append(...frames); col.append(zc); }
      const i = ofRank.indexOf(n);
      if (!sides || i === center) rank.append(col);
      else sides[i < center ? 0 : 1].append(col);
    }
    if (sides) {  // [gauche][centre][droite] : le noeud centré tombe au milieu de la page
      rank.classList.add("with-center");
      const middle = rank.firstElementChild;
      rank.replaceChildren(sides[0], middle, sides[1]);
    }
    content.push(rank);
  });
  content.push(repoRank(rows.length));
  if (layout) {
    const reset = el("button", "reset-layout", "Disposition des machines par défaut");
    reset.type = "button";
    reset.addEventListener("click", () => {
      layout = null;
      try { localStorage.removeItem("supervision-layout"); } catch { /* idem */ }
      display(last, true);
    });
    content.push(reset);
  }
  if (remaining.length) {
    const z = el("div", "rank");
    const col = el("div", "column-node");
    col.append(frame("others", "Autres pastilles", "", remaining, true));
    z.append(col);
    content.push(z);
  }
  zone.replaceChildren(...content);
  for (const m of zone.querySelectorAll(".mini[data-to]")) {
    const c = zone.querySelector(`.frame[data-frame="${CSS.escape(m.dataset.to)}"]`);
    if (!c) continue;
    for (const [a, b] of [[m, c], [c, m]]) {
      a.addEventListener("mouseenter", () => { a.classList.add("linked"); b.classList.add("linked"); });
      a.addEventListener("mouseleave", () => { a.classList.remove("linked"); b.classList.remove("linked"); });
    }
  }
  requestAnimationFrame(() => { adjustSpans(zone); placeFrames(zone); draw(schema); });
}

// Un mini-bloc plus large que sa grille (2 colonnes demandées, une seule possible) ferait créer à la
// grille une colonne implicite, étroite, où les blocs suivants s'écrasent : sa largeur est ramenée au
// nombre de colonnes réel, et retrouvée quand la machine s'élargit.
function adjustSpans(root) {
  for (const grid of root.querySelectorAll(".minis")) {
    const large = [...grid.children].filter(d => +d.dataset.span > 1);
    if (!large.length || getComputedStyle(grid).display !== "grid") continue;
    large.forEach(d => { d.style.gridColumn = ""; });
    const columns = getComputedStyle(grid).gridTemplateColumns.split(" ").length;
    large.forEach(d => {
      const l = Math.min(+d.dataset.span, columns);
      d.style.gridColumn = l > 1 ? `span ${l}` : "";
      d.classList.toggle("reduced", l < +d.dataset.span);
      if (l < +d.dataset.span) d.title = `Réduit à ${l} column(s) sur ${d.dataset.span} : machine trop étroite`;
    });
  }
  markRecoveries();
}

// --- Poignée du bord droit d'une machine : sa largeur, en % de la rangée. Double-clic : automatique. ---
function handleNode(col, id) {
  const p = el("span", "handle-node");
  p.title = "Tirer pour régler la largeur de la machine (double-clic : automatique)";
  p.addEventListener("dblclick", ev => {
    ev.stopPropagation();
    delete widthsNodes[id];
    try { localStorage.setItem("supervision-widths", JSON.stringify(widthsNodes)); } catch { /* idem */ }
    display(last, true);
  });
  p.addEventListener("pointerdown", ev => {
    ev.preventDefault();
    ev.stopPropagation();
    const parent = col.parentElement.getBoundingClientRect(), left = col.getBoundingClientRect().left;
    const marker = el("span", "marker-width");
    col.querySelector(".node").append(marker);
    resize = true;
    col.classList.add("resize");
    p.setPointerCapture(ev.pointerId);
    let pct = null;
    const move = e => {
      pct = Math.round(Math.max(15, Math.min(100, (e.clientX - left) / parent.width * 100)));
      col.style.flex = `0 0 ${pct}%`;
      col.style.maxWidth = "none";
      adjustSpans(col);
      const grid = col.querySelector(".minis");
      const n = grid && getComputedStyle(grid).display === "grid" ? getComputedStyle(grid).gridTemplateColumns.split(" ").length : 0;
      marker.textContent = `${pct} %${n ? ` · ${n} column${n > 1 ? "s" : ""}` : ""}`;
    };
    const finish = () => {
      p.removeEventListener("pointermove", move);
      resize = false;
      if (pct) {
        widthsNodes[id] = pct;
        try { localStorage.setItem("supervision-widths", JSON.stringify(widthsNodes)); } catch { /* idem */ }
      }
      display(last, true);
    };
    p.addEventListener("pointermove", move);
    p.addEventListener("pointerup", finish, { once: true });
    p.addEventListener("pointercancel", finish, { once: true });
  });
  return p;
}

// Chaque cadre va dans la colonne de son mini-bloc (mêmes colonnes que la grille des mini-blocs) :
// la flèche descend tout droit. Deux cadres d'une même colonne s'empilent.
function placeFrames(zone) {
  for (const col of zone.querySelectorAll(".column-node")) {
    const frames = col.querySelector(".frames");
    const minis = frames && [...col.querySelectorAll(".minis")].find(g => g.querySelector(".mini[data-to]"));
    if (!minis || !frames) continue;
    const cs = getComputedStyle(minis), widths = cs.gridTemplateColumns.split(" ").map(parseFloat);
    const gap = parseFloat(cs.columnGap) || 0, rm = minis.getBoundingClientRect(), rc = col.getBoundingClientRect();
    Object.assign(frames.style, { gridTemplateColumns: cs.gridTemplateColumns, columnGap: `${gap}px`,
                                  marginLeft: `${rm.left - rc.left}px`, width: `${rm.width}px` });
    const starts = widths.reduce((t, w, i) => (t.push(i ? t[i - 1] + widths[i - 1] + gap : 0), t), []);
    // Colonne de chaque cadre ; il s'étend vers la droite jusqu'au cadre suivant (ou jusqu'au bord).
    const spots = [...frames.children].map(c => {
      const m = minis.querySelector(`.mini[data-to="${CSS.escape(c.dataset.frame)}"]`);
      const x = m ? m.getBoundingClientRect().left - rm.left + 1 : 0;
      return { c, idx: starts.reduce((k, d, i) => (x >= d ? i : k), 0) };
    }).sort((a, b) => a.idx - b.idx);
    spots.forEach((p, k) => {
      const next = spots.slice(k + 1).find(q => q.idx > p.idx)?.idx ?? widths.length;
      p.c.style.gridColumn = `${p.idx + 1} / ${next + 1}`;
    });
  }
}

// Traits entre les machines (en coude) et flèches des cadres vers leur mini-bloc.
function draw(schema) {
  const zone = document.getElementById("schema"), svg = zone.querySelector("svg.links");
  if (!svg || zone.hidden) return;
  const o = zone.getBoundingClientRect();
  svg.setAttribute("viewBox", `0 0 ${zone.scrollWidth} ${zone.scrollHeight}`);
  svg.style.height = `${zone.scrollHeight}px`;
  const box = e => { const r = e.getBoundingClientRect(); return { x: r.left - o.left, y: r.top - o.top, w: r.width, h: r.height }; };
  let lines = `<defs><marker id="tip" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" class="tip"/></marker></defs>`;
  for (const [a, b] of schema.links || []) {
    const ea = zone.querySelector(`[data-node="${a}"]`), eb = zone.querySelector(`[data-node="${b}"]`);
    if (!ea || !eb) continue;
    let A = box(ea), B = box(eb), eh = ea;
    if (A.y > B.y + B.h) { [A, B] = [B, A]; eh = eb; }  // le trait part toujours de la machine du haut
    if (B.y > A.y + A.h) {  // en dessous : coude vertical
      const R = box(eh.closest(".rank")), x1 = A.x + A.w / 2, y1 = A.y + A.h, x2 = B.x + B.w / 2, y2 = B.y;
      // Coude juste au-dessus de la machine du bas : s'il y a une rangée entre les deux, le trait
      // horizontal ne la traverse pas.
      const ym = Math.max(R.y + R.h + 12, y2 - 22);
      // Une machine sur le chemin vertical (rangée intermédiaire) : on la contourne par le côté le plus
      // proche, en passant d'abord juste sous la rangée du haut.
      const others = [...zone.querySelectorAll(".node")].filter(n => n !== ea && n !== eb).map(box);
      const free = (x, ya, yb) => !others.some(o => x > o.x - 10 && x < o.x + o.w + 10 && o.y < yb && o.y + o.h > ya);
      if (free(x1, y1, ym)) lines += `<path class="network" d="M${x1} ${y1}V${ym}H${x2}V${y2}"/>`;
      else {
        const yh = R.y + R.h + 12;
        const xc = others.flatMap(o => [o.x - 20, o.x + o.w + 20]).filter(x => free(x, yh, ym))
          .sort((a, b) => Math.abs(a - x1) - Math.abs(b - x1))[0] ?? x1;
        lines += `<path class="network" d="M${x1} ${y1}V${yh}H${xc}V${ym}H${x2}V${y2}"/>`;
      }
    } else {  // même rang : trait horizontal entre les bords
      const [g, d] = A.x < B.x ? [A, B] : [B, A];
      const y = Math.min(g.y + g.h / 2, d.y + d.h / 2);
      lines += `<path class="network" d="M${g.x + g.w} ${y}H${d.x}"/>`;
    }
  }
  // Coudes décalés d'une flèche à l'autre, sous la machine, pour qu'ils ne se superposent pas.
  const ranksArrows = new Map();
  for (const m of zone.querySelectorAll(".mini[data-to]")) {
    const c = zone.querySelector(`.frame[data-frame="${CSS.escape(m.dataset.to)}"]`);
    if (!c) continue;
    const card = m.closest(".node"), M = box(m), C = box(c), K = box(card);
    const column = `${card.dataset.node}/${Math.round(C.x)}`, i = ranksArrows.get(column) || 0;
    ranksArrows.set(column, i + 1);
    const cls = `to ${c.classList.contains("ok") ? "" : "problem"}`, y2 = K.y + K.h, x2 = M.x + M.w / 2;
    if (i === 0 && x2 > C.x + 8 && x2 < C.x + C.w - 8)
      lines += `<path class="${cls}" d="M${x2} ${C.y}V${y2 + 1}" marker-end="url(#pointe)"/>`;
    else {  // cadre empilé : part de son bord gauche, remonte dans l'écart entre colonnes
      const xs = C.x - 8, yc = C.y + 17, xm = x2 - 8 * i;
      lines += `<path class="${cls}" d="M${C.x} ${yc}H${xs}V${y2 + 10 + 5 * i}H${xm}V${y2 + 1}" marker-end="url(#pointe)"/>`;
    }
  }
  svg.innerHTML = lines;
}
addEventListener("resize", () => {
  if (last?.page?.schema && viewShown() === "schema")
    requestAnimationFrame(() => {
      const zone = document.getElementById("schema");
      adjustSpans(zone);
      placeFrames(zone);
      draw(last.page.schema);
    });
});

// --- Glisser-déposer des mini-blocs (dans leur grille) ; l'ordre est mémorisé dans ce navigateur. ---
let drag = null;
const gridOf = e => e?.closest(".minis");
document.addEventListener("dragstart", ev => {
  const m = ev.target.closest?.(".mini[draggable]");
  if (!m || resize || ev.target.closest?.(".handle")) return;
  drag = m;
  m.classList.add("moved");
  ev.dataTransfer.effectAllowed = "move";
  ev.dataTransfer.setData("text/plain", m.dataset.name);
});
function cleanDrag() {
  document.querySelectorAll(".mini.moved, .mini.target-before, .mini.target-after")
    .forEach(e => e.classList.remove("moved", "target-before", "target-after"));
}
document.addEventListener("dragend", () => { cleanDrag(); drag = null; });
// Position d'insertion : avant ou après la cible selon la moitié survolée (gauche / droite).
const before = (ev, target) => { const r = target.getBoundingClientRect(); return ev.clientX < r.left + r.width / 2; };
document.addEventListener("dragover", ev => {
  const target = ev.target.closest?.(".mini");
  if (!drag || !target || target === drag || gridOf(target) !== gridOf(drag)) return;
  ev.preventDefault();
  document.querySelectorAll(".mini.target-before, .mini.target-after").forEach(e => e.classList.remove("target-before", "target-after"));
  target.classList.add(before(ev, target) ? "target-before" : "target-after");
});
document.addEventListener("drop", ev => {
  const target = ev.target.closest?.(".mini");
  if (!drag || !target || target === drag || gridOf(target) !== gridOf(drag)) return;
  ev.preventDefault();
  const grid = gridOf(target);
  if (before(ev, target)) target.before(drag); else target.after(drag);
  orders[grid.dataset.grid] = [...grid.children].map(e => e.dataset.name);
  try { localStorage.setItem("supervision-order", JSON.stringify(orders)); } catch { /* idem */ }
  cleanDrag();
  drag = null;
  display(last, true);
});

// --- Poignée de redimensionnement (coin bas-droit) : la taille se cale sur la grille pendant le geste.
// Double-clic : taille par défaut. ---
function handle(d, id, width, height) {
  const p = el("span", "handle");
  p.title = "Tirer pour changer la taille (double-clic : taille par défaut)";
  p.addEventListener("dblclick", ev => { ev.stopPropagation(); delete sizes[id]; save(); display(last, true); });
  p.addEventListener("pointerdown", ev => {
    ev.preventDefault();
    ev.stopPropagation();
    const grid = d.closest(".minis"), cs = getComputedStyle(grid);
    const columns = cs.gridTemplateColumns.split(" ").length, col = parseFloat(cs.gridTemplateColumns), gap = parseFloat(cs.columnGap) || 0;
    const r = d.getBoundingClientRect(), g = grid.getBoundingClientRect();
    // Pistes de rangées réelles de la grille : début de chacune, et rangée où commence le bloc.
    const tracks = cs.gridTemplateRows.split(" ").map(parseFloat), gapR = parseFloat(cs.rowGap) || 0;
    const starts = tracks.reduce((t, h, i) => (t.push(i ? t[i - 1] + tracks[i - 1] + gapR : 0), t), []);
    const initial = starts.reduce((k, y, i) => (Math.abs(y - (r.top - g.top)) < Math.abs(starts[k] - (r.top - g.top)) ? i : k), 0);
    const average = tracks.reduce((a, b) => a + b, 0) / tracks.length || 80;
    let l = width, h = height;
    d.draggable = false;
    resize = true;
    d.classList.add("resize");
    p.setPointerCapture(ev.pointerId);
    const move = e => {
      l = Math.max(1, Math.min(columns, Math.round((e.clientX - r.left + gap) / (col + gap))));
      // Rangées couvertes par le pointeur (au-delà de la dernière : rangées moyennes en plus).
      const y = e.clientY - g.top, end = starts[starts.length - 1] + tracks[tracks.length - 1];
      const inside = starts.filter((d0, i) => i >= initial && d0 + tracks[i] / 2 < y).length;
      const more = y > end ? Math.round((y - end) / (average + gapR)) : 0;
      h = Math.max(1, Math.min(8, inside + more));
      d.style.gridColumn = l > 1 ? `span ${l}` : "";
      d.style.gridRow = h > 1 ? `span ${h}` : "";
    };
    const finish = () => {
      p.removeEventListener("pointermove", move);
      resize = false;
      sizes[id] = { l, h };
      save();
      display(last, true);
    };
    p.addEventListener("pointermove", move);
    p.addEventListener("pointerup", finish, { once: true });
    p.addEventListener("pointercancel", finish, { once: true });
  });
  return p;
}

// Menu ⚙ ouvert (gardé d'un rafraîchissement à l'autre) ; un clic ailleurs le ferme.
let gearOpen = null;
document.addEventListener("click", ev => {
  if (gearOpen && !ev.target.closest?.(".gear-zone")) {
    gearOpen = null;
    document.querySelectorAll(".menu-gear").forEach(m => { m.hidden = true; });
  }
});

// --- Roue ⚙ d'une zone d'invités : taille de chaque invité, remise à zéro des tailles et de l'ordre. ---
function gearZone(grid, ids) {
  const container = el("span", "gear-zone"), b = el("button", "gear", "⚙");
  b.type = "button";
  b.title = "Taille des conteneurs et VM";
  const menu = el("div", "menu-gear");
  menu.hidden = gearOpen !== grid;
  const current = sizes[`zone:${grid}`] || {};
  const choice = (label, key, values) => {
    const rowChoice = el("div", "choice-gear");
    rowChoice.append(el("span", "", label));
    for (const v of values) {
      const c = el("button", (current[key] || 1) === v ? "chosen" : "", String(v));
      c.type = "button";
      c.addEventListener("click", () => {
        sizes[`zone:${grid}`] = { ...current, [key]: v };
        ids.forEach(id => delete sizes[id]);  // la taille de la zone s'applique à tous
        save();
        display(last, true);
      });
      rowChoice.append(c);
    }
    return rowChoice;
  };
  const reset = el("button", "reset", "Taille et ordre par défaut");
  reset.type = "button";
  reset.addEventListener("click", () => {
    delete sizes[`zone:${grid}`];
    ids.forEach(id => delete sizes[id]);
    delete orders[grid];
    save();
    display(last, true);
  });
  menu.append(el("strong", "", "Chaque invité"), choice("Colonnes", "l", [1, 2, 3]), choice("Rangées", "h", [1, 2]), reset);
  b.addEventListener("click", ev => {
    ev.stopPropagation();
    menu.hidden = !menu.hidden;
    gearOpen = menu.hidden ? null : grid;
  });
  container.append(b, menu);
  return container;
}

// --- Glisser-déposer des machines : par leur en-tête, sur une autre machine (avant / après dans sa
// rangée) ou sur une barre « nouvelle rangée » qui apparaît pendant le geste. ---
// Où poser la machine survolée : bord haut ou bas → nouvelle rangée au-dessus / en dessous ; milieu →
// avant / après elle dans sa rangée.
function position(ev, n) {
  const r = n.getBoundingClientRect(), edge = Math.min(60, r.height * 0.2);
  if (ev.clientY < r.top + edge) return "above";
  if (ev.clientY > r.bottom - edge) return "below";
  return before(ev, n) ? "before" : "after";
}
const TARGETS = ".node.target-before, .node.target-after, .node.target-above, .node.target-below, .repo-rank.hover";
const clearTargets = () => document.querySelectorAll(TARGETS)
  .forEach(e => e.classList.remove("target-before", "target-after", "target-above", "target-below", "hover"));

function repoRank(number) {
  const z = el("div", "repo-rank", "Nouvelle rangée");
  z.dataset.number = number;
  return z;
}
function rowsCurrent() {
  return [...document.querySelectorAll("#schema > .rank")].map(r => [...r.querySelectorAll(".node")].map(n => n.dataset.node));
}
function rememberLayout(rows) {
  layout = rows.filter(l => l.length);
  try { localStorage.setItem("supervision-layout", JSON.stringify(layout)); } catch { /* idem */ }
}
document.addEventListener("dragstart", ev => {
  const t = ev.target.closest?.(".head-node");
  if (!t || ev.target.closest?.(".external-link")) return;
  dragNode = t.closest(".node").dataset.node;
  document.getElementById("schema").classList.add("drag-node");
  ev.dataTransfer.effectAllowed = "move";
  ev.dataTransfer.setData("text/plain", dragNode);
});
const endNode = () => {
  dragNode = null;
  document.getElementById("schema")?.classList.remove("drag-node");
  clearTargets();
};
document.addEventListener("dragend", () => { if (dragNode) endNode(); });
document.addEventListener("dragover", ev => {
  if (!dragNode) return;
  const n = ev.target.closest?.(".node"), z = ev.target.closest?.(".repo-rank");
  clearTargets();
  if (z) { ev.preventDefault(); z.classList.add("hover"); }
  else if (n && n.dataset.node !== dragNode) { ev.preventDefault(); n.classList.add("target-" + position(ev, n)); }
});
document.addEventListener("drop", ev => {
  if (!dragNode) return;
  const n = ev.target.closest?.(".node"), z = ev.target.closest?.(".repo-rank");
  if (!z && (!n || n.dataset.node === dragNode)) return;
  ev.preventDefault();
  const id = dragNode;
  const rows = rowsCurrent().map(l => l.filter(x => x !== id));
  if (z) rows.splice(Number(z.dataset.number), 0, [id]);
  else {
    const p = position(ev, n), k = rows.findIndex(l => l.includes(n.dataset.node));
    if (p === "above") rows.splice(k, 0, [id]);
    else if (p === "below") rows.splice(k + 1, 0, [id]);
    else { const i = rows[k].indexOf(n.dataset.node); rows[k].splice(p === "before" ? i : i + 1, 0, id); }
  }
  endNode();
  rememberLayout(rows);
  display(last, true);
});
