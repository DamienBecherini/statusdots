"use strict";
// Vue « Schéma » : les machines (schema.toml, reçu dans etat.page.schema) rangées par rangs, reliées par
// des traits ; dans chaque machine, des mini-blocs avec leur pastille. Un mini-bloc replié montre
// l'essentiel (toutes ses pastilles s'il en a peu, sinon celles qui ne sont pas vertes et le nombre de
// vertes) ; un clic sur son en-tête le déplie (plus large, avec tout le détail), et la page s'en
// souvient. Option externe = true : le détail va dans un cadre sous la machine, relié par une flèche. Utilise les fonctions de app.js (el, ligne, icone, grandeIcone…),
// appelées seulement après le chargement des deux fichiers.

const MAX_DEDANS = 6;
let choixCadres = {};
try { choixCadres = JSON.parse(localStorage.getItem("supervision-cadres") || "{}"); } catch { /* stockage indisponible */ }
// Ordre des mini-blocs choisi par glisser-déposer, par grille (machine, ou machine#zone d'invités).
let ordres = {};
try { ordres = JSON.parse(localStorage.getItem("supervision-ordre") || "{}"); } catch { /* stockage indisponible */ }
const ordonner = (grille, minis) => {
  const o = ordres[grille] || [];
  const rang = m => { const i = o.indexOf(m.nom); return i < 0 ? o.length + minis.indexOf(m) : i; };
  return [...minis].sort((a, b) => rang(a) - rang(b));
};
// Tailles choisies à la souris (poignée) ou par la roue d'une zone : { id du mini-bloc | "zone:<grille>" :
// { l, h } } ; elles priment sur largeur / hauteur de schema.toml.
let tailles = {};
try { tailles = JSON.parse(localStorage.getItem("supervision-tailles") || "{}"); } catch { /* stockage indisponible */ }
const enregistrer = () => {
  try {
    localStorage.setItem("supervision-tailles", JSON.stringify(tailles));
    localStorage.setItem("supervision-ordre", JSON.stringify(ordres));
  } catch { /* idem */ }
};
let redimension = false;  // poignée tirée : pas de rafraîchissement automatique
// Disposition des machines choisie à la souris : [[ids de la rangée 1], [rangée 2], …] ; sinon schema.toml.
let disposition = null;
try { disposition = JSON.parse(localStorage.getItem("supervision-disposition") || "null"); } catch { /* idem */ }
let glisseNoeud = null;  // machine en cours de déplacement
// Largeur d'une machine choisie à la poignée de son bord droit : { id : % de la largeur de sa rangée (ou
// de son côté, autour d'une machine centrée) } ; sinon partage automatique selon le nombre de blocs.
let largeursNoeuds = {};
try { largeursNoeuds = JSON.parse(localStorage.getItem("supervision-largeurs") || "{}"); } catch { /* idem */ }
// Machine à un seul bloc : bloc mis sous l'en-tête plutôt qu'à côté ({ id: true }), et, à côté, part de
// la largeur prise par l'en-tête ({ id: % }) ; sinon l'en-tête prend la place de son texte.
let blocsDessous = {}, partages = {};
try {
  blocsDessous = JSON.parse(localStorage.getItem("supervision-dessous") || "{}");
  partages = JSON.parse(localStorage.getItem("supervision-partages") || "{}");
} catch { /* idem */ }
const enregistrerNoeuds = () => {
  try {
    localStorage.setItem("supervision-dessous", JSON.stringify(blocsDessous));
    localStorage.setItem("supervision-partages", JSON.stringify(partages));
  } catch { /* idem */ }
};

// Bouton de l'en-tête : bloc à côté (⇨) ou en dessous (⇩) de l'en-tête.
function boutonDessous(id, enLigne) {
  const b = el("button", "bouton-dessous", enLigne ? "⇩" : "⇨");
  b.type = "button";
  b.title = enLigne ? "Mettre le bloc sous l'en-tête" : "Mettre le bloc à côté de l'en-tête";
  b.addEventListener("click", ev => {
    ev.stopPropagation();
    if (enLigne) blocsDessous[id] = true; else delete blocsDessous[id];
    enregistrerNoeuds();
    afficher(dernier, true);
  });
  return b;
}

// Poignée entre l'en-tête et le bloc d'une machine en ligne : part de l'en-tête, en % de la machine.
// Double-clic : automatique.
function poigneePartage(carte, tete, id) {
  const p = el("span", "poignee-partage");
  p.title = "Tirer pour partager la largeur entre l'en-tête et le bloc (double-clic : automatique)";
  p.addEventListener("dblclick", ev => {
    ev.stopPropagation();
    delete partages[id];
    enregistrerNoeuds();
    afficher(dernier, true);
  });
  p.addEventListener("pointerdown", ev => {
    ev.preventDefault();
    ev.stopPropagation();
    const r = carte.getBoundingClientRect();
    redimension = true;
    p.setPointerCapture(ev.pointerId);
    let pct = null;
    const bouger = e => {
      pct = Math.round(Math.max(15, Math.min(80, (e.clientX - r.left) / r.width * 100)));
      tete.style.flex = `0 0 ${pct}%`;
    };
    const finir = () => {
      p.removeEventListener("pointermove", bouger);
      redimension = false;
      if (pct) { partages[id] = pct; enregistrerNoeuds(); }
      afficher(dernier, true);
    };
    p.addEventListener("pointermove", bouger);
    p.addEventListener("pointerup", finir, { once: true });
    p.addEventListener("pointercancel", finir, { once: true });
  });
  return p;
}

