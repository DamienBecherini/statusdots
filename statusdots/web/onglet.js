"use strict";
/* Page « Nouvel onglet » : modules (liens, heure, météo, tâches, supervision, connexion, photo) ancrés dans
   9 zones sans se chevaucher (moteur de placement), photo de fond, panneau de réglages (roue crantée) et
   déplacement des modules (cadenas). Les réglages sont enregistrés par le service (/api/onglet/reglages). */

// --- Outils -----------------------------------------------------------------------------------

const $ = s => document.querySelector(s);
const echapper = t => String(t ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
// Icônes Feather (MIT), livrées avec la page (web/vendor/feather.min.js).
const icone = nom => (feather.icons[nom] || feather.icons.link).toSvg({ class: "icone", "aria-hidden": "true" });
const NOMS_ICONES = Object.keys(feather.icons);

// Page affichée dans le cadre de l'extension firefox/extension (nouvel onglet à barre d'adresse vide) :
// les liens ouvrent l'onglet entier, pas le cadre.
if (window.top !== window) document.head.append(Object.assign(document.createElement("base"), { target: "_top" }));

async function poster(chemin, corps) {
  const r = await fetch(chemin, { method: "POST", headers: { "Content-Type": "application/json" },
                                  body: corps === undefined ? "{}" : JSON.stringify(corps) });
  const d = await r.json();
  if (!r.ok) throw new Error(d.erreur || r.statusText);
  return d;
}

let R = null;  // réglages : { modules: [...], fond: {...}, css }

// Types de modules : ceux du cœur plus bas, les autres déclarés par le page.js de leur module.
// Onglet.module({ type, nom, tailles: [min, max], defaut: { taille, reglages }, rendre(el, reglages, module),
//   reglages(module) : HTML du panneau, saisie(cible, module), actions: { nom: (bouton, module) => … },
//   charger() : avant le premier affichage, pret() : après. })
// Un type absent garde ses réglages et n'est simplement pas affiché.
const TYPES_MODULES = {};
const Onglet = { module(d) { TYPES_MODULES[d.type] = d; } };
const nomType = type => TYPES_MODULES[type]?.nom || `${type} (module absent)`;
const taillesType = type => TYPES_MODULES[type]?.tailles || [9, 40];
const MODULES_FIXES = ["photo-infos", "photo-commandes"];  // ni ajoutés ni supprimés, seulement masqués

function afficherErreurModule(el, texte) {
  const z = el.querySelector(".erreur-ia");
  z.hidden = !texte;
  z.textContent = texte || "";
}

// --- Affichage des modules ----------------------------------------------------------------------

const RENDUS = {
  supervision(el) {
    // Un clic sur une ligne de contrôle ouvre sa bulle de détail (ex. quels dépôts git) ; ailleurs dans la
    // zone, le tableau de bord (pas en édition, ni sur le bouton ⟳ ou les poignées).
    el.addEventListener("click", ev => {
      if (document.body.classList.contains("edition") || ev.target.closest("button, .poignee-sup")) return;
      const ligne = ev.target.closest(".controle[data-cle]");
      if (ligne) {
        ev.stopPropagation();
        if (bulleSup?.cle === ligne.dataset.cle) { fermerBulleSup(); return; }
        const c = controleDe(ligne.dataset.cle);
        if (c) ouvrirBulleSup(el, ligne, c);
        return;
      }
      window.open("/", "_top");
    });
    majSupervision(el);
  },
  // Les éléments existent une fois pour toutes (événements branchés au démarrage) : le module les accueille.
  "photo-infos"(el) { el.append($("#bascule"), $("#credit"), $("#gestes")); },
  "photo-commandes"(el) { el.append($("#photos")); },
};
Onglet.module({ type: "supervision", nom: "Supervision", tailles: [10, 28], rendre: RENDUS.supervision,
                defaut: { taille: 14, reglages: { niveau: "groupes", masques: [], discret: false } } });
Onglet.module({ type: "photo-infos", nom: "Photo : informations", tailles: [10, 20], rendre: RENDUS["photo-infos"], defaut: { taille: 12, reglages: {} } });
Onglet.module({ type: "photo-commandes", nom: "Photo : commandes", tailles: [10, 24], rendre: RENDUS["photo-commandes"], defaut: { taille: 14, reglages: {} } });

// Fond noir semi-transparent derrière le module (0 : aucun) ; la supervision en a un par défaut.
const fondModule = m => m.fond ?? (m.type === "supervision" ? 0.5 : 0);

// Réglages d'avant le moteur de placement : alignement = zone ; modules photo ajoutés en tête de liste
// (empilés contre le bord, sous la supervision).
function completerReglages() {
  for (const m of R.modules) m.alignement ??= m.position;
  const manquants = [["photo-infos", "bas-gauche", 12], ["photo-commandes", "bas-centre", 14]]
    .filter(([type]) => !R.modules.some(m => m.type === type));
  R.modules.unshift(...manquants.map(([type, position, taille]) =>
    ({ id: type, type, actif: true, position, alignement: position, taille, reglages: {} })));
}

function styleModule(el, m) {
  el.style.fontSize = `${m.taille}px`;
  const fond = fondModule(m);
  el.classList.toggle("avec-fond", fond > 0);
  if (fond > 0) el.style.setProperty("--fond", fond); else el.style.removeProperty("--fond");
  el.classList.toggle("sans-flou", m.flou_fond === false);
}

function creerModule(m) {
  const el = document.createElement("div");
  el.className = `module mod-${m.type}`;
  el.dataset.id = m.id;
  styleModule(el, m);
  return el;
}

const elementModule = m => document.querySelector(`#scene .module[data-id="${CSS.escape(m.id)}"]`);

// Réglage propre à un module : lui seul est redessiné, les autres ne bougent pas.
function redessinerModule(m) {
  const ancien = elementModule(m), type = TYPES_MODULES[m.type];
  if (!ancien || !type) return;
  const el = creerModule(m);
  el.draggable = ancien.draggable;
  ancien.replaceWith(el);
  type.rendre(el, m.reglages || {}, m);
  observateur.observe(el);
  placerBientot();
}

// reutiliser : les modules déjà affichés gardent leur élément et leur contenu, ils sont seulement replacés.
function afficherModules(reutiliser = false) {
  completerReglages();
  const anciens = new Map(reutiliser ? [...document.querySelectorAll("#scene .module")].map(e => [e.dataset.id, e]) : []);
  $("#reserve").append($("#bascule"), $("#credit"), $("#gestes"), $("#photos"));
  const scene = $("#scene");
  scene.replaceChildren();
  for (const m of R.modules) {
    const type = TYPES_MODULES[m.type];
    if (!m.actif || !type) continue;
    const repris = anciens.get(m.id), el = repris || creerModule(m);
    if (repris) styleModule(el, m);
    const cle = `${m.position}|${m.alignement}`;
    let ancre = [...scene.children].find(a => a.dataset.cle === cle);
    if (!ancre) {
      ancre = document.createElement("div");
      ancre.className = "ancre";
      Object.assign(ancre.dataset, { cle, position: m.position, alignement: m.alignement, rang: R.modules.indexOf(m) });
      scene.append(ancre);
    }
    ancre.append(el);
    // Les modules photo accueillent des éléments remis en réserve plus haut : ils les reprennent, sans rien recharger.
    if (!repris || MODULES_FIXES.includes(m.type)) type.rendre(el, m.reglages || {}, m);
    observateur.observe(el);
  }
  placerBientot();
  $("#css-perso").textContent = R.css || "";
  document.documentElement.dataset.panneau = R.theme_panneau || "auto";
  appliquerFondReglages();
  majBascule();
  activerDeplacement();
}

// --- Moteur de placement --------------------------------------------------------------------------
// Chaque groupe (.ancre : modules de même zone et même alignement) vise son point d'ancrage : coin,
// milieu de bord ou centre de sa zone (un tiers de la fenêtre). Empilement : contre le bord d'ancrage
// (haut : vers le bas ; bas : vers le haut) ; au milieu, le premier module est centré et les suivants
// dessous. Les groupes sont posés un par un, par priorité (rang dans la liste des modules ; roue crantée
// et cadenas d'abord) : à leur place si elle est libre, sinon à la place libre la plus proche, bord à bord
// avec ceux déjà posés et dans la fenêtre. Sans place libre, le groupe rétrécit en hauteur (défilement)
// jusqu'à HAUTEUR_MIN ; en dernier recours il chevauche.

const MARGE = 10, ECART = 8, HAUTEUR_MIN = 90, PAS = 10;
const observateur = new ResizeObserver(() => placerBientot());
let placementPrevu = false;

function placerBientot() {
  if (placementPrevu) return;
  placementPrevu = true;
  requestAnimationFrame(() => { placementPrevu = false; placer(); });
}
addEventListener("resize", placerBientot);

function pointAncrage(position, alignement, W, H) {
  const [zv, zh] = position.split("-"), [av, ah] = alignement.split("-");
  const rang = { haut: 0, milieu: 1, bas: 2, gauche: 0, centre: 1, droite: 2 };
  const zw = (W - 2 * MARGE) / 3, zhgt = (H - 2 * MARGE) / 3;
  return { x: MARGE + zw * rang[zh] + zw * rang[ah] / 2, y: MARGE + zhgt * rang[zv] + zhgt * rang[av] / 2, av, ah };
}

const seChevauchent = (a, b) =>
  a.x < b.x + b.w + ECART && b.x < a.x + a.w + ECART && a.y < b.y + b.h + ECART && b.y < a.y + a.h + ECART;

// Place libre la plus proche de (x0, y0) pour une boîte w × h : positions candidates bord à bord avec
// les boîtes posées (et la position voulue), dans la fenêtre, sans chevauchement.
function placeLibre(x0, y0, w, h, posees, W, H) {
  const borne = (v, max) => Math.max(MARGE, Math.min(v, max));
  const xs = [borne(x0, W - MARGE - w)], ys = [borne(y0, H - MARGE - h)];
  for (const p of posees) { xs.push(p.x + p.w + ECART, p.x - ECART - w); ys.push(p.y + p.h + ECART, p.y - ECART - h); }
  let meilleure = null, distance = Infinity;
  for (const x of xs) {
    if (x < MARGE - .5 || x + w > W - MARGE + .5) continue;
    for (const y of ys) {
      if (y < MARGE - .5 || y + h > H - MARGE + .5) continue;
      const d = Math.hypot(x - x0, y - y0);
      if (d < distance && !posees.some(p => seChevauchent(p, { x, y, w, h }))) { meilleure = { x, y }; distance = d; }
    }
  }
  return meilleure;
}

function placer() {
  const W = innerWidth, H = innerHeight;
  const o = $("#outils").getBoundingClientRect();
  const posees = [{ x: o.left, y: o.top, w: o.width, h: o.height }];
  const groupes = [...$("#scene").children].sort((a, b) => a.dataset.rang - b.dataset.rang);
  for (const g of groupes) {
    g.classList.remove("defile");
    Object.assign(g.style, { left: "0px", top: "0px", maxHeight: "", maxWidth: `${W - 2 * MARGE}px` });
  }
  for (const g of groupes) {
    const { x, y, av, ah } = pointAncrage(g.dataset.position, g.dataset.alignement, W, H);
    const w = g.offsetWidth, hNaturelle = g.offsetHeight, premier = g.firstElementChild?.offsetHeight || 0;
    // Position voulue pour une hauteur h (le bord ou le centre d'ancrage reste au même endroit).
    const voulue = h => ({ x: ah === "gauche" ? x : ah === "droite" ? x - w : x - w / 2,
                           y: av === "haut" ? y : av === "bas" ? y - h : y - Math.min(premier, h) / 2 });
    let h = hNaturelle, place = null;
    while (true) {
      const v = voulue(h);
      place = placeLibre(v.x, v.y, w, h, posees, W, H);
      if (place || h <= HAUTEUR_MIN) break;
      h = Math.max(HAUTEUR_MIN, h - PAS);
    }
    if (!place) { h = Math.min(hNaturelle, HAUTEUR_MIN); place = placeLibre(voulue(h).x, voulue(h).y, w, h, [], W, H) || voulue(h); }
    Object.assign(g.style, { left: `${Math.round(place.x)}px`, top: `${Math.round(place.y)}px` });
    if (h < hNaturelle) { g.style.maxHeight = `${Math.round(h)}px`; g.classList.add("defile"); }
    posees.push({ x: place.x, y: place.y, w, h });
  }
  placerRoues();
}

// Supervision
const LIBELLES = { ok: "tout va bien", inconnu: "état inconnu", attention: "à surveiller", critique: "à traiter" };

// Réglages du module : niveau (global : pastille seule ; groupes ; problemes : groupes + contrôles à
// regarder ; tout : tous les contrôles), masques (groupes non affichés, exclus aussi de l'état global),
// discret (quand tout va bien, module réduit à une pastille « Supervision : tout va bien », sauf en
// déplacement ; il n'est plus caché : on voit qu'il fonctionne), colonne (disposition verticale).
const GRAVITE = { ok: 0, inconnu: 1, attention: 2, critique: 3 };
let dernierEtat = null;  // pour la liste des groupes du panneau de réglages

// Valeur coupée seulement entre ses morceaux séparés par « , » (« 17 avertissement(s) » / « il y a
// 20 h ») : pas de « 17 » seul en bout de ligne. Espaces insécables dans chaque morceau (des <span>
// en nowrap se placent mal avec le retrait négatif des lignes) ; un morceau trop long reste sécable.
const valeurInsecable = v => String(v ?? "").split(", ")
  .map(m => echapper(m.length > 40 ? m : m.replace(/ /g, " "))).join(", ");

const pastilleControle = c =>
  `<span class="controle" data-cle="${echapper(c.cle)}" title="${echapper(c.titre)} : ${echapper(c.valeur)}"><i class="pastille ${c.etat}"></i>${echapper(c.titre)}` +
  `<wbr><small>${valeurInsecable(c.valeur)}</small></span>`;

// Bulle de détail d'une pastille (clic sur sa ligne dans le module) : titre, valeur, détail complet tel
// que le tableau de bord le montre (ex. la liste des dépôts git), heure de la mesure, lien vers le tableau
// de bord. Une seule à la fois ; fermée par un clic ailleurs, Échap, le × ou un nouveau clic sur la ligne.
let bulleSup = null;  // { el, cle, module }
const controleDe = cle => dernierEtat?.groupes.flatMap(g => g.controles).find(c => c.cle === cle);
function fermerBulleSup() { bulleSup?.el.remove(); bulleSup = null; }
function ouvrirBulleSup(module, ligne, c) {
  fermerBulleSup();
  const b = document.createElement("div");
  b.className = "bulle-sup";
  const quand = c.mesure ? new Date(c.mesure).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "";
  b.innerHTML = `<div class="tete-bulle"><i class="pastille ${c.etat}"></i><b>${echapper(c.titre)}</b><span>${echapper(c.valeur)}</span>` +
    `<button type="button" class="fermer" title="Fermer">${icone("x")}</button></div>` +
    (c.detail ? `<pre>${echapper(c.detail)}</pre>` : "") +
    `<div class="pied-bulle"><span>${quand ? `Mesuré le ${quand}` : ""}</span><a href="/" target="_top">Tableau de bord</a></div>`;
  b.querySelector(".fermer").addEventListener("click", fermerBulleSup);
  document.body.append(b);
  const r = ligne.getBoundingClientRect(), largeur = Math.min(560, innerWidth - 16);
  b.style.width = `${largeur}px`;
  b.style.left = `${Math.max(8, Math.min(r.left, innerWidth - largeur - 8))}px`;
  b.style.top = r.bottom + 6 + b.offsetHeight <= innerHeight ? `${r.bottom + 6}px` : `${Math.max(8, r.top - 6 - b.offsetHeight)}px`;
  bulleSup = { el: b, cle: c.cle, module };
}
document.addEventListener("click", ev => { if (bulleSup && !ev.target.closest(".bulle-sup")) fermerBulleSup(); });
document.addEventListener("keydown", ev => { if (ev.key === "Escape" && bulleSup) fermerBulleSup(); });
addEventListener("resize", fermerBulleSup);

// Une pastille par gravité (rouge : à traiter, orange : à surveiller, gris : état inconnu), avec son
// nombre ; rien à regarder : « tout va bien » en vert.
function compteurs(aRegarder) {
  const n = etats => aRegarder.filter(c => etats.includes(c.etat)).length;
  const liste = [["critique", n(["critique", "hors_ligne"]), "à traiter"], ["attention", n(["attention", "lente"]), "à surveiller"],
                 ["inconnu", n(["inconnu"]), "inconnu"]].filter(([, nb]) => nb);
  if (!liste.length) return '<span class="compteur ok">tout va bien</span>';
  return liste.map(([etat, nb, libelle]) => `<span class="compteur ${etat}">${nb} ${libelle}</span>`).join("");
}

// Bouton ⟳ : relance tous les contrôles (comme « Relancer les contrôles » de l'icône de la barre des
// tâches) ; les résultats arrivent par le flux à mesure qu'ils tombent. La roue tourne 8 s.
async function relancerSupervision(el, bouton) {
  if (el._relance) return;
  el._relance = true;  // le module est redessiné entre-temps : la roue y est remise
  bouton.classList.add("tourne");
  try { await fetch("/api/relancer", { method: "POST" }); } catch { /* service injoignable : le flux le dira */ }
  await new Promise(r => setTimeout(r, 8000));
  el._relance = false;
  majSupervision(el, Flux.ouvert ? dernierEtat : undefined);
}

// Contenu d'une carte de groupe, en sous-zones comme le tableau de bord :
// - contrôles avec « ligne » (invités) : un encadré par ligne, son état en tête, puis ses autres
//   colonnes (sauvegarde, service…) en retrait ;
// - contrôles avec « bloc » (Disques, Stockages…) : un intertitre par bloc, dans l'ordre d'apparition ;
//   ceux sans bloc d'abord, sans intertitre.
const pire = cs => cs.reduce((p, c) => GRAVITE[c.etat] > GRAVITE[p] ? c.etat : p, "ok");
function regrouper(cs, cle) {
  const m = new Map();
  for (const c of cs) { const k = cle(c); if (!m.has(k)) m.set(k, []); m.get(k).push(c); }
  return [...m];
}
const sansRedite = (valeur, libelle) =>
  libelle && valeur.toLowerCase().startsWith(`dernière ${libelle.toLowerCase()} `) ? valeur.slice(libelle.length + 10) : valeur;
function corpsCarte(controles, seulsProblemes = false) {
  const aVoir = c => !seulsProblemes || c.etat !== "ok";
  if (controles.some(c => c.ligne)) {
    return regrouper(controles, c => c.ligne || c.titre).filter(([, cs]) => cs.some(aVoir)).map(([nom, cs]) => {
      const tete = cs.find(c => c.colonne === "État") || (cs.length === 1 ? cs[0] : null);
      const autres = cs.filter(c => c !== tete && aVoir(c)).map(c =>
        `<span class="controle" data-cle="${echapper(c.cle)}" title="${echapper(c.titre)} : ${echapper(c.valeur)}"><i class="pastille ${c.etat}"></i>` +
        `${echapper(c.colonne || c.titre)}<wbr><small>${valeurInsecable(sansRedite(c.valeur, c.colonne))}</small></span>`).join("");
      return `<div class="sous-zone encadre ${pire(cs)}"><span class="controle tete-ligne"${tete ? ` data-cle="${echapper(tete.cle)}"` : ""}><i class="pastille ${tete ? tete.etat : pire(cs)}"></i>` +
        `${echapper(nom)}<wbr><small>${tete ? valeurInsecable(tete.valeur) : ""}</small></span>${autres ? `<div class="suite">${autres}</div>` : ""}</div>`;
    }).join("");
  }
  const blocs = regrouper([...controles.filter(c => !c.bloc), ...controles.filter(c => c.bloc)].filter(aVoir), c => c.bloc || "");
  return blocs.map(([bloc, cs]) => `<div class="sous-zone">${bloc ? `<span class="titre-bloc">${echapper(bloc)}</span>` : ""}` +
    cs.map(c => pastilleControle(c)).join("") + "</div>").join("");
}

// Taille (poignées) et colonnes propres à chaque mode d'affichage de la supervision : en changeant de
// mode, celles du mode quitté sont rangées dans « par_niveau », celles du mode choisi reprises (absentes :
// automatiques).
const REGLAGES_PAR_NIVEAU = ["largeur", "hauteur_max", "largeur_colonne", "largeur_colonne_details",
  "colonnes_haut", "colonnes_haut_nombre", "colonnes_bas", "colonnes_bas_nombre"];
function changerNiveau(r, niveau) {
  const ancien = r.niveau || "groupes";
  if (niveau === ancien) return;
  r.par_niveau ||= {};
  r.par_niveau[ancien] = Object.fromEntries(REGLAGES_PAR_NIVEAU.filter(k => r[k] !== undefined).map(k => [k, r[k]]));
  for (const k of REGLAGES_PAR_NIVEAU) delete r[k];
  Object.assign(r, r.par_niveau[niveau] || {});
  r.niveau = niveau;
}

// Modes de colonnes : auto (autant qu'il en tient, d'après la largeur de colonne), fixe (N colonnes
// qui se partagent la largeur), une (une colonne, pas plus large que la largeur réglée), etendue (une
// colonne sur toute la largeur).
const MODES_COLONNES = { auto: "Auto", fixe: "Nombre fixe", une: "Une colonne limitée", etendue: "Une colonne étendue" };
function grilleColonnes(mode, nombre, largeur) {
  if (mode === "fixe") return `repeat(${nombre || 2}, minmax(0, 1fr))`;
  if (mode === "une") return `minmax(0, ${largeur}em)`;
  if (mode === "etendue") return "minmax(0, 1fr)";
  return `repeat(auto-fill, minmax(min(100%, ${largeur}em), 1fr))`;
}
function champColonnes(r, ou, libelle, cleLargeur, defaut, min, max) {
  const mode = r[`colonnes_${ou}`] || "auto", largeurInutile = mode === "fixe" || mode === "etendue";
  return champ(libelle, `<div class="rangee">
      <select data-reglage="colonnes_${ou}">${Object.entries(MODES_COLONNES).map(([v, n]) =>
        `<option value="${v}"${mode === v ? " selected" : ""}>${n}</option>`).join("")}</select>
      ${mode === "fixe" ? `<input type="number" min="2" max="8" data-reglage="colonnes_${ou}_nombre" value="${r[`colonnes_${ou}_nombre`] || 2}" style="width:4.5em">` : ""}
    </div>
    <label class="${largeurInutile ? "grise" : ""}">Largeur de colonne : <span>${r[cleLargeur] || defaut} car.</span></label>
    <input type="range" min="${min}" max="${max}" step="1" data-reglage="${cleLargeur}" value="${r[cleLargeur] || defaut}" ${largeurInutile ? "disabled" : ""}>`);
}

let redimSup = false;  // poignée tirée : pas de rafraîchissement du module (il recréerait la poignée)

// etat : celui poussé par le flux ; absent, il est lu ; null : service injoignable.
async function majSupervision(el, etat) {
  if (redimSup) return;
  const r = R.modules.find(m => m.id === el.dataset.id)?.reglages || {};
  const niveau = r.niveau || "groupes", masques = r.masques || [];
  // Taille réglée aux poignées (verrou ouvert) : la largeur fixe le nombre de colonnes, la hauteur
  // suit le contenu jusqu'à la hauteur maximale (au-delà, défilement). Ancien réglage « En colonne »
  // gardé tant qu'aucune largeur n'est choisie.
  el.classList.toggle("colonne", !!r.colonne && !r.largeur);
  el.classList.toggle("dimensionne", !!r.largeur);
  // Colonnes des groupes (en haut) et des contrôles à regarder (en bas) : mode et largeur réglés au panneau.
  el.style.setProperty("--grille-haut", grilleColonnes(r.colonnes_haut, r.colonnes_haut_nombre, r.largeur_colonne || 10));
  el.style.setProperty("--grille-bas", grilleColonnes(r.colonnes_bas, r.colonnes_bas_nombre, r.largeur_colonne_details || 12));
  el.style.width = r.largeur ? `${r.largeur}px` : "";
  // Hauteur maximale portée par le contenu (qui défile), pas par le cadre (qui garde ses poignées).
  el.style.setProperty("--hauteur-max", r.hauteur_max ? `${r.hauteur_max}px` : "none");
  const cartes = niveau === "tout" || niveau === "cartes_problemes";
  el.classList.toggle("detaille", cartes);
  try {
    const e = etat === undefined ? await (await fetch("/api/etat")).json() : etat;
    if (!e) throw new Error("service injoignable");
    dernierEtat = e;
    // Contrôles marqués « onglet = false » (ex. réseau du PC, déjà dit par la pastille de connexion)
    // retirés ; état de chaque groupe recalculé sans eux.
    const groupes = e.groupes.filter(g => !masques.includes(g.nom)).map(g => {
      const controles = g.controles.filter(c => c.onglet !== false);
      return { ...g, controles, etat: controles.reduce((p, c) => GRAVITE[c.etat] > GRAVITE[p] ? c.etat : p, "ok") };
    }).filter(g => g.controles.length);
    const aRegarder = groupes.flatMap(g => g.controles).filter(c => c.etat !== "ok");
    const global = groupes.reduce((pire, g) => GRAVITE[g.etat] > GRAVITE[pire] ? g.etat : pire, "ok");
    const nb = aRegarder.length;
    // Discret et rien à regarder : une seule ligne, pastille verte, à sa taille naturelle.
    const reduit = !!r.discret && !nb && !document.body.classList.contains("edition");
    el.classList.toggle("reduit", reduit);
    if (reduit) {
      el.classList.remove("dimensionne", "detaille", "colonne");
      el.style.width = "";
    }
    // En-tête façon tableau de bord (logo teinté de l'état général, titre, compteur en pastille), sauf
    // en « État global seul » (ou réduit) qui garde sa ligne simple.
    let html = niveau === "global" || reduit
      ? `<span class="global"><i class="pastille ${global}"></i>Supervision : ${nb ? nb + " à regarder" : "tout va bien"}</span>`
      : `<span class="global entete-sup"><span class="logo-sup ${global}">${icone("activity")}</span>` +
        `<b>Supervision</b>${compteurs(aRegarder)}</span>`;
    if (!reduit && (niveau === "groupes" || niveau === "problemes")) {
      html += groupes.map(g => `<span title="${echapper(g.controles.filter(c => c.etat !== "ok")
        .map(c => `${c.titre} : ${c.valeur}`).join("\n") || "Tout est au vert")}"><i class="pastille ${g.etat}"></i>${echapper(g.nom)}</span>`).join("");
    }
    if (niveau === "problemes" && nb) html += `<div class="details">${aRegarder.map(pastilleControle).join("")}</div>`;
    if (cartes && !reduit) {
      // Une carte par groupe, avec sa grande icône (logos Proxmox, Syncthing…). « Cartes et
      // contrôles à regarder » : toutes les cartes, mais dedans seulement les contrôles qui ne sont pas
      // au vert, avec leur intertitre de bloc ou leur invité.
      html += `<div class="details cartes">${groupes.map(g => [g, corpsCarte(g.controles, niveau === "cartes_problemes")]).map(([g, corps]) =>
        `<div class="groupe ${g.etat}${corps ? "" : " vide"}"><span class="nom-groupe">` +
        `${svgGrandeIcone(g.icone) ? `<span class="icone-groupe">${svgGrandeIcone(g.icone)}</span>` : ""}` +
        `<span class="nom">${echapper(g.nom)}</span><i class="pastille ${g.etat}"></i></span>` +
        corps + "</div>").join("")}</div>`;
    }
    el.innerHTML = `<span class="actions-sup"><button type="button" class="relancer-sup${el._relance ? " tourne" : ""}" title="Relancer les contrôles maintenant">` +
                   `${icone("refresh-cw")}</button></span>` +
                   `<div class="contenu-sup">${html}</div>`;
    el.title = `Supervision : ${LIBELLES[global]}. Cliquer pour ouvrir le tableau de bord.`;
    el.querySelector(".relancer-sup").addEventListener("click", ev => relancerSupervision(el, ev.currentTarget));
    poigneesSupervision(el);
    empilerCartes(el);
    if (bulleSup && bulleSup.module === el) {
      const ligne = el.querySelector(`.controle[data-cle="${CSS.escape(bulleSup.cle)}"]`), c = controleDe(bulleSup.cle);
      if (ligne && c) ouvrirBulleSup(el, ligne, c); else fermerBulleSup();
    }
  } catch {
    el.classList.remove("reduit");
    el.innerHTML = '<div class="contenu-sup"><span class="global"><i class="pastille critique"></i>Supervision injoignable</span></div>';
    poigneesSupervision(el);
  }
}

// « Tout afficher » en colonnes : une carte par groupe, empilées sans trous (chaque carte occupe autant
// de rangées de 4 px que sa hauteur). Recalculé quand la largeur change (poignées, fenêtre).
function empilerCartes(el) {
  const d = el.querySelector(".details.cartes");
  el._observateur?.disconnect();
  if (!d) return;
  const caler = () => {
    const cartes = [...d.children];
    if (!el.classList.contains("dimensionne")) { cartes.forEach(c => c.style.gridRowEnd = ""); return; }
    const ecart = parseFloat(getComputedStyle(d).columnGap) || 0;
    for (const c of cartes) c.style.gridRowEnd = `span ${Math.ceil((c.getBoundingClientRect().height + ecart) / 4)}`;
  };
  caler();
  el._observateur = new ResizeObserver(caler);
  el._observateur.observe(d);
}

// Poignées (verrou ouvert seulement), un geste chacune : milieu du bord droit → largeur ; milieu du
// bord haut (tirer vers le haut) ou du bas (vers le bas) → hauteur maximale, montrée par un trait en pointillés qui suit la souris, même au-delà du contenu (place
// prévue pour les jours où il y a plus de pastilles). Jusqu'au bord de l'écran : hauteur libre.
// Double-clic : largeur et hauteur automatiques.
function poigneesSupervision(el) {
  for (const sens of ["largeur", "haut", "bas"]) {
    const p = document.createElement("span");
    p.className = `poignee-sup ${sens}`;
    p.title = sens === "largeur" ? "Tirer à gauche / à droite : largeur (double-clic : automatique)"
      : "Tirer : hauteur maximale (double-clic : automatique)";
    p.addEventListener("dblclick", ev => {
      ev.stopPropagation();
      const m = R.modules.find(x => x.id === el.dataset.id);
      if (sens === "largeur") delete m.reglages.largeur;
      else delete m.reglages.hauteur_max;
      changement(false, m);
    });
    p.addEventListener("pointerdown", ev => {
      ev.preventDefault();
      ev.stopPropagation();
      const m = R.modules.find(x => x.id === el.dataset.id), r0 = el.getBoundingClientRect();
      const contenu = el.querySelector(".contenu-sup"), r1 = contenu.getBoundingClientRect();
      const naturelle = contenu.scrollHeight;
      const x0 = ev.clientX, y0 = ev.clientY, l0 = r0.width, h0 = r1.height;
      const repere = document.createElement("span");
      repere.className = `repere-hauteur ${sens}`;
      repere.hidden = sens === "largeur";
      const etiquette = document.createElement("span");
      etiquette.className = "etiquette";
      repere.append(etiquette);
      el.querySelector(".info-hauteur")?.remove();
      el.append(repere);
      el.draggable = false;
      redimSup = true;
      p.setPointerCapture(ev.pointerId);
      const bouger = e => {
        if (sens === "largeur") {
          m.reglages.largeur = Math.max(140, Math.min(innerWidth - 40, Math.round(l0 + e.clientX - x0)));
          el.classList.add("dimensionne");
          el.classList.remove("colonne");
          el.style.width = `${m.reglages.largeur}px`;
          placerBientot();
          return;
        }
        const h = Math.round(sens === "bas" ? h0 + e.clientY - y0 : h0 - (e.clientY - y0));
        if (!m.reglages.largeur) {  // la hauteur maximale suppose une largeur fixée : on garde l'actuelle
          m.reglages.largeur = Math.round(l0);
          el.classList.add("dimensionne");
          el.classList.remove("colonne");
          el.style.width = `${m.reglages.largeur}px`;
        }
        const libre = sens === "bas" ? e.clientY > innerHeight - 12 : e.clientY < 12;
        if (libre) { delete m.reglages.hauteur_max; el.style.setProperty("--hauteur-max", "none"); etiquette.textContent = "hauteur libre"; }
        else {
          m.reglages.hauteur_max = Math.max(60, h);
          el.style.setProperty("--hauteur-max", `${m.reglages.hauteur_max}px`);
          etiquette.textContent = `hauteur max ${m.reglages.hauteur_max} px`;
        }
        // Trait à la hauteur choisie, compté depuis le bord opposé du contenu (il suit la souris).
        const y = libre ? e.clientY : sens === "bas" ? r1.top + Math.max(60, h) : r1.bottom - Math.max(60, h);
        repere.style.top = `${y - el.getBoundingClientRect().top}px`;
        placerBientot();
      };
      const finir = () => {
        p.removeEventListener("pointermove", bouger);
        repere.remove();
        redimSup = false;
        el.draggable = deverrouille;
        delete m.reglages.colonne;
        changement(false, m);
      };
      p.addEventListener("pointermove", bouger);
      p.addEventListener("pointerup", finir, { once: true });
      p.addEventListener("pointercancel", finir, { once: true });
    });
    el.append(p);
  }
  // Verrou ouvert : rappel de la hauteur maximale en vigueur, sous la zone.
  const r = R.modules.find(x => x.id === el.dataset.id)?.reglages || {};
  const info = document.createElement("span");
  info.className = "info-hauteur";
  info.textContent = r.hauteur_max ? `hauteur max ${r.hauteur_max} px` : "hauteur libre";
  el.append(info);
}

// État des contrôles poussé par le service (flux.js) : à l'ouverture de l'onglet, puis à chaque changement.
function siVisible(f) { return () => { if (document.visibilityState === "visible") f(); }; }
Flux.abonner("etat", e => { document.querySelectorAll(".mod-supervision").forEach(el => majSupervision(el, e)); }, "/api/etat");

// --- Photo de fond -------------------------------------------------------------------------------
// L'ancienne photo disparaît aussitôt (fond noir + roue) ; en cas d'échec, nouvel essai toutes les 10 s,
// et tout de suite quand la connexion revient. La photo suivante est préchargée.

let photoVoulue = null, essai = null, pause = false;

// Comme Tabliss : largeur = écran × densité de pixels, entre 1920 et 3840, arrondie au multiple de 240
// supérieur, qualité 85. Mêmes paramètres que tous les utilisateurs de Tabliss : photos souvent déjà
// prêtes dans le cache d'Unsplash, donc plus rapides.
function urlEcran(photo) {
  if (!photo.redimensionnable) return photo.url;
  const w = Math.ceil(Math.min(3840, Math.max(1920, innerWidth * devicePixelRatio)) / 240) * 240;
  return `${photo.url}&w=${w}&q=85`;
}

function chargerPhoto(url) {
  if (url === photoVoulue && !document.body.classList.contains("sans-photo")) return;  // déjà affichée
  photoVoulue = url;
  clearTimeout(essai);
  const attente = setTimeout(() => {  // pas de passage au noir si la photo arrive vite (cache)
    document.body.classList.add("sans-photo");
    $("#chargement").hidden = false;
  }, 150);
  const pre = new Image();
  pre.onload = () => {
    clearTimeout(attente);
    if (url !== photoVoulue) return;  // une autre photo a été demandée entre-temps
    $("#photo").style.backgroundImage = `url("${url}")`;
    document.body.classList.remove("sans-photo");
    $("#chargement").hidden = true;
    precharger();
  };
  pre.onerror = () => {
    clearTimeout(attente);
    if (url !== photoVoulue) return;
    document.body.classList.add("sans-photo");
    $("#chargement").hidden = false;
    $("#chargement p").textContent = "Photo indisponible, nouvel essai dans 10 s…";
    essai = setTimeout(() => chargerPhoto(url), 10000);
  };
  $("#chargement p").textContent = "Chargement de la photo…";
  pre.src = url;
}

function photoEnAttente() {
  return photoVoulue && document.body.classList.contains("sans-photo");
}

async function precharger() {
  try {
    const { photo } = await (await fetch("/api/fond/prochaine")).json();
    if (photo) new Image().src = urlEcran(photo);
  } catch {}
}

// Réponse du serveur : { photo, pause, precedente } (voir supervision/fonds.py).
function fond(f) {
  const img = f && f.photo;
  $("#photos").hidden = !f;
  $("#precedente").innerHTML = icone("arrow-left");
  $("#suivante").innerHTML = icone("arrow-right");
  if (f) {
    pause = f.pause;
    $("#pause").innerHTML = icone(f.pause ? "play" : "pause");
    $("#pause").title = f.pause ? "Reprendre : nouvelle photo à chaque onglet" : "Garder cette photo";
    $("#precedente").disabled = !f.precedente;
  }
  majGestes(f);
  if (!img) return;
  chargerPhoto(urlEcran(img));
  // « Photo » → page de la photo, nom → page de l'artiste, puis la description.
  const credit = $("#credit");
  const lien = (url, texte) => url ? `<a href="${echapper(url)}">${echapper(texte)}</a>` : echapper(texte);
  if (img.source === "Locale") {
    // Image déposée à la main, ou favori téléchargé (crédit gardé dans son fichier .json).
    credit.innerHTML = img.credit
      ? `${lien(img.lien_photo, "Photo")}, ${lien(img.lien_auteur, img.credit)} · image locale${img.titre ? ` · ${echapper(img.titre)}` : ""}`
      : `Image locale · ${echapper(img.nom || img.titre)}`;
  } else if (img.source === "Unsplash") {
    credit.innerHTML = `${lien(img.lien_photo, "Photo")}, ${lien(img.lien_auteur, img.credit)}, ` +
      `${lien(img.lien_source, "Unsplash")}${img.titre ? ` · ${echapper(img.titre)}` : ""}`;
  } else {
    // Bing : le crédit contient déjà la description et le photographe (« Lieu (© Auteur/Agence) »).
    credit.innerHTML = `${lien(img.lien_photo, "Photo")}, Bing · ${echapper(img.credit)}`;
  }
}

// --- Favori, « ne plus voir » / supprimer, photos exclues ----------------------------------------------

let photoCourante = null;

function majGestes(f) {
  const img = f && f.photo;
  photoCourante = img || null;
  $("#gestes").hidden = !img || !img.id;  // anciennes photos sans identifiant : pas de geste possible
  if (!img) return;
  const locale = img.source === "Locale";
  const favori = $("#favori"), exclure = $("#exclure");
  favori.hidden = locale;
  favori.classList.toggle("actif", !!f.favori);
  favori.innerHTML = icone("star");
  favori.title = f.favori ? "Favori (copie dans les images locales) : cliquer pour retirer la copie"
                          : "Favori : télécharger cette photo dans les images locales";
  exclure.innerHTML = icone(locale ? "trash-2" : "eye-off");
  exclure.title = locale ? "Supprimer cette image du disque (vers la Corbeille)" : "Ne plus voir cette photo";
  $("#filtres").hidden = locale;
  $("#filtres").innerHTML = icone("filter");
  $("#dossier-images").hidden = !locale && !f.favori;
  $("#dossier-images").innerHTML = icone("folder");
}

async function geste(chemin, bouton) {
  bouton.disabled = true;
  try { fond(await poster(chemin, { id: photoCourante.id })); }
  catch (e) { alert(e.message); }
  finally { bouton.disabled = false; }
}

$("#favori").addEventListener("click", ev => geste("/api/fond/favori", ev.currentTarget));
$("#exclure").addEventListener("click", ev => {
  if (photoCourante?.source === "Locale") {
    if (R.fond.confirmer_suppression !== false &&
        !confirm(`Mettre « ${photoCourante.nom} » à la Corbeille ?`)) return;
    return geste("/api/fond/supprimer", ev.currentTarget);
  }
  geste("/api/fond/exclure", ev.currentTarget);
});

$("#dossier-images").addEventListener("click", () => poster("/api/images/ouvrir").catch(e => alert(e.message)));

async function afficherExclusions() {
  const fenetre = $("#fenetre-exclusions");
  const liste = await (await fetch("/api/exclusions")).json();
  fenetre.querySelector("h2").textContent = `Photos exclues (${liste.length})`;
  fenetre.querySelector("ul").innerHTML = liste.map(e => `<li data-id="${echapper(e.id)}">
      ${e.miniature ? `<img src="${echapper(e.miniature)}" alt="" loading="lazy">` : "<img alt=\"\">"}
      <div class="infos">
        <div>${e.lien_photo ? `<a href="${echapper(e.lien_photo)}" target="_blank" rel="noopener">${echapper(e.titre || "Photo")}</a>` : echapper(e.titre || "Photo")}</div>
        <div>${e.lien_auteur ? `<a href="${echapper(e.lien_auteur)}" target="_blank" rel="noopener">${echapper(e.credit)}</a>` : echapper(e.credit || "")}</div>
        <small>${echapper(e.source || "")} · exclue le ${echapper(e.date || "?")}</small>
      </div>
      <button type="button" data-action="retirer">Ne plus exclure</button></li>`).join("") ||
    '<li style="display:block">Aucune photo exclue.</li>';
  fenetre.hidden = false;
}

$("#filtres").addEventListener("click", afficherExclusions);
$("#fenetre-exclusions").addEventListener("click", async ev => {
  const b = ev.target.closest("button[data-action]");
  if (!b) return;
  if (b.dataset.action === "fermer") { $("#fenetre-exclusions").hidden = true; return; }
  await poster(`/api/exclusions/${encodeURIComponent(b.closest("li").dataset.id)}/retirer`);
  afficherExclusions();
});
$("#fenetre-exclusions [data-action=fermer]").innerHTML = icone("x");
document.addEventListener("mousedown", ev => {
  if (!$("#fenetre-exclusions").hidden && !ev.target.closest("#fenetre-exclusions, #filtres")) $("#fenetre-exclusions").hidden = true;
});

function appliquerFondReglages() {
  const f = R.fond;
  $("#voile").style.opacity = f.assombrir ?? 0.2;
  $("#photo").style.filter = f.flou ? `blur(${f.flou}px)` : "";
  $("#photo").classList.toggle("flou", !!f.flou);
  document.documentElement.style.setProperty("--largeur-credit", `${f.largeur_credit || 420}px`);
}

// Largeur de la légende réglée à la poignée (cadenas ouvert) : la taille posée par le navigateur devient le réglage.
// La poignée (coin bas droit) ne doit pas lancer le déplacement du module.
$("#credit").addEventListener("mousedown", ev => {
  const r = ev.currentTarget.getBoundingClientRect();
  if (deverrouille && ev.clientX > r.right - 18 && ev.clientY > r.bottom - 18) ev.currentTarget.closest(".module").draggable = false;
});
document.addEventListener("mouseup", () => {
  activerDeplacement();
  const credit = $("#credit");
  if (!credit.style.width) return;
  R.fond.largeur_credit = Math.round(credit.getBoundingClientRect().width);
  credit.style.width = "";
  changement();
});

async function changerPhoto(action) {
  fond(await poster("/api/fond/" + action));
}

for (const action of ["precedente", "pause", "suivante"]) {
  document.getElementById(action).addEventListener("click", () => changerPhoto(action));
}
// Nouvelle photo sur un onglet resté ouvert, seulement s'il est visible et hors pause.
setInterval(() => {
  const minutes = R?.fond?.changer_minutes;
  if (!minutes || pause || document.visibilityState !== "visible") return;
  if (Date.now() - (window.dernierChangement || 0) >= minutes * 60000) {
    window.dernierChangement = Date.now();
    changerPhoto("suivante");
  }
}, 30000);

// --- Déplacement des modules (cadenas) -------------------------------------------------------------
// Déverrouillé : glisser un module vers l'une des 9 zones ; l'endroit du dépôt dans la zone donne son alignement.

let deverrouille = false;

function majVerrou() {
  $("#verrou").innerHTML = icone(deverrouille ? "unlock" : "lock");
  $("#verrou").title = deverrouille ? "Verrouiller les modules" : "Déverrouiller pour déplacer les modules";
  $("#verrou").classList.toggle("actif", deverrouille);
  document.body.classList.toggle("edition", deverrouille);
  if (!deverrouille) { finGlisse(); $("#popup-module").hidden = true; popupModule = null; }
  activerDeplacement();
  placerRoues();
}

// --- Roue ⚙ de chaque module (verrou ouvert) et fenêtre flottante de ses réglages ----------------------
// La roue se place au-dessus du module s'il y a la place, sinon dessous, à gauche ou à droite. Un clic
// ouvre une fenêtre déplaçable (par son en-tête) avec seulement les réglages de ce module.
let popupModule = null;

function placerRoues() {
  const zone = $("#roues");
  zone.replaceChildren();
  if (!deverrouille) return;
  const T = 26, E = 6;
  for (const el of document.querySelectorAll("#scene .module")) {
    const r = el.getBoundingClientRect();
    if (!r.width) continue;
    const places = [
      [r.right - T, r.top - T - E], [r.right - T, r.bottom + E],
      [r.left - T - E, r.top], [r.right + E, r.top],
    ];
    const [x, y] = places.find(([x, y]) => x >= 2 && y >= 2 && x + T <= innerWidth - 2 && y + T <= innerHeight - 2)
      || [Math.min(r.right - T, innerWidth - T - 2), Math.max(2, r.top)];
    const b = document.createElement("button");
    b.type = "button";
    b.className = "roue-module";
    b.innerHTML = icone("settings");
    const m = R.modules.find(x => x.id === el.dataset.id);
    b.title = `Réglages : ${nomType(m?.type) || ""}${m?.reglages?.titre ? ` · ${m.reglages.titre}` : ""}`;
    Object.assign(b.style, { left: `${x}px`, top: `${y}px` });
    b.addEventListener("click", ev => { ev.stopPropagation(); ouvrirPopup(el.dataset.id, b); });
    zone.append(b);
  }
}

function ouvrirPopup(id, pres) {
  popupModule = id;
  const p = $("#popup-module");
  p.hidden = false;
  dessinerPopup();
  // Dernière position où la fenêtre a été posée, si la fenêtre du navigateur a la même largeur ;
  // sinon, près de la roue.
  let memo = null;
  try { memo = JSON.parse(localStorage.getItem("onglet-popup-position") || "null"); } catch { /* stockage indisponible */ }
  const w = p.offsetWidth, h = p.offsetHeight;
  if (memo && memo.largeur === innerWidth) {
    p.style.left = `${Math.max(0, Math.min(memo.x, innerWidth - w))}px`;
    p.style.top = `${Math.max(0, Math.min(memo.y, innerHeight - 40))}px`;
  } else if (pres) {
    const r = pres.getBoundingClientRect();
    p.style.left = `${Math.max(8, Math.min(r.left - w / 2, innerWidth - w - 8))}px`;
    p.style.top = `${Math.max(8, Math.min(r.bottom + 6, innerHeight - h - 8))}px`;
  }
}

function dessinerPopup() {
  const p = $("#popup-module");
  const m = popupModule && R.modules.find(x => x.id === popupModule);
  if (!m || p.hidden) { p.hidden = true; return; }
  const defilement = p.querySelector(".corps-popup")?.scrollTop || 0;
  p.innerHTML = `<div class="tete-popup" title="Glisser pour déplacer">${icone("settings")}<span>${nomType(m.type)}${m.reglages?.titre ? ` · ${echapper(m.reglages.titre)}` : ""}</span>
      <button class="petit" data-action="fermer-popup" title="Fermer">${icone("x")}</button></div>
    <div class="corps-popup"><div class="carte" data-module="${m.id}">${champsModule(m)}</div></div>`;
  p.querySelector(".corps-popup").scrollTop = defilement;
  // Déplacement par l'en-tête
  const tete = p.querySelector(".tete-popup");
  tete.addEventListener("pointerdown", ev => {
    if (ev.target.closest("button")) return;
    const r = p.getBoundingClientRect(), dx = ev.clientX - r.left, dy = ev.clientY - r.top;
    tete.setPointerCapture(ev.pointerId);
    const bouger = e => {
      p.style.left = `${Math.max(0, Math.min(e.clientX - dx, innerWidth - 60))}px`;
      p.style.top = `${Math.max(0, Math.min(e.clientY - dy, innerHeight - 40))}px`;
    };
    tete.addEventListener("pointermove", bouger);
    tete.addEventListener("pointerup", () => {
      tete.removeEventListener("pointermove", bouger);
      const r2 = p.getBoundingClientRect();
      try {
        localStorage.setItem("onglet-popup-position", JSON.stringify({ x: Math.round(r2.left), y: Math.round(r2.top), largeur: innerWidth }));
      } catch { /* stockage indisponible : position non retenue */ }
    }, { once: true });
  });
}
addEventListener("resize", () => placerRoues());

function activerDeplacement() {
  document.querySelectorAll(".module").forEach(m => { m.draggable = deverrouille; });
}

$("#verrou").addEventListener("click", () => { deverrouille = !deverrouille; majVerrou(); });

let glisse = null;
document.addEventListener("dragstart", ev => {
  const m = ev.target.closest?.(".module");
  if (!deverrouille || !m) return;
  glisse = m.dataset.id;
  m.classList.add("deplace");
  ev.dataTransfer.effectAllowed = "move";
  ev.dataTransfer.setData("text/plain", glisse);
});
// Aussi appelée au dépôt et au verrouillage : après un dépôt, les modules sont redessinés, l'élément
// glissé n'existe plus et « dragend » n'arrive pas.
function finGlisse() {
  document.querySelectorAll(".deplace, .survol").forEach(e => e.classList.remove("deplace", "survol"));
  $("#repere").hidden = true;
  glisse = null;
}
document.addEventListener("dragend", finGlisse);
// Le point de dépôt donne la zone (tiers de la fenêtre) et l'alignement (tiers de la zone), montré par
// #repere. Le module déplacé passe en tête de liste : posé en premier, il prend la place visée et ce
// sont les autres qui se décalent (en haut de sa pile s'il rejoint d'autres modules au même endroit).
const NOMS_V = ["haut", "milieu", "bas"], NOMS_H = ["gauche", "centre", "droite"];
function cibleDepot(ev) {
  const W = innerWidth, H = innerHeight;
  const cx = Math.min(8, Math.max(0, Math.floor(ev.clientX / W * 9))), cy = Math.min(8, Math.max(0, Math.floor(ev.clientY / H * 9)));
  return { position: `${NOMS_V[Math.floor(cy / 3)]}-${NOMS_H[Math.floor(cx / 3)]}`, alignement: `${NOMS_V[cy % 3]}-${NOMS_H[cx % 3]}`,
           x: cx * W / 9, y: cy * H / 9, w: W / 9, h: H / 9 };
}
document.addEventListener("dragover", ev => {
  if (!glisse) return;
  ev.preventDefault();
  const c = cibleDepot(ev), r = $("#repere");
  Object.assign(r.style, { left: `${c.x}px`, top: `${c.y}px`, width: `${c.w}px`, height: `${c.h}px` });
  r.hidden = false;
  document.querySelectorAll(".emplacement").forEach(e => e.classList.toggle("survol", e.dataset.position === c.position));
});
document.addEventListener("drop", ev => {
  if (!glisse) return;
  ev.preventDefault();
  const c = cibleDepot(ev), deplace = R.modules.find(m => m.id === glisse);
  R.modules = [deplace, ...R.modules.filter(m => m !== deplace)];
  Object.assign(deplace, { position: c.position, alignement: c.alignement });
  finGlisse();
  changement(true);
});
// Pendant l'édition, les clics ne suivent pas les liens.
document.addEventListener("click", ev => {
  if (deverrouille && ev.target.closest(".module")) ev.preventDefault();
}, true);

// --- Enregistrement -----------------------------------------------------------------------------

let minuterieSauvegarde = null;

// structure : la liste des modules a changé (ajout, suppression, ordre) → le panneau est redessiné.
function changement(structure = false, module = null) {
  module && !structure ? redessinerModule(module) : afficherModules(true);
  if (module && structure) redessinerModule(module);
  if (structure && !$("#panneau").hidden) dessinerPanneau();
  if (structure) dessinerPopup();  // fenêtre de réglages d'un module (ex. lien monté) : elle aussi à jour
  enregistrerBientot();
}

let enregistrementEnAttente = false;   // modification pas encore enregistrée : les réglages reçus attendent

function enregistrerBientot() {
  clearTimeout(minuterieSauvegarde);
  enregistrementEnAttente = true;
  minuterieSauvegarde = setTimeout(async () => {
    try { await poster("/api/onglet/reglages", R); } catch (e) { alert("Réglages non enregistrés : " + e.message); }
    enregistrementEnAttente = false;
  }, 400);
}

// Réglages enregistrés depuis un autre onglet (flux, sujet « onglet ») : appliqués ici, sauf pendant une
// modification dans cet onglet (cadenas ouvert, panneau ou fenêtre de module ouverts, enregistrement en attente).
function reglagesRecus(d) {
  if (!d || !R) return;
  if (enregistrementEnAttente || document.body.classList.contains("edition")
      || !$("#panneau").hidden || !$("#popup-module").hidden) return;
  const avant = R, json = JSON.stringify(avant);
  R = structuredClone(d.reglages);
  completerReglages();
  if (JSON.stringify(R) === json) { R = avant; return; }     // rien de neuf (ou notre propre enregistrement)
  afficherModules(true);
  appliquerFondReglages();
}

// Réglage du fond changé (source, collection, bascule) : enregistrer d'abord, pour que le service
// tire la photo suivante avec les nouveaux réglages.
async function sauverPuisChangerPhoto() {
  clearTimeout(minuterieSauvegarde);
  afficherModules(true);
  try { await poster("/api/onglet/reglages", R); } catch (e) { return alert("Réglages non enregistrés : " + e.message); }
  finally { enregistrementEnAttente = false; }
  changerPhoto("suivante");
}

// Bascule en ligne / locales (bas gauche), désactivée si la source est « locales » ou « aucun ».
function majBascule() {
  const f = R.fond, bloquee = f.source === "locales" || f.source === "aucun";
  const mode = f.source === "locales" ? "local" : f.mode || "distant";
  document.querySelectorAll("#bascule button").forEach(b => {
    b.classList.toggle("choisi", b.dataset.mode === mode);
    b.disabled = bloquee;
  });
  $("#bascule").title = bloquee ? "Source choisie dans les réglages : bascule désactivée" : "Photos en ligne ou images locales";
}
document.querySelectorAll("#bascule button").forEach(b => b.addEventListener("click", () => {
  if (R.fond.mode === b.dataset.mode) return;
  R.fond.mode = b.dataset.mode;
  sauverPuisChangerPhoto();
}));

// --- Panneau de réglages -------------------------------------------------------------------------

const POSITIONS = ["haut-gauche", "haut-centre", "haut-droite", "milieu-gauche", "milieu-centre",
                   "milieu-droite", "bas-gauche", "bas-centre", "bas-droite"];
const ouverts = new Set();  // modules dont les réglages sont dépliés

function champ(etiquette, html, aide = "") {
  return `<label>${etiquette}</label>${html}${aide ? `<p class="aide">${aide}</p>` : ""}`;
}

function dessinerPanneau() {
  dessinerPopup();
  const p = $("#panneau");
  const f = R.fond;
  p.innerHTML = `
    <div class="entete"><h2>Fond</h2><button class="petit" data-action="fermer" title="Fermer">${icone("x")}</button></div>
    <div class="carte">
      ${champ("Source", `<select data-fond="source">
        <option value="unsplash"${f.source === "unsplash" ? " selected" : ""}>Unsplash : une photo par onglet</option>
        <option value="bing"${f.source === "bing" ? " selected" : ""}>Bing : photos du jour</option>
        <option value="locales"${f.source === "locales" ? " selected" : ""}>Images locales uniquement</option>
        <option value="aucun"${f.source === "aucun" ? " selected" : ""}>Aucune photo</option></select>`,
        f.source === "locales" ? "La bascule en ligne / locales du bas de page est alors désactivée." : "")}
      ${f.source === "unsplash" ? champ("Collection Unsplash", `<div class="rangee"><input type="text" data-fond="collection" value="${echapper(f.collection || "")}" style="flex:1">
        <button class="bouton" data-action="collection-defaut" title="Collection officielle de Tabliss (1053828)">Par défaut</button></div>`,
        "Numéro de collection (dans son adresse unsplash.com/collections/<b>numéro</b>/…). Par défaut : 1053828, la collection officielle de Tabliss.") : ""}
      ${champ("Images locales", `<div class="rangee"><span data-info-images class="aide" style="flex:1;margin:0">…</span>
        <button class="bouton" data-action="ouvrir-images">${icone("folder")} Ouvrir le dossier</button></div>`,
        "Déposez-y vos photos : format paysage, au moins 1920 × 1080 px (idéalement 3840 × 2160 pour un écran haute densité), " +
        "en JPEG ou WebP, de préférence sous 5 Mo pour un affichage rapide. Les favoris (★) y sont aussi téléchargés.")}
      <label class="case"><input type="checkbox" data-fond="confirmer_suppression" ${f.confirmer_suppression !== false ? "checked" : ""}>
        Demander confirmation avant de supprimer une image locale</label>
      ${champ(`Assombrir : <span>${Math.round((f.assombrir ?? 0) * 100)} %</span>`, `<input type="range" min="0" max="0.8" step="0.05" data-fond="assombrir" value="${f.assombrir ?? 0.2}">`)}
      ${champ(`Flou : <span>${f.flou || 0} px</span>`, `<input type="range" min="0" max="20" step="1" data-fond="flou" value="${f.flou || 0}">`)}
      ${champ("Nouvelle photo sur un onglet ouvert, toutes les (minutes)", `<input type="number" min="0" max="1440" data-fond="changer_minutes" value="${f.changer_minutes ?? 15}">`, "0 : jamais.")}
    </div>

    <h2>Modules</h2>
    <div class="carte rangee">
      <select data-action="type-ajout">${Object.values(TYPES_MODULES).filter(d => !MODULES_FIXES.includes(d.type)).map(d => `<option value="${d.type}">${d.nom}</option>`).join("")}</select>
      <button class="bouton" data-action="ajouter-module">Ajouter</button>
    </div>
    ${R.modules.map((m, i) => carteModule(m, i)).join("")}

    <h2>CSS personnalisé</h2>
    <div class="carte">
      <textarea data-css spellcheck="false" placeholder=".mod-heure { font-weight: 300; }">${echapper(R.css || "")}</textarea>
      <p class="aide">Appliqué tel quel à la page. Classes utiles : <code>.mod-liens</code>, <code>.mod-heure</code>, <code>.mod-meteo</code>,
        <code>.mod-taches</code>, <code>.mod-supervision</code>, <code>.mod-connexion</code>, <code>.mod-photo-infos</code>, <code>#credit</code>, <code>.mod-photo-commandes</code>.</p>
    </div>

    <h2>Emplacements</h2>
    <div class="carte" data-emplacement="donnees">
      <div class="titre-carte"><span class="nom-fixe">Données</span></div>
      <p class="aide">Réglages de cette page, tâches, historique et état de la supervision.</p>
      <p class="chemin" data-chemin>…</p>
      <div class="rangee"><button class="bouton" data-action="emplacement-choisir">${icone("folder")} Changer…</button></div>
      <div class="choix"></div>
    </div>
    <div class="carte" data-emplacement="images">
      <div class="titre-carte"><span class="nom-fixe">Images locales</span></div>
      <p class="chemin" data-chemin>…</p>
      <div class="rangee">
        <button class="bouton" data-action="emplacement-choisir">${icone("folder")} Changer…</button>
        <button class="bouton" data-action="ouvrir-images">${icone("external-link")} Ouvrir</button>
      </div>
      <div class="choix"></div>
    </div>
    <p class="aide">Conseil : choisissez un dossier couvert par vos sauvegardes.</p>

    <h2>Réglages</h2>
    <div class="carte">
      ${champ("Thème de ce panneau", `<select data-theme-panneau>
        ${[["auto", "Comme le système"], ["clair", "Clair"], ["sombre", "Sombre"]].map(([v, n]) =>
          `<option value="${v}"${(R.theme_panneau || "auto") === v ? " selected" : ""}>${n}</option>`).join("")}</select>`)}
    </div>
    <div class="carte rangee">
      <button class="bouton" data-action="exporter">Exporter</button>
      <button class="bouton" data-action="importer">Importer</button>
      <button class="bouton danger" data-action="reinitialiser">Réinitialiser</button>
      <input type="file" accept="application/json,.json" data-fichier hidden>
    </div>
    <p class="aide">Enregistrés par le service de supervision : les mêmes dans tous les navigateurs.</p>`;
  fetch("/api/images").then(r => r.json()).then(i => {
    const info = p.querySelector("[data-info-images]");
    if (info) info.textContent = `${i.nombre} image${i.nombre > 1 ? "s" : ""} dans ${i.dossier}`;
  });
  fetch("/api/donnees").then(r => r.json()).then(d => {
    for (const quoi of ["donnees", "images"]) {
      const c = p.querySelector(`[data-emplacement="${quoi}"] [data-chemin]`);
      if (c) c.textContent = d[quoi];
    }
  });
}

// --- Changement d'emplacement des données ou des images --------------------------------------------
// 1. sélecteur de dossiers de Windows (ouvert par le service) ; 2. analyse du dossier choisi ; 3. choix
// proposé selon son contenu ; 4. le service applique puis redémarre, la page se recharge.

async function choisirEmplacement(carte) {
  const quoi = carte.dataset.emplacement, zone = carte.querySelector(".choix");
  zone.innerHTML = '<p class="aide">Choisissez le dossier dans la fenêtre de Windows (elle peut s\'ouvrir derrière le navigateur)…</p>';
  try {
    const { chemin } = await poster("/api/donnees/choisir", { quoi });
    if (!chemin) { zone.innerHTML = ""; return; }
    proposer(carte, quoi, await poster("/api/donnees/analyser", { quoi, chemin }));
  } catch (e) { zone.innerHTML = `<p class="aide erreur">${echapper(e.message)}</p>`; }
}

function proposer(carte, quoi, info) {
  const zone = carte.querySelector(".choix");
  const bouton = (action, texte, classe = "") => `<button class="bouton ${classe}" data-action="emplacement-appliquer" data-choix="${action}">${texte}</button>`;
  const annuler = '<button class="bouton" data-action="emplacement-annuler">Annuler</button>';
  let html = `<p class="chemin">${echapper(info.chemin)}</p>`;
  if (info.erreur) html += `<p class="aide erreur">${echapper(info.erreur)}</p>${annuler}`;
  else if (info.meme) html += `<p class="aide">C'est déjà l'emplacement actuel.</p>${annuler}`;
  else if (quoi === "donnees" && info.contient_donnees) {
    html += `<p class="aide">Ce dossier contient déjà des données de l'application.</p><div class="rangee">
      ${bouton("utiliser", "Utiliser ces données")}${bouton("remplacer", "Les remplacer par les actuelles", "danger")}${annuler}</div>
      <p class="aide">« Utiliser » : les données actuelles restent où elles sont. « Remplacer » : les fichiers du dossier sont gardés sous un autre nom (.avant-date).</p>`;
  } else if (quoi === "donnees") {
    html += `<p class="aide">Les données seront déplacées dans ce dossier${info.vide ? "" : " (les autres fichiers qu'il contient ne seront pas touchés)"}.</p>
      <div class="rangee">${bouton("deplacer", "Déplacer les données")}${annuler}</div>`;
  } else {
    html += `<p class="aide">${info.existe ? `${info.images} image${info.images > 1 ? "s" : ""} déjà dans ce dossier.` : "Le dossier sera créé."}</p>
      <div class="rangee">${bouton("fusionner", "Y déplacer mes images")}${bouton("utiliser", "L'utiliser tel quel")}${annuler}</div>
      <p class="aide">« Y déplacer » : vos images actuelles y sont ajoutées ; un nom déjà pris est renommé, rien n'est écrasé.</p>`;
  }
  zone.innerHTML = html;
  zone.dataset.chemin = info.chemin;
}

async function appliquerEmplacement(carte, action) {
  const quoi = carte.dataset.emplacement, zone = carte.querySelector(".choix");
  zone.querySelectorAll("button").forEach(b => { b.disabled = true; });
  try {
    const r = await poster("/api/donnees/appliquer", { quoi, chemin: zone.dataset.chemin, action });
    zone.innerHTML = `<p class="aide">${echapper(r.message)}<br>Redémarrage du service…</p>`;
    // Le service revient en quelques secondes : on recharge la page dès qu'il répond.
    await new Promise(ok => setTimeout(ok, 1500));
    for (let i = 0; i < 40; i++) {
      try { await fetch("/api/donnees"); location.reload(); return; } catch { await new Promise(ok => setTimeout(ok, 1000)); }
    }
    zone.innerHTML = '<p class="aide erreur">Le service ne répond plus : relancez-le depuis le menu Démarrer (raccourci Supervision).</p>';
  } catch (e) {
    zone.innerHTML = `<p class="aide erreur">${echapper(e.message)}</p>`;
  }
}

function carteModule(m, i) {
  const [tmin, tmax] = taillesType(m.type);
  const ouvert = ouverts.has(m.id);
  return `<div class="carte" data-module="${m.id}">
    <div class="titre-carte">
      <input type="checkbox" data-champ="actif" ${m.actif ? "checked" : ""} title="Afficher ce module">
      <button class="nom" data-action="deplier" title="Afficher les réglages du module">${nomType(m.type)}${m.reglages?.titre ? ` · ${echapper(m.reglages.titre)}` : ""}</button>
      <button class="petit" data-action="monter" title="Monter" ${i === 0 ? "disabled" : ""}>${icone("arrow-up")}</button>
      <button class="petit" data-action="descendre" title="Descendre" ${i === R.modules.length - 1 ? "disabled" : ""}>${icone("arrow-down")}</button>
      <button class="petit" data-action="deplier" title="Réglages du module">${icone(ouvert ? "chevron-up" : "settings")}</button>
      ${MODULES_FIXES.includes(m.type) ? "" : `<button class="petit" data-action="supprimer-module" title="Supprimer ce module">${icone("trash-2")}</button>`}
    </div>
    ${ouvert ? champsModule(m) : ""}
  </div>`;
}

function champsModule(m) {
  const [tmin, tmax] = taillesType(m.type);
  return `
      ${champ("Zone", `<div class="positions">${POSITIONS.map(p =>
        `<button data-position="${p}" title="${p}" class="${m.position === p ? "choisi" : ""}"></button>`).join("")}</div>`)}
      ${champ("Alignement dans la zone", `<div class="positions">${POSITIONS.map(p =>
        `<button data-alignement="${p}" title="${p}" class="${m.alignement === p ? "choisi" : ""}"></button>`).join("")}</div>`,
        "Plusieurs modules de même zone et même alignement s'empilent dans l'ordre de la liste. En cas de manque de place, le plus bas dans la liste cède ; un module déposé à la souris passe en tête de liste.")}
      ${champ(`Taille : <span>${m.taille} px</span>`, `<input type="range" min="${tmin}" max="${tmax}" data-champ="taille" value="${m.taille}">`)}
      ${champ(`Fond : <span>${Math.round(fondModule(m) * 100)} %</span>`, `<input type="range" min="0" max="0.9" step="0.05" data-champ="fond" value="${fondModule(m)}">`)}
      <label class="case"><input type="checkbox" data-champ="flou_fond" ${m.flou_fond === false ? "" : "checked"}> Flouter la photo derrière le fond</label>
      ${reglagesModule(m)}`;
}

function reglagesModule(m) {
  const r = m.reglages || {};
  if (m.type === "supervision") {
    const niveaux = { global: "État global seul", groupes: "Groupes", problemes: "Groupes et contrôles à regarder",
      cartes_problemes: "Cartes et contrôles à regarder", tout: "Tous les contrôles" };
    const groupes = dernierEtat ? dernierEtat.groupes.map(g => g.nom) : [];
    return `${champ("Affichage", `<select data-reglage="niveau">${Object.entries(niveaux).map(([v, n]) =>
        `<option value="${v}"${(r.niveau || "groupes") === v ? " selected" : ""}>${n}</option>`).join("")}</select>`)}
      ${champ("Groupes affichés", groupes.map(nom => `<label class="case"><input type="checkbox" data-groupe="${echapper(nom)}"
        ${(r.masques || []).includes(nom) ? "" : "checked"}> ${echapper(nom)}</label>`).join("") || '<p class="aide">Service injoignable.</p>',
        "Un groupe masqué ne compte pas non plus dans l'état global.")}
      <label class="case"><input type="checkbox" data-reglage="discret" ${r.discret ? "checked" : ""}> Réduire à une pastille quand tout va bien</label>
      ${champColonnes(r, "haut", "Colonnes des groupes (en haut)", "largeur_colonne", 10, 6, 24)}
      ${champColonnes(r, "bas", "Colonnes des contrôles à regarder (en bas)", "largeur_colonne_details", 12, 8, 40)}
      <p class="aide">Les colonnes s'appliquent quand la zone a une largeur réglée aux poignées ; les lignes trop
        longues passent à la ligne.</p>
      <p class="aide">Taille : verrou ouvert, poignée du milieu du bord droit pour la largeur (elle règle le nombre de
        colonnes) ; poignées du milieu des bords haut et bas pour la hauteur maximale (la hauteur suit le contenu
        jusque-là, puis la zone défile). Double-clic sur une poignée : automatique.</p>`;
  }
  return TYPES_MODULES[m.type]?.reglages?.(m) || "";
}

function moduleDe(el) {
  const carte = el.closest("[data-module]");
  return carte && R.modules.find(m => m.id === carte.dataset.module);
}

// Saisie : appliquée tout de suite à la page, sans redessiner le panneau (le curseur reste en place).
for (const cible of [$("#panneau"), $("#popup-module")]) cible.addEventListener("input", ev => {
  const t = ev.target, m = moduleDe(t);
  const valeur = t.type === "checkbox" ? t.checked : t.type === "range" || t.type === "number" ? Number(t.value) : t.value;
  const etiquette = t.previousElementSibling?.querySelector?.("span");
  if (t.dataset.fond) {
    R.fond[t.dataset.fond] = valeur;
    if (etiquette) etiquette.textContent = t.dataset.fond === "assombrir" ? `${Math.round(valeur * 100)} %` : `${valeur} px`;
    if (t.dataset.fond === "source") { dessinerPanneau(); sauverPuisChangerPhoto(); }
    else changement();
  } else if (t.dataset.themePanneau !== undefined) {
    R.theme_panneau = t.value;
    changement();
  } else if (t.dataset.css !== undefined) {
    R.css = t.value;
    changement();
  } else if (t.dataset.champ && m) {
    m[t.dataset.champ] = valeur;
    if (etiquette) etiquette.textContent = t.dataset.champ === "fond" ? `${Math.round(valeur * 100)} %` : `${valeur} px`;
    const el = t.dataset.champ === "actif" ? null : elementModule(m);
    if (el) { styleModule(el, m); placerBientot(); enregistrerBientot(); }   // taille, fond, flou : rien à reconstruire
    else changement();
  } else if (t.dataset.reglage === "niveau" && m) {
    changerNiveau(m.reglages, valeur);
    changement(false, m);
    dessinerPanneau();
  } else if (t.dataset.reglage && m) {
    m.reglages[t.dataset.reglage] = valeur;
    const libelle = t.previousElementSibling?.querySelector?.("span") || t.previousElementSibling?.matches?.("label") && t.previousElementSibling.querySelector("span");
    if (libelle && t.dataset.reglage.startsWith("largeur_colonne")) libelle.textContent = `${valeur} car.`;
    changement(false, m);
    if (/^colonnes_(haut|bas)$/.test(t.dataset.reglage)) dessinerPanneau();
  } else if (t.dataset.groupe !== undefined && m) {
    const masques = new Set(m.reglages.masques || []);
    t.checked ? masques.delete(t.dataset.groupe) : masques.add(t.dataset.groupe);
    m.reglages.masques = [...masques];
    changement(false, m);
  } else if (m) {
    TYPES_MODULES[m.type]?.saisie?.(t, m);
  }
});

// Collection Unsplash modifiée : nouvelle photo une fois la saisie terminée.
for (const cible of [$("#panneau"), $("#popup-module")]) cible.addEventListener("change", ev => {
  if (ev.target.dataset.fond === "collection") sauverPuisChangerPhoto();
});

for (const cible of [$("#panneau"), $("#popup-module")]) cible.addEventListener("click", async ev => {
  const b = ev.target.closest("button[data-action], button[data-position], button[data-alignement]");
  if (!b) return;
  const m = moduleDe(b);
  const a = b.dataset.action;
  if (b.dataset.position && m) { m.position = m.alignement = b.dataset.position; changement(); dessinerPanneau(); return; }
  if (b.dataset.alignement && m) { m.alignement = b.dataset.alignement; changement(); dessinerPanneau(); return; }
  if (a === "fermer") { $("#panneau").hidden = true; return; }
  if (a === "fermer-popup") { $("#popup-module").hidden = true; popupModule = null; return; }
  if (a === "collection-defaut") {
    R.fond.collection = "1053828";
    dessinerPanneau();
    return sauverPuisChangerPhoto();
  }
  if (a === "ouvrir-images") return poster("/api/images/ouvrir");
  if (a === "emplacement-choisir") return choisirEmplacement(b.closest("[data-emplacement]"));
  if (a === "emplacement-appliquer") return appliquerEmplacement(b.closest("[data-emplacement]"), b.dataset.choix);
  if (a === "emplacement-annuler") { b.closest(".choix").innerHTML = ""; return; }
  if (a === "deplier") { ouverts.has(m.id) ? ouverts.delete(m.id) : ouverts.add(m.id); dessinerPanneau(); return; }
  if (a === "monter" || a === "descendre") {
    const i = R.modules.indexOf(m), j = a === "monter" ? i - 1 : i + 1;
    [R.modules[i], R.modules[j]] = [R.modules[j], R.modules[i]];
    return changement(true);
  }
  if (a === "supprimer-module") {
    if (!confirm(`Supprimer le module « ${nomType(m.type)} » ?`)) return;
    R.modules = R.modules.filter(x => x !== m);
    return changement(true);
  }
  if (a === "ajouter-module") {
    const type = $("#panneau [data-action=type-ajout]").value;
    const id = `${type}-${Date.now().toString(36)}`;
    R.modules.push({ id, type, actif: true, position: "milieu-centre", ...structuredClone(TYPES_MODULES[type].defaut) });
    ouverts.add(id);
    return changement(true);
  }
  const action = m && TYPES_MODULES[m.type]?.actions?.[a];
  if (action) return action(b, m);
  if (a === "exporter") {
    const lien = document.createElement("a");
    lien.href = URL.createObjectURL(new Blob([JSON.stringify(R, null, 2)], { type: "application/json" }));
    lien.download = `nouvel-onglet-${new Date().toISOString().slice(0, 10)}.json`;
    lien.click();
    return;
  }
  if (a === "importer") return $("#panneau [data-fichier]").click();
  if (a === "reinitialiser") {
    if (!confirm("Revenir aux réglages de départ (config.toml) ? Les modifications faites ici seront perdues.")) return;
    R = await poster("/api/onglet/reinitialiser");
    afficherModules();
    dessinerPanneau();
  }
});

for (const cible of [$("#panneau"), $("#popup-module")]) cible.addEventListener("change", async ev => {
  if (ev.target.dataset.fichier === undefined) return;
  const fichier = ev.target.files[0];
  if (!fichier) return;
  try {
    R = await poster("/api/onglet/reglages", JSON.parse(await fichier.text()));
    afficherModules();
    dessinerPanneau();
  } catch (e) { alert("Import impossible : " + e.message); }
});

$("#ouvrir-reglages").innerHTML = icone("settings");
$("#ouvrir-reglages").addEventListener("click", () => {
  const p = $("#panneau");
  p.hidden = !p.hidden;
  if (!p.hidden) dessinerPanneau();
});
// Un clic hors du panneau le ferme. Un clic dans le panneau peut le redessiner : l'élément cliqué n'est
// alors plus dans la page (isConnected), ce n'est pas un clic à l'extérieur.
document.addEventListener("click", ev => {
  const p = $("#panneau");
  if (p.hidden || !ev.target.isConnected || ev.target.closest("#panneau, #ouvrir-reglages, #choix-icone")) return;
  p.hidden = true;
});
// Même chose pour la fenêtre flottante des réglages d'un module (sa roue l'ouvre sans passer par ici).
document.addEventListener("click", ev => {
  const p = $("#popup-module");
  if (p.hidden || !ev.target.isConnected || ev.target.closest("#popup-module, .roue-module, #choix-icone")) return;
  p.hidden = true;
  popupModule = null;
});
document.addEventListener("keydown", ev => {
  if (ev.key === "Escape") for (const s of ["#panneau", "#choix-icone", "#fenetre-exclusions", "#popup-module"]) $(s).hidden = true;
});

// --- Démarrage ------------------------------------------------------------------------------------

// Fichiers page.js et page.css des modules actifs ; un fichier qui ne se charge pas n'empêche pas la page de s'afficher.
async function chargerModulesPage() {
  const pages = await fetch("/api/onglet/pages").then(r => r.json());
  const charge = (el, parent) => new Promise(ok => { el.onload = el.onerror = ok; parent(el); });
  await Promise.all(pages.filter(p => p.css).map(p => charge(Object.assign(document.createElement("link"), { rel: "stylesheet", href: p.css }),
                                                              el => $("#css-perso").before(el))));     // le CSS personnalisé reste le dernier
  for (const p of pages.filter(p => p.js)) {
    await charge(Object.assign(document.createElement("script"), { src: p.js }), el => document.head.append(el));
  }
}

async function demarrer() {
  majVerrou();
  await chargerModulesPage();
  const onglet = await fetch("/api/onglet").then(r => r.json());
  R = onglet.reglages;
  await Promise.all(Object.values(TYPES_MODULES).map(d => Promise.resolve().then(() => d.charger?.()).catch(() => {})));
  afficherModules();
  fond(onglet.fond_image);
  window.dernierChangement = Date.now();
  Flux.abonner("onglet", reglagesRecus);
  for (const d of Object.values(TYPES_MODULES)) d.pret?.();
}

demarrer();
