"use strict";
// "Schema" view: the machines (schema.toml, received in state.page.schema) arranged by ranks, linked by
// lines; in each machine, mini-blocks with their dot. A collapsed mini-block shows
// the essentials (all its dots when it has few, otherwise those that are not green and the number of
// green ones); a click on its header expands it (wider, with the whole detail), and the page
// remembers it. Option external = true: the detail goes in a frame under the machine, linked by an arrow. Uses the functions of app.js (el, row, icon, largeIcon…),
// called only after both files are loaded.

const MAX_INSIDE = 6;
let choiceFrames = {};
try { choiceFrames = JSON.parse(localStorage.getItem("supervision-frames") || "{}"); } catch { /* stockage indisponible */ }
// Order of the mini-blocks chosen by drag and drop, per grid (machine, or machine#zone of guests).
let orders = {};
try { orders = JSON.parse(localStorage.getItem("supervision-order") || "{}"); } catch { /* stockage indisponible */ }
const sort = (grid, minis) => {
  const o = orders[grid] || [];
  const rank = m => { const i = o.indexOf(m.name); return i < 0 ? o.length + minis.indexOf(m) : i; };
  return [...minis].sort((a, b) => rank(a) - rank(b));
};
// Sizes chosen with the mouse (handle) or with the gear of a zone: { id of the mini-block | "zone:<grid>":
// { l, h } }; they prevail over width / height of schema.toml.
let sizes = {};
try { sizes = JSON.parse(localStorage.getItem("supervision-sizes") || "{}"); } catch { /* stockage indisponible */ }
const save = () => {
  try {
    localStorage.setItem("supervision-sizes", JSON.stringify(sizes));
    localStorage.setItem("supervision-order", JSON.stringify(orders));
  } catch { /* idem */ }
};
let resize = false;  // handle being pulled: no automatic refresh
// Layout of the machines chosen with the mouse: [[ids of row 1], [row 2], …]; otherwise schema.toml.
let layout = null;
try { layout = JSON.parse(localStorage.getItem("supervision-layout") || "null"); } catch { /* idem */ }
let dragNode = null;  // machine being moved
// Width of a machine chosen with the handle of its right edge: { id: % of the width of its row (or
// of its side, around a centered machine) }; otherwise automatic share by the number of blocks.
let widthsNodes = {};
try { widthsNodes = JSON.parse(localStorage.getItem("supervision-widths") || "{}"); } catch { /* idem */ }
// Machine with a single block: block put under the header rather than beside it ({ id: true }), and, beside it,
// share of the width taken by the header ({ id: % }); otherwise the header takes the room of its text.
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

// Button of the header: block beside (⇨) or below (⇩) the header.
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

// Handle between the header and the block of an inline machine: share of the header, in % of the machine.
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

// Rows of machines: the remembered layout (the machines new in the file go to their original rank),
// otherwise the ranks of schema.toml.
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
const forcedFrames = new Set();  // frames opened while leading to them from an item to watch
const frameOf = new Map();        // key of a dot → id of the frame that shows it (for goTo)

// Muted dots (mutes.py) count neither: a frame with only muted dots is green.
const worstState = items => {
  const counted = items.filter(c => !c.muted);
  if (!counted.length) return items.length ? "ok" : "unknown";
  return counted.map(c => c.state).sort((a, b) => ORDER.indexOf(b) - ORDER.indexOf(a))[0];
};
const frameOpened = (id, state) => forcedFrames.has(id) || (choiceFrames[id] ?? state !== "ok");

function toggleFrame(id, state) {
  choiceFrames[id] = !frameOpened(id, state);
  forcedFrames.delete(id);
  try { localStorage.setItem("supervision-frames", JSON.stringify(choiceFrames)); } catch { /* idem */ }
  display(last, true);
}

// Distributes the dots into the nodes: first the attachments to the guests, then the blocks in
// the order of the file; the rest goes into « Autres ».
function restart(state, schema) {
  const all = state.groups.flatMap(g => g.checks.map(c => ({ c, g: g.name })));
  const taken = new Set();
  const matches = (selection, x) => (!selection.group || x.g === selection.group) && (!selection.block || (x.c.block || "") === selection.block)
    && (!selection.title || x.c.title === selection.title);
  // copy = true: the block also shows dots already placed elsewhere, without removing them from their place
  // (for example the backup of a site: with the container that makes it, and in the bubble of the site it protects).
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
        // split = true: one mini-block per block of the dots (subtitle in their group), in the order of the
        // dots; the dots without a block keep the name of the block of the file. icons = { "<block>" = "<icon>" }.
        const parts = new Map();
        for (const c of items) {
          const name = (b.split && c.block) || b.name;
          if (!parts.has(name)) parts.set(name, []);
          parts.get(name).push(c);
        }
        for (const [name, own] of parts)
          n.minis.push({ name, icon: b.icons?.[name] ?? b.icon, items: own, max: b.max_inside ?? MAX_INSIDE,
                         external: b.external, width: b.width, height: b.height, link: b.link });
        continue;
      }
      // One mini-block per guest: its sheets (state, backup, service) and what is attached to it.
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