// Rangées de machines : la disposition mémorisée (les machines nouvelles dans le fichier vont à leur rang
// d'origine), sinon les rangs de schema.toml.
function rangees(noeuds) {
  const parRang = [...new Set(noeuds.map(n => n.rang || 1))].sort((a, b) => a - b)
    .map(r => noeuds.filter(n => (n.rang || 1) === r));
  if (!disposition) return parRang;
  const lignes = disposition.map(ids => ids.map(id => noeuds.find(n => n.id === id)).filter(Boolean));
  for (const n of noeuds)
    if (!lignes.some(l => l.includes(n))) {
      const i = Math.min((n.rang || 1) - 1, lignes.length);
      if (!lignes[i]) lignes[i] = [];
      lignes[i].push(n);
    }
  return lignes.filter(l => l.length);
}
const forcesCadres = new Set();  // cadres ouverts le temps d'y conduire depuis un point à regarder
const cadreDe = new Map();        // clé d'une pastille → id du cadre qui la montre (pour allerA)

const pireEtat = items => items.map(c => c.etat).sort((a, b) => ORDRE.indexOf(b) - ORDRE.indexOf(a))[0] || "inconnu";
const cadreOuvert = (id, etat) => forcesCadres.has(id) || (choixCadres[id] ?? etat !== "ok");

function basculerCadre(id, etat) {
  choixCadres[id] = !cadreOuvert(id, etat);
  forcesCadres.delete(id);
  try { localStorage.setItem("supervision-cadres", JSON.stringify(choixCadres)); } catch { /* idem */ }
  afficher(dernier, true);
}

// Répartit les pastilles dans les noeuds : d'abord les rattachements aux invités, puis les blocs dans
// l'ordre du fichier ; le reste va dans « Autres ».
function repartir(etat, schema) {
  const tous = etat.groupes.flatMap(g => g.controles.map(c => ({ c, g: g.nom })));
  const pris = new Set();
  const correspond = (sel, x) => (!sel.groupe || x.g === sel.groupe) && (!sel.bloc || (x.c.bloc || "") === sel.bloc)
    && (!sel.titre || x.c.titre === sel.titre);
  // copie = true : le bloc montre aussi des pastilles déjà placées ailleurs, sans les retirer de leur place
  // (ex. sauvegarde d'un site : avec le conteneur qui la fait, et dans la bulle du site qu'elle protège).
  const prendre = sel => tous.filter(x => (sel.copie || !pris.has(x.c.cle)) && correspond(sel, x))
    .map(x => { if (!sel.copie) pris.add(x.c.cle); return x.c; });

  const noeuds = (schema.noeud || []).map(n => ({ ...n, rattaches: new Map(), minis: [] }));
  for (const n of noeuds)
    for (const r of n.rattacher || []) {
      if (!n.rattaches.has(r.invite)) n.rattaches.set(r.invite, []);
      const items = prendre(r);
      if (items.length) n.rattaches.get(r.invite).push({ nom: r.groupe || r.titre, items });
    }
  for (const n of noeuds)
    for (const b of n.blocs || []) {
      const items = prendre(b);
      if (!b.invites) {
        if (items.length) n.minis.push({ nom: b.nom, icone: b.icone, items, max: b.max_dedans ?? MAX_DEDANS, externe: b.externe,
                                         largeur: b.largeur, hauteur: b.hauteur, lien: b.lien });
        continue;
      }
      // Un mini-bloc par invité : ses fiches (état, sauvegarde, service) et ce qui lui est rattaché.
      const parInvite = new Map();
      for (const c of items) {
        if (!parInvite.has(c.ligne)) parInvite.set(c.ligne, []);
        parInvite.get(c.ligne).push(c);
      }
      for (const [nom, propres] of parInvite) {
        const genre = propres.find(c => ["ct", "vm"].includes(c.icone))?.icone;
        n.minis.push({ nom, icone: genre, invite: true, zone: b.zone || b.nom, zoneIcone: b.icone, items: propres,
                       rattaches: n.rattaches.get(nom) || [],
                       max: b.max_dedans ?? MAX_DEDANS, externe: b.externe, largeur: b.largeur, hauteur: b.hauteur,
                       lien: n.liens_invites?.[nom] });
      }
    }
  const reste = tous.filter(x => !pris.has(x.c.cle)).map(x => x.c);
  return { noeuds: noeuds.filter(n => n.minis.length || !(n.blocs || []).length), reste };
}

function cadre(id, titre, ico, items, avecInvites) {
  const etat = pireEtat(items), ouvert = cadreOuvert(id, etat);
  const s = el("section", "cadre " + etat);
  s.dataset.cadre = id;
  const b = el("button", "entete-cadre");
  b.type = "button";
  b.setAttribute("aria-expanded", ouvert);
  const nom = el("span", "nom-cadre");
  if (ico) nom.append(icone(ico));
  nom.append(titre);
  b.append(el("span", "pastille " + etat), nom, el("span", "resume", resume({ controles: items })),
           el("span", "chevron", ouvert ? "▾" : "▸"));
  b.addEventListener("click", () => basculerCadre(id, etat));
  s.append(b);
  items.forEach(c => cadreDe.set(c.cle, id));
  if (ouvert) {
    const enFiches = avecInvites ? items.filter(c => c.ligne) : [], seuls = items.filter(c => !enFiches.includes(c));
    if (enFiches.length) s.append(tableau(enFiches));
    if (seuls.length) { const ul = el("ul"); ul.append(...seuls.map(c => ligne(c))); s.append(ul); }
  }
  return s;
}

// Icône « lien externe » : ouvre l'interface d'administration dans un nouvel onglet.
function lienExterne(url, nom) {
  const a = el("a", "lien-externe");
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener";
  a.title = `Ouvrir ${nom} (${url})`;
  a.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>';
  a.addEventListener("click", e => e.stopPropagation());  // ne replie pas le bloc
  return a;
}