// "External link" icon: opens the administration interface in a new tab.
function externalLink(url, name) {
  const a = el("a", "external-link");
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener";
  a.title = `Ouvrir ${name} (${url})`;
  a.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>';
  a.addEventListener("click", e => e.stopPropagation());  // does not collapse the block
  return a;
}

const allOf = m => [...m.items, ...(m.attached || []).flatMap(r => r.items)];

// Action button of a dot (for example « Lancer la sauvegarde maintenant ») in a mini-block: the same as
// in the List view (actionButton, app.js). The mini-block can be dragged with the mouse: the button must not
// start a drag and drop nor collapse the block.
function buttonSchema(c) {
  const b = buttonAction(c);
  b.classList.add("action-mini");
  b.draggable = false;
  // The drag and drop starts from the whole mini-block: it is suspended while the mouse is over the button.
  b.addEventListener("pointerenter", () => { const m = b.closest(".mini"); if (m) m.draggable = false; });
  b.addEventListener("pointerleave", () => { const m = b.closest(".mini"); if (m) m.draggable = true; });
  b.addEventListener("pointerdown", ev => ev.stopPropagation());
  const p = el("div", "actions-mini");
  p.append(b);
  return p;
}

// Rows of a mini-block; in a guest, « 105 supervision : état » becomes « État ».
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

// Mini-block in a machine: dot, icon, name, then its dots (collapsed: the essentials).
function mini(n, m, frames) {
  const everything = allOf(m), state = worstState(everything), id = `${n.id}/${m.name}`;
  const d = el("div", "mini " + state);
  d.dataset.mini = id;
  d.dataset.name = m.name;
  d.draggable = true;
  // Size in the grid of the machine, in columns and rows: choice with the mouse, otherwise the one of the
  // zone (guests), otherwise schema.toml.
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
  if (everything.length === 1 && !m.guest) {  // a single dot: its value under the name
    const c = everything[0], v = el("div", "value-mini " + c.state);
    if (c.gauges?.length) v.append(gauges(c.gauges)); else v.textContent = c.value;
    d.dataset.key = c.key;
    d.title = `${c.title} : ${c.value}`;
    d.append(v);
    if (c.action) d.append(buttonSchema(c));
    return d;
  }
  if (m.external) return miniExternal(n, m, d, everything, frames);

  // Collapsible when the detail is long (too many dots, or a disk content to show).
  const detailed = everything.some(c => c.content);
  const collapsible = everything.length > m.max || detailed || (m.attached || []).some(r => r.items.length > 2);
  const opened = collapsible && frameOpened(id, "ok");
  everything.forEach(c => frameOf.set(c.key, id));
  d.classList.toggle("expanded", opened);
  // Expanded without chosen size: 2 columns; with a chosen size (handle, gear, file), it is kept.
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

// Option external: a summary in the machine, the detail in a frame below (arrow). A click on
// the mini-block brings the frame on screen; "↑" in the frame brings back to the mini-block.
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
      // Machine with a single block (box, Internet): header and block side by side (wide and low), except
      // online = false (for example the PC on the page of the server, which only has its heartbeat there) or when
      // the block below was chosen (⇩ / ⇨ button of the header, remembered in this browser).
      const aBlock = n.minis.length === 1 && n.online !== false;
      const online = aBlock && !blocksBelow[n.id];
      card.classList.toggle("online", online);
      if (aBlock) head.append(buttonBelow(n.id, online));
      if (n.minis.length) head.prepend(el("span", "dot " + worstState(n.minis.flatMap(m => allOf(m)))));
      card.append(head);
      if (n.minis.length) {
        // Mini-blocks of the machine, then a framed sub-zone per group of guests (containers and VMs).
        const own = n.minis.filter(m => !m.zone);
        if (own.length) {
          const minis = el("div", "minis");
          minis.dataset.grid = n.id;
          minis.append(...sort(n.id, own).map(m => mini(n, m, frames)));
          // Inline: handle between the header and the block, to set how they share the width.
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
      // Chosen width: no cap (otherwise a narrow machine would fall back to its maximum width on release).
      if (widthsNodes[n.id]) { col.style.flex = `0 0 ${widthsNodes[n.id]}%`; col.style.maxWidth = "none"; col.classList.add("width-chosen"); }
      card.append(handleNode(col, n.id));
      col.append(card);
      if (frames.length) { const zc = el("div", "frames"); zc.append(...frames); col.append(zc); }
      const i = ofRank.indexOf(n);
      if (!sides || i === center) rank.append(col);
      else sides[i < center ? 0 : 1].append(col);
    }
    if (sides) {  // [left][center][right]: the centered node falls in the middle of the page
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

// A mini-block wider than its grid (2 columns asked, only one possible) would make the grid
// create an implicit, narrow column, where the next blocks get squashed: its width is brought back to the
// real number of columns, and found again when the machine widens.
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

// --- Handle of the right edge of a machine: its width, in % of the row. Double-click: automatic. ---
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

// Each frame goes in the column of its mini-block (same columns as the grid of the mini-blocks):
// the arrow goes straight down. Two frames of the same column stack up.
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
    // Column of each frame; it extends to the right up to the next frame (or up to the edge).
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

// Lines between the machines (with an elbow) and arrows of the frames to their mini-block.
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
    if (A.y > B.y + B.h) { [A, B] = [B, A]; eh = eb; }  // the line always starts from the upper machine
    if (B.y > A.y + A.h) {  // en dessous : coude vertical
      const R = box(eh.closest(".rank")), x1 = A.x + A.w / 2, y1 = A.y + A.h, x2 = B.x + B.w / 2, y2 = B.y;
      // Elbow right above the lower machine: when there is a row between the two, the horizontal
      // line does not cross it.
      const ym = Math.max(R.y + R.h + 12, y2 - 22);
      // A machine on the vertical path (intermediate row): go around it on the closest
      // side, passing first right under the upper row.
      const others = [...zone.querySelectorAll(".node")].filter(n => n !== ea && n !== eb).map(box);
      const free = (x, ya, yb) => !others.some(o => x > o.x - 10 && x < o.x + o.w + 10 && o.y < yb && o.y + o.h > ya);
      if (free(x1, y1, ym)) lines += `<path class="network" d="M${x1} ${y1}V${ym}H${x2}V${y2}"/>`;
      else {
        const yh = R.y + R.h + 12;
        const xc = others.flatMap(o => [o.x - 20, o.x + o.w + 20]).filter(x => free(x, yh, ym))
          .sort((a, b) => Math.abs(a - x1) - Math.abs(b - x1))[0] ?? x1;
        lines += `<path class="network" d="M${x1} ${y1}V${yh}H${xc}V${ym}H${x2}V${y2}"/>`;
      }
    } else {  // same rank: horizontal line between the edges
      const [g, d] = A.x < B.x ? [A, B] : [B, A];
      const y = Math.min(g.y + g.h / 2, d.y + d.h / 2);
      lines += `<path class="network" d="M${g.x + g.w} ${y}H${d.x}"/>`;
    }
  }
  // Elbows shifted from one arrow to the next, under the machine, so that they do not overlap.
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
    else {  // stacked frame: starts from its left edge, goes up in the gap between columns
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

// --- Drag and drop of the mini-blocks (in their grid); the order is remembered in this browser. ---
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
// Insertion position: before or after the target depending on the hovered half (left / right).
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

// --- Resize handle (bottom-right corner): the size snaps to the grid during the gesture.
// Double-click: default size. ---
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
    // Real row tracks of the grid: start of each one, and row where the block starts.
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
      // Rows covered by the pointer (beyond the last one: average rows in addition).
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

// ⚙ menu open (kept from one refresh to the next); a click elsewhere closes it.
let gearOpen = null;
document.addEventListener("click", ev => {
  if (gearOpen && !ev.target.closest?.(".gear-zone")) {
    gearOpen = null;
    document.querySelectorAll(".menu-gear").forEach(m => { m.hidden = true; });
  }
});

// --- ⚙ gear of a zone of guests: size of each guest, reset of the sizes and of the order. ---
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
        ids.forEach(id => delete sizes[id]);  // the size of the zone applies to all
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

// --- Drag and drop of the machines: by their header, onto another machine (before / after in its
// row) or onto a "new row" bar that appears during the gesture. ---
// Where to drop the hovered machine: top or bottom edge → new row above / below; middle →
// before / after it in its row.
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