const toutesDe = m => [...m.items, ...(m.rattaches || []).flatMap(r => r.items)];

// Bouton d'action d'une pastille (ex. « Lancer la sauvegarde maintenant ») dans un mini-bloc : le même que
// dans la vue Liste (boutonAction, app.js). Le mini-bloc se glisse à la souris : le bouton ne doit pas
// démarrer de glisser-déposer ni replier le bloc.
function boutonSchema(c) {
  const b = boutonAction(c);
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
function lignesMini(m, items) {
  const ul = el("ul", "compact");
  ul.append(...items.map(c => {
    const li = ligne(c);
    if (c.ligne && c.ligne === m.nom) li.querySelector(".nom-controle").lastChild.textContent = c.colonne;
    if (c.action) li.append(boutonSchema(c));
    return li;
  }));
  return ul;
}

// Mini-bloc dans une machine : pastille, icône, nom, puis ses pastilles (repliées : l'essentiel).
function mini(n, m, cadres) {
  const tout = toutesDe(m), etat = pireEtat(tout), id = `${n.id}/${m.nom}`;
  const d = el("div", "mini " + etat);
  d.dataset.mini = id;
  d.dataset.nom = m.nom;
  d.draggable = true;
  // Taille dans la grille de la machine, en colonnes et rangées : choix à la souris, sinon celui de la
  // zone (invités), sinon schema.toml.
  const grille = m.zone ? `${n.id}#${m.zone}` : n.id;
  const t = tailles[id] || (m.zone && tailles[`zone:${grille}`]) || {};
  const largeur = t.l || m.largeur || 1, hauteur = t.h || m.hauteur || 1;
  if (largeur > 1) d.style.gridColumn = `span ${largeur}`;
  d.dataset.span = largeur;
  if (hauteur > 1) d.style.gridRow = `span ${hauteur}`;
  if (t.l || t.h || m.largeur || m.hauteur) d.dataset.taille = "choisie";
  d.append(poignee(d, id, largeur, hauteur));
  const tete = el("div", "tete-mini");
  tete.append(el("span", "pastille " + etat));
  if (m.icone) tete.append(icone(m.icone));
  tete.append(el("span", "nom-mini", m.nom));
  if (m.lien) tete.append(lienExterne(m.lien, m.nom));
  d.append(tete);
  if (tout.length === 1 && !m.invite) {  // une seule pastille : sa valeur sous le nom
    const c = tout[0], v = el("div", "valeur-mini " + c.etat);
    if (c.jauges?.length) v.append(jauges(c.jauges)); else v.textContent = c.valeur;
    d.dataset.cle = c.cle;
    d.title = `${c.titre} : ${c.valeur}`;
    d.append(v);
    if (c.action) d.append(boutonSchema(c));
    return d;
  }
  if (m.externe) return miniExterne(n, m, d, tout, cadres);

  // Repliable si le détail est long (trop de pastilles, ou un contenu de disque à montrer).
  const detaille = tout.some(c => c.contenu);
  const repliable = tout.length > m.max || detaille || (m.rattaches || []).some(r => r.items.length > 2);
  const ouvert = repliable && cadreOuvert(id, "ok");
  tout.forEach(c => cadreDe.set(c.cle, id));
  d.classList.toggle("deplie", ouvert);
  // Déplié sans taille choisie : 2 colonnes ; avec une taille choisie (poignée, roue, fichier), on la garde.
  if (ouvert && !d.style.gridColumn && !d.dataset.taille) { d.style.gridColumn = "span 2"; d.dataset.span = 2; }
  d.classList.toggle("repliable", repliable);
  if (repliable) {
    tete.classList.add("cliquable");
    tete.title = ouvert ? "Replier" : "Déplier";
    tete.append(el("span", "chevron", ouvert ? "▾" : "▸"));
    tete.addEventListener("click", () => basculerCadre(id, "ok"));
  }
  const essentiel = items => (ouvert || items.length <= m.max ? items : items.filter(c => c.etat !== "ok"));
  const propres = m.invite ? m.items : essentiel(m.items);
  if (propres.length) d.append(lignesMini(m, propres));
  let caches = m.invite ? 0 : m.items.length - propres.length;
  for (const r of m.rattaches || []) {
    const vus = ouvert || r.items.length <= 2 ? r.items : r.items.filter(c => c.etat !== "ok");
    d.append(el("div", "sous-mini", `${r.nom} · ${resume({ controles: r.items })}`));
    if (vus.length) d.append(lignesMini(m, vus));
    caches += r.items.length - vus.length;
  }
  if (caches) {
    const plus = el("button", "vers-cadre", `+ ${caches} OK ▸`);
    plus.type = "button";
    plus.title = "Déplier";
    plus.addEventListener("click", () => basculerCadre(id, "ok"));
    d.append(plus);
  }
  return d;
}

// Option externe : un résumé dans la machine, le détail dans un cadre dessous (flèche). Un clic sur
// le mini-bloc amène le cadre à l'écran ; « ↑ » dans le cadre ramène au mini-bloc.
function miniExterne(n, m, d, tout, cadres) {
  const dedans = tout.length <= m.max ? tout : m.invite ? m.items : [];
  const dehors = tout.filter(c => !dedans.includes(c));
  if (dedans.length) d.append(lignesMini(m, dedans));
  if (!dehors.length) return d;
  const id = `${n.id}/${m.nom}`;
  d.dataset.vers = id;
  d.classList.add("avec-cadre");
  const aller = () => {
    forcesCadres.add(id);
    afficher(dernier, true);
    eclairer(document.querySelector(`.cadre[data-cadre="${CSS.escape(id)}"]`));
  };
  const lien = el("button", "vers-cadre", `${resume({ controles: dehors })} ↓`);
  lien.type = "button";
  lien.title = "Voir le détail";
  lien.addEventListener("click", aller);
  d.querySelector(".tete-mini").classList.add("cliquable");
  d.querySelector(".tete-mini").addEventListener("click", aller);
  d.append(lien);
  const c = cadre(id, `${m.nom}${m.invite ? "" : ` · ${n.nom}`}`, m.icone, dehors, false);
  const retour = el("button", "retour-mini", "↑");
  retour.type = "button";
  retour.title = "Revenir au bloc dans la machine";
  retour.addEventListener("click", () => eclairer(document.querySelector(`.mini[data-vers="${CSS.escape(id)}"]`)));
  c.querySelector(".entete-cadre").after(retour);
  cadres.push(c);
  return d;
}

function eclairer(e) {
  if (!e) return;
  e.scrollIntoView({ behavior: "smooth", block: "nearest" });
  e.classList.remove("surbrillance");
  void e.offsetWidth;
  e.classList.add("surbrillance");
  setTimeout(() => e.classList.remove("surbrillance"), 2600);
}

function construireSchema(etat) {
  const schema = etat.page?.schema;
  const zone = document.getElementById("schema");
  cadreDe.clear();
  if (!schema) { zone.replaceChildren(el("p", "discret", "Pas de schéma (schema.toml absent).")); return; }
  const { noeuds, reste } = repartir(etat, schema);
  const lignes = rangees(noeuds);
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.classList.add("liens");
  const contenu = [svg];
  lignes.forEach((duRang, numero) => {
    contenu.push(depotRang(numero));
    const rang = el("div", "rang");
    const centre = duRang.findIndex(n => n.centre);
    const cotes = centre < 0 ? null : [el("div", "cote gauche"), el("div", "cote droite")];
    for (const n of duRang) {
      const col = el("div", "colonne-noeud"), cadres = [];
      const carte = el("section", "noeud " + pireEtat(n.minis.flatMap(m => toutesDe(m))));
      carte.dataset.noeud = n.id;
      if (!n.minis.length) carte.classList.add("simple");
      const tete = el("div", "tete-noeud"), titres = el("div", "titres-noeud");
      tete.draggable = true;
      tete.title = "Glisser pour déplacer la machine";
      titres.append(el("strong", "", n.nom));
      if (n.sous_titre) titres.append(el("small", "discret", n.sous_titre));
      tete.append(grandeIcone(n.icone), titres);
      if (n.lien) tete.append(lienExterne(n.lien, n.nom));
      // Machine à un seul bloc (box, Internet) : en-tête et bloc côte à côte (large et bas), sauf
      // en_ligne = false (ex. le PC sur la page du serveur, qui n'y a que son signe de vie) ou si on a
      // choisi le bloc en dessous (bouton ⇩ / ⇨ de l'en-tête, mémorisé dans ce navigateur).
      const unBloc = n.minis.length === 1 && n.en_ligne !== false;
      const enLigne = unBloc && !blocsDessous[n.id];
      carte.classList.toggle("en-ligne", enLigne);
      if (unBloc) tete.append(boutonDessous(n.id, enLigne));
      if (n.minis.length) tete.prepend(el("span", "pastille " + pireEtat(n.minis.flatMap(m => toutesDe(m)))));
      carte.append(tete);
      if (n.minis.length) {
        // Mini-blocs de la machine, puis une sous-zone encadrée par groupe d'invités (conteneurs et VM).
        const propres = n.minis.filter(m => !m.zone);
        if (propres.length) {
          const minis = el("div", "minis");
          minis.dataset.grille = n.id;
          minis.append(...ordonner(n.id, propres).map(m => mini(n, m, cadres)));
          // En ligne : poignée entre l'en-tête et le bloc, pour régler leur partage de la largeur.
          if (enLigne) {
            carte.append(poigneePartage(carte, tete, n.id));
            if (partages[n.id]) { tete.style.flex = `0 0 ${partages[n.id]}%`; tete.classList.add("partage-choisi"); }
          }
          carte.append(minis);
        }
        for (const z of [...new Set(n.minis.filter(m => m.zone).map(m => m.zone))]) {
          const duZ = n.minis.filter(m => m.zone === z), tous = duZ.flatMap(m => toutesDe(m));
          const zone = el("section", "zone-invites " + pireEtat(tous)), tz = el("div", "tete-zone");
          tz.append(el("span", "pastille " + pireEtat(tous)));
          if (duZ[0].zoneIcone) tz.append(icone(duZ[0].zoneIcone));
          tz.append(el("span", "nom-zone", z), el("span", "resume", resume({ controles: tous })),
                    roueZone(`${n.id}#${z}`, duZ.map(m => `${n.id}/${m.nom}`)));
          const minis = el("div", "minis");
          minis.dataset.grille = `${n.id}#${z}`;
          minis.append(...ordonner(minis.dataset.grille, duZ).map(m => mini(n, m, cadres)));
          zone.append(tz, minis);
          carte.append(zone);
        }
      }
      if (n.minis.length > 1) col.style.flexGrow = n.minis.length;
      else col.classList.add("etroite");
      if (carte.classList.contains("en-ligne")) col.classList.add("large");
      // Largeur choisie : sans plafond (sinon une machine étroite retomberait à sa largeur maximale au relâcher).
      if (largeursNoeuds[n.id]) { col.style.flex = `0 0 ${largeursNoeuds[n.id]}%`; col.style.maxWidth = "none"; col.classList.add("largeur-choisie"); }
      carte.append(poigneeNoeud(col, n.id));
      col.append(carte);
      if (cadres.length) { const zc = el("div", "cadres"); zc.append(...cadres); col.append(zc); }
      const i = duRang.indexOf(n);
      if (!cotes || i === centre) rang.append(col);
      else cotes[i < centre ? 0 : 1].append(col);
    }
    if (cotes) {  // [gauche][centre][droite] : le noeud centré tombe au milieu de la page
      rang.classList.add("avec-centre");
      const milieu = rang.firstElementChild;
      rang.replaceChildren(cotes[0], milieu, cotes[1]);
    }
    contenu.push(rang);
  });
  contenu.push(depotRang(lignes.length));
  if (disposition) {
    const raz = el("button", "raz-disposition", "Disposition des machines par défaut");
    raz.type = "button";
    raz.addEventListener("click", () => {
      disposition = null;
      try { localStorage.removeItem("supervision-disposition"); } catch { /* idem */ }
      afficher(dernier, true);
    });
    contenu.push(raz);
  }
  if (reste.length) {
    const z = el("div", "rang");
    const col = el("div", "colonne-noeud");
    col.append(cadre("autres", "Autres pastilles", "", reste, true));
    z.append(col);
    contenu.push(z);
  }
  zone.replaceChildren(...contenu);
  for (const m of zone.querySelectorAll(".mini[data-vers]")) {
    const c = zone.querySelector(`.cadre[data-cadre="${CSS.escape(m.dataset.vers)}"]`);
    if (!c) continue;
    for (const [a, b] of [[m, c], [c, m]]) {
      a.addEventListener("mouseenter", () => { a.classList.add("lie"); b.classList.add("lie"); });
      a.addEventListener("mouseleave", () => { a.classList.remove("lie"); b.classList.remove("lie"); });
    }
  }
  requestAnimationFrame(() => { ajusterSpans(zone); placerCadres(zone); tracer(schema); });
}

// Un mini-bloc plus large que sa grille (2 colonnes demandées, une seule possible) ferait créer à la
// grille une colonne implicite, étroite, où les blocs suivants s'écrasent : sa largeur est ramenée au
// nombre de colonnes réel, et retrouvée quand la machine s'élargit.
function ajusterSpans(racine) {
  for (const grille of racine.querySelectorAll(".minis")) {
    const grands = [...grille.children].filter(d => +d.dataset.span > 1);
    if (!grands.length || getComputedStyle(grille).display !== "grid") continue;
    grands.forEach(d => { d.style.gridColumn = ""; });
    const colonnes = getComputedStyle(grille).gridTemplateColumns.split(" ").length;
    grands.forEach(d => {
      const l = Math.min(+d.dataset.span, colonnes);
      d.style.gridColumn = l > 1 ? `span ${l}` : "";
      d.classList.toggle("reduit", l < +d.dataset.span);
      if (l < +d.dataset.span) d.title = `Réduit à ${l} colonne(s) sur ${d.dataset.span} : machine trop étroite`;
    });
  }
  marquerRetours();
}

// --- Poignée du bord droit d'une machine : sa largeur, en % de la rangée. Double-clic : automatique. ---
function poigneeNoeud(col, id) {
  const p = el("span", "poignee-noeud");
  p.title = "Tirer pour régler la largeur de la machine (double-clic : automatique)";
  p.addEventListener("dblclick", ev => {
    ev.stopPropagation();
    delete largeursNoeuds[id];
    try { localStorage.setItem("supervision-largeurs", JSON.stringify(largeursNoeuds)); } catch { /* idem */ }
    afficher(dernier, true);
  });
  p.addEventListener("pointerdown", ev => {
    ev.preventDefault();
    ev.stopPropagation();
    const parent = col.parentElement.getBoundingClientRect(), gauche = col.getBoundingClientRect().left;
    const repere = el("span", "repere-largeur");
    col.querySelector(".noeud").append(repere);
    redimension = true;
    col.classList.add("redimension");
    p.setPointerCapture(ev.pointerId);
    let pct = null;
    const bouger = e => {
      pct = Math.round(Math.max(15, Math.min(100, (e.clientX - gauche) / parent.width * 100)));
      col.style.flex = `0 0 ${pct}%`;
      col.style.maxWidth = "none";
      ajusterSpans(col);
      const grille = col.querySelector(".minis");
      const n = grille && getComputedStyle(grille).display === "grid" ? getComputedStyle(grille).gridTemplateColumns.split(" ").length : 0;
      repere.textContent = `${pct} %${n ? ` · ${n} colonne${n > 1 ? "s" : ""}` : ""}`;
    };
    const finir = () => {
      p.removeEventListener("pointermove", bouger);
      redimension = false;
      if (pct) {
        largeursNoeuds[id] = pct;
        try { localStorage.setItem("supervision-largeurs", JSON.stringify(largeursNoeuds)); } catch { /* idem */ }
      }
      afficher(dernier, true);
    };
    p.addEventListener("pointermove", bouger);
    p.addEventListener("pointerup", finir, { once: true });
    p.addEventListener("pointercancel", finir, { once: true });
  });
  return p;
}

// Chaque cadre va dans la colonne de son mini-bloc (mêmes colonnes que la grille des mini-blocs) :
// la flèche descend tout droit. Deux cadres d'une même colonne s'empilent.
function placerCadres(zone) {
  for (const col of zone.querySelectorAll(".colonne-noeud")) {
    const cadres = col.querySelector(".cadres");
    const minis = cadres && [...col.querySelectorAll(".minis")].find(g => g.querySelector(".mini[data-vers]"));
    if (!minis || !cadres) continue;
    const cs = getComputedStyle(minis), largeurs = cs.gridTemplateColumns.split(" ").map(parseFloat);
    const ecart = parseFloat(cs.columnGap) || 0, rm = minis.getBoundingClientRect(), rc = col.getBoundingClientRect();
    Object.assign(cadres.style, { gridTemplateColumns: cs.gridTemplateColumns, columnGap: `${ecart}px`,
                                  marginLeft: `${rm.left - rc.left}px`, width: `${rm.width}px` });
    const debuts = largeurs.reduce((t, w, i) => (t.push(i ? t[i - 1] + largeurs[i - 1] + ecart : 0), t), []);
    // Colonne de chaque cadre ; il s'étend vers la droite jusqu'au cadre suivant (ou jusqu'au bord).
    const places = [...cadres.children].map(c => {
      const m = minis.querySelector(`.mini[data-vers="${CSS.escape(c.dataset.cadre)}"]`);
      const x = m ? m.getBoundingClientRect().left - rm.left + 1 : 0;
      return { c, idx: debuts.reduce((k, d, i) => (x >= d ? i : k), 0) };
    }).sort((a, b) => a.idx - b.idx);
    places.forEach((p, k) => {
      const suivant = places.slice(k + 1).find(q => q.idx > p.idx)?.idx ?? largeurs.length;
      p.c.style.gridColumn = `${p.idx + 1} / ${suivant + 1}`;
    });
  }
}

// Traits entre les machines (en coude) et flèches des cadres vers leur mini-bloc.
function tracer(schema) {
  const zone = document.getElementById("schema"), svg = zone.querySelector("svg.liens");
  if (!svg || zone.hidden) return;
  const o = zone.getBoundingClientRect();
  svg.setAttribute("viewBox", `0 0 ${zone.scrollWidth} ${zone.scrollHeight}`);
  svg.style.height = `${zone.scrollHeight}px`;
  const boite = e => { const r = e.getBoundingClientRect(); return { x: r.left - o.left, y: r.top - o.top, w: r.width, h: r.height }; };
  let traits = `<defs><marker id="pointe" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" class="pointe"/></marker></defs>`;
  for (const [a, b] of schema.liens || []) {
    const ea = zone.querySelector(`[data-noeud="${a}"]`), eb = zone.querySelector(`[data-noeud="${b}"]`);
    if (!ea || !eb) continue;
    let A = boite(ea), B = boite(eb), eh = ea;
    if (A.y > B.y + B.h) { [A, B] = [B, A]; eh = eb; }  // le trait part toujours de la machine du haut
    if (B.y > A.y + A.h) {  // en dessous : coude vertical
      const R = boite(eh.closest(".rang")), x1 = A.x + A.w / 2, y1 = A.y + A.h, x2 = B.x + B.w / 2, y2 = B.y;
      // Coude juste au-dessus de la machine du bas : s'il y a une rangée entre les deux, le trait
      // horizontal ne la traverse pas.
      const ym = Math.max(R.y + R.h + 12, y2 - 22);
      // Une machine sur le chemin vertical (rangée intermédiaire) : on la contourne par le côté le plus
      // proche, en passant d'abord juste sous la rangée du haut.
      const autres = [...zone.querySelectorAll(".noeud")].filter(n => n !== ea && n !== eb).map(boite);
      const libre = (x, ya, yb) => !autres.some(o => x > o.x - 10 && x < o.x + o.w + 10 && o.y < yb && o.y + o.h > ya);
      if (libre(x1, y1, ym)) traits += `<path class="reseau" d="M${x1} ${y1}V${ym}H${x2}V${y2}"/>`;
      else {
        const yh = R.y + R.h + 12;
        const xc = autres.flatMap(o => [o.x - 20, o.x + o.w + 20]).filter(x => libre(x, yh, ym))
          .sort((a, b) => Math.abs(a - x1) - Math.abs(b - x1))[0] ?? x1;
        traits += `<path class="reseau" d="M${x1} ${y1}V${yh}H${xc}V${ym}H${x2}V${y2}"/>`;
      }
    } else {  // même rang : trait horizontal entre les bords
      const [g, d] = A.x < B.x ? [A, B] : [B, A];
      const y = Math.min(g.y + g.h / 2, d.y + d.h / 2);
      traits += `<path class="reseau" d="M${g.x + g.w} ${y}H${d.x}"/>`;
    }
  }
  // Coudes décalés d'une flèche à l'autre, sous la machine, pour qu'ils ne se superposent pas.
  const rangsFleches = new Map();
  for (const m of zone.querySelectorAll(".mini[data-vers]")) {
    const c = zone.querySelector(`.cadre[data-cadre="${CSS.escape(m.dataset.vers)}"]`);
    if (!c) continue;
    const carte = m.closest(".noeud"), M = boite(m), C = boite(c), K = boite(carte);
    const colonne = `${carte.dataset.noeud}/${Math.round(C.x)}`, i = rangsFleches.get(colonne) || 0;
    rangsFleches.set(colonne, i + 1);
    const classe = `vers ${c.classList.contains("ok") ? "" : "probleme"}`, y2 = K.y + K.h, x2 = M.x + M.w / 2;
    if (i === 0 && x2 > C.x + 8 && x2 < C.x + C.w - 8)
      traits += `<path class="${classe}" d="M${x2} ${C.y}V${y2 + 1}" marker-end="url(#pointe)"/>`;
    else {  // cadre empilé : part de son bord gauche, remonte dans l'écart entre colonnes
      const xs = C.x - 8, yc = C.y + 17, xm = x2 - 8 * i;
      traits += `<path class="${classe}" d="M${C.x} ${yc}H${xs}V${y2 + 10 + 5 * i}H${xm}V${y2 + 1}" marker-end="url(#pointe)"/>`;
    }
  }
  svg.innerHTML = traits;
}
addEventListener("resize", () => {
  if (dernier?.page?.schema && vueAffichee() === "schema")
    requestAnimationFrame(() => {
      const zone = document.getElementById("schema");
      ajusterSpans(zone);
      placerCadres(zone);
      tracer(dernier.page.schema);
    });
});

// --- Glisser-déposer des mini-blocs (dans leur grille) ; l'ordre est mémorisé dans ce navigateur. ---
let glisse = null;
const grilleDe = e => e?.closest(".minis");
document.addEventListener("dragstart", ev => {
  const m = ev.target.closest?.(".mini[draggable]");
  if (!m || redimension || ev.target.closest?.(".poignee")) return;
  glisse = m;
  m.classList.add("deplace");
  ev.dataTransfer.effectAllowed = "move";
  ev.dataTransfer.setData("text/plain", m.dataset.nom);
});
function nettoyerGlisse() {
  document.querySelectorAll(".mini.deplace, .mini.cible-avant, .mini.cible-apres")
    .forEach(e => e.classList.remove("deplace", "cible-avant", "cible-apres"));
}
document.addEventListener("dragend", () => { nettoyerGlisse(); glisse = null; });
// Position d'insertion : avant ou après la cible selon la moitié survolée (gauche / droite).
const avant = (ev, cible) => { const r = cible.getBoundingClientRect(); return ev.clientX < r.left + r.width / 2; };
document.addEventListener("dragover", ev => {
  const cible = ev.target.closest?.(".mini");
  if (!glisse || !cible || cible === glisse || grilleDe(cible) !== grilleDe(glisse)) return;
  ev.preventDefault();
  document.querySelectorAll(".mini.cible-avant, .mini.cible-apres").forEach(e => e.classList.remove("cible-avant", "cible-apres"));
  cible.classList.add(avant(ev, cible) ? "cible-avant" : "cible-apres");
});
document.addEventListener("drop", ev => {
  const cible = ev.target.closest?.(".mini");
  if (!glisse || !cible || cible === glisse || grilleDe(cible) !== grilleDe(glisse)) return;
  ev.preventDefault();
  const grille = grilleDe(cible);
  if (avant(ev, cible)) cible.before(glisse); else cible.after(glisse);
  ordres[grille.dataset.grille] = [...grille.children].map(e => e.dataset.nom);
  try { localStorage.setItem("supervision-ordre", JSON.stringify(ordres)); } catch { /* idem */ }
  nettoyerGlisse();
  glisse = null;
  afficher(dernier, true);
});

// --- Poignée de redimensionnement (coin bas-droit) : la taille se cale sur la grille pendant le geste.
// Double-clic : taille par défaut. ---
function poignee(d, id, largeur, hauteur) {
  const p = el("span", "poignee");
  p.title = "Tirer pour changer la taille (double-clic : taille par défaut)";
  p.addEventListener("dblclick", ev => { ev.stopPropagation(); delete tailles[id]; enregistrer(); afficher(dernier, true); });
  p.addEventListener("pointerdown", ev => {
    ev.preventDefault();
    ev.stopPropagation();
    const grille = d.closest(".minis"), cs = getComputedStyle(grille);
    const colonnes = cs.gridTemplateColumns.split(" ").length, col = parseFloat(cs.gridTemplateColumns), ecart = parseFloat(cs.columnGap) || 0;
    const r = d.getBoundingClientRect(), g = grille.getBoundingClientRect();
    // Pistes de rangées réelles de la grille : début de chacune, et rangée où commence le bloc.
    const pistes = cs.gridTemplateRows.split(" ").map(parseFloat), ecartR = parseFloat(cs.rowGap) || 0;
    const debuts = pistes.reduce((t, h, i) => (t.push(i ? t[i - 1] + pistes[i - 1] + ecartR : 0), t), []);
    const depart = debuts.reduce((k, y, i) => (Math.abs(y - (r.top - g.top)) < Math.abs(debuts[k] - (r.top - g.top)) ? i : k), 0);
    const moyenne = pistes.reduce((a, b) => a + b, 0) / pistes.length || 80;
    let l = largeur, h = hauteur;
    d.draggable = false;
    redimension = true;
    d.classList.add("redimension");
    p.setPointerCapture(ev.pointerId);
    const bouger = e => {
      l = Math.max(1, Math.min(colonnes, Math.round((e.clientX - r.left + ecart) / (col + ecart))));
      // Rangées couvertes par le pointeur (au-delà de la dernière : rangées moyennes en plus).
      const y = e.clientY - g.top, fin = debuts[debuts.length - 1] + pistes[pistes.length - 1];
      const dedans = debuts.filter((d0, i) => i >= depart && d0 + pistes[i] / 2 < y).length;
      const plus = y > fin ? Math.round((y - fin) / (moyenne + ecartR)) : 0;
      h = Math.max(1, Math.min(8, dedans + plus));
      d.style.gridColumn = l > 1 ? `span ${l}` : "";
      d.style.gridRow = h > 1 ? `span ${h}` : "";
    };
    const finir = () => {
      p.removeEventListener("pointermove", bouger);
      redimension = false;
      tailles[id] = { l, h };
      enregistrer();
      afficher(dernier, true);
    };
    p.addEventListener("pointermove", bouger);
    p.addEventListener("pointerup", finir, { once: true });
    p.addEventListener("pointercancel", finir, { once: true });
  });
  return p;
}

// Menu ⚙ ouvert (gardé d'un rafraîchissement à l'autre) ; un clic ailleurs le ferme.
let roueOuverte = null;
document.addEventListener("click", ev => {
  if (roueOuverte && !ev.target.closest?.(".roue-zone")) {
    roueOuverte = null;
    document.querySelectorAll(".menu-roue").forEach(m => { m.hidden = true; });
  }
});

// --- Roue ⚙ d'une zone d'invités : taille de chaque invité, remise à zéro des tailles et de l'ordre. ---
function roueZone(grille, ids) {
  const conteneur = el("span", "roue-zone"), b = el("button", "roue", "⚙");
  b.type = "button";
  b.title = "Taille des conteneurs et VM";
  const menu = el("div", "menu-roue");
  menu.hidden = roueOuverte !== grille;
  const actuel = tailles[`zone:${grille}`] || {};
  const choix = (libelle, cle, valeurs) => {
    const ligneChoix = el("div", "choix-roue");
    ligneChoix.append(el("span", "", libelle));
    for (const v of valeurs) {
      const c = el("button", (actuel[cle] || 1) === v ? "choisi" : "", String(v));
      c.type = "button";
      c.addEventListener("click", () => {
        tailles[`zone:${grille}`] = { ...actuel, [cle]: v };
        ids.forEach(id => delete tailles[id]);  // la taille de la zone s'applique à tous
        enregistrer();
        afficher(dernier, true);
      });
      ligneChoix.append(c);
    }
    return ligneChoix;
  };
  const raz = el("button", "raz", "Taille et ordre par défaut");
  raz.type = "button";
  raz.addEventListener("click", () => {
    delete tailles[`zone:${grille}`];
    ids.forEach(id => delete tailles[id]);
    delete ordres[grille];
    enregistrer();
    afficher(dernier, true);
  });
  menu.append(el("strong", "", "Chaque invité"), choix("Colonnes", "l", [1, 2, 3]), choix("Rangées", "h", [1, 2]), raz);
  b.addEventListener("click", ev => {
    ev.stopPropagation();
    menu.hidden = !menu.hidden;
    roueOuverte = menu.hidden ? null : grille;
  });
  conteneur.append(b, menu);
  return conteneur;
}

// --- Glisser-déposer des machines : par leur en-tête, sur une autre machine (avant / après dans sa
// rangée) ou sur une barre « nouvelle rangée » qui apparaît pendant le geste. ---
// Où poser la machine survolée : bord haut ou bas → nouvelle rangée au-dessus / en dessous ; milieu →
// avant / après elle dans sa rangée.
function position(ev, n) {
  const r = n.getBoundingClientRect(), bord = Math.min(60, r.height * 0.2);
  if (ev.clientY < r.top + bord) return "dessus";
  if (ev.clientY > r.bottom - bord) return "dessous";
  return avant(ev, n) ? "avant" : "apres";
}
const CIBLES = ".noeud.cible-avant, .noeud.cible-apres, .noeud.cible-dessus, .noeud.cible-dessous, .depot-rang.survol";
const effacerCibles = () => document.querySelectorAll(CIBLES)
  .forEach(e => e.classList.remove("cible-avant", "cible-apres", "cible-dessus", "cible-dessous", "survol"));

function depotRang(numero) {
  const z = el("div", "depot-rang", "Nouvelle rangée");
  z.dataset.numero = numero;
  return z;
}
function lignesActuelles() {
  return [...document.querySelectorAll("#schema > .rang")].map(r => [...r.querySelectorAll(".noeud")].map(n => n.dataset.noeud));
}
function memoriserDisposition(lignes) {
  disposition = lignes.filter(l => l.length);
  try { localStorage.setItem("supervision-disposition", JSON.stringify(disposition)); } catch { /* idem */ }
}
document.addEventListener("dragstart", ev => {
  const t = ev.target.closest?.(".tete-noeud");
  if (!t || ev.target.closest?.(".lien-externe")) return;
  glisseNoeud = t.closest(".noeud").dataset.noeud;
  document.getElementById("schema").classList.add("glisse-noeud");
  ev.dataTransfer.effectAllowed = "move";
  ev.dataTransfer.setData("text/plain", glisseNoeud);
});
const finNoeud = () => {
  glisseNoeud = null;
  document.getElementById("schema")?.classList.remove("glisse-noeud");
  effacerCibles();
};
document.addEventListener("dragend", () => { if (glisseNoeud) finNoeud(); });
document.addEventListener("dragover", ev => {
  if (!glisseNoeud) return;
  const n = ev.target.closest?.(".noeud"), z = ev.target.closest?.(".depot-rang");
  effacerCibles();
  if (z) { ev.preventDefault(); z.classList.add("survol"); }
  else if (n && n.dataset.noeud !== glisseNoeud) { ev.preventDefault(); n.classList.add("cible-" + position(ev, n)); }
});
document.addEventListener("drop", ev => {
  if (!glisseNoeud) return;
  const n = ev.target.closest?.(".noeud"), z = ev.target.closest?.(".depot-rang");
  if (!z && (!n || n.dataset.noeud === glisseNoeud)) return;
  ev.preventDefault();
  const id = glisseNoeud;
  const lignes = lignesActuelles().map(l => l.filter(x => x !== id));
  if (z) lignes.splice(Number(z.dataset.numero), 0, [id]);
  else {
    const p = position(ev, n), k = lignes.findIndex(l => l.includes(n.dataset.noeud));
    if (p === "dessus") lignes.splice(k, 0, [id]);
    else if (p === "dessous") lignes.splice(k + 1, 0, [id]);
    else { const i = lignes[k].indexOf(n.dataset.noeud); lignes[k].splice(p === "avant" ? i : i + 1, 0, id); }
  }
  finNoeud();
  memoriserDisposition(lignes);
  afficher(dernier, true);
});
