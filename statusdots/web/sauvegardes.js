"use strict";
// Vue « Sauvegardes » (sauvegardes.toml, reçu dans etat.page.sauvegardes) : le matériel imbriqué (lieu,
// machine, disque, volume), les données qui comptent, et les flux qui les copient. Trois présentations :
//   Schéma : les volumes reliés par des flèches, colorées selon la pastille du flux ; un clic sur une
//            donnée, un volume, un disque, une machine ou une flèche met en avant ce qui le concerne et
//            l'explique à droite.
//   Flux   : le tableau de tous les flux (de, vers, outil, rythme, conservation, chiffrement).
//   3-2-1  : pour chaque donnée, ses exemplaires, supports, copie hors de la maison et historique.
// Utilise les fonctions de app.js (el, grandeIcone, ORDRE, LIBELLES), appelées après le chargement.

let ongletSauv = "schema";
try { ongletSauv = localStorage.getItem("supervision-sauvegardes") || "schema"; } catch { /* stockage indisponible */ }
ongletSauv = new URLSearchParams(location.search).get("sauv") || ongletSauv;  // lien direct : /?vue=sauvegardes&sauv=321
let selSauv = null;  // { type: "donnee" | "flux" | "volume" | "disque" | "machine", id }
{ // lien direct vers une sélection : &sel=donnee:coffre
  const [type, id] = (new URLSearchParams(location.search).get("sel") || "").split(":");
  if (id && ["donnee", "flux", "volume", "disque", "machine"].includes(type)) selSauv = { type, id };
}

const MODES = {
  sauvegarde: "sauvegarde avec historique", copie: "copie des dernières versions", synchro: "synchronisation (sans versions)",
  git: "dépôt git (historique complet)", miroir: "miroir git",
};

// Index de la description : machines, disques, volumes par id ; lieu d'un volume ; flux par donnée.
function indexer(s) {
  const par = liste => new Map((liste || []).map(x => [x.id, x]));
  const ix = { machines: par(s.machine), disques: par(s.disque), volumes: par(s.volume), donnees: par(s.donnee),
               flux: s.flux || [], lieux: s.lieu || [] };
  ix.disqueDe = v => ix.disques.get(ix.volumes.get(v)?.disque);
  ix.machineDe = v => ix.machines.get(ix.disqueDe(v)?.machine);
  ix.horsMaison = v => (ix.machineDe(v)?.lieu || "maison") !== "maison";
  return ix;
}

// Pastilles : la clé telle quelle, ou avec / sans « distant/ » (page du PC ou du serveur).
function pastillesSauv(etat) {
  const m = new Map(etat.groupes.flatMap(g => g.controles).map(c => [c.cle, c]));
  return cle => m.get(cle) || m.get("distant/" + cle) || m.get(cle.replace(/^distant\//, ""));
}
const pireSauv = etats => etats.sort((a, b) => ORDRE.indexOf(b) - ORDRE.indexOf(a))[0] || "inconnu";
function etatFlux(f, trouver) {
  const cs = (f.pastilles || []).map(trouver).filter(Boolean);
  return { etat: cs.length ? pireSauv(cs.map(c => c.etat)) : "inconnu", controles: cs };
}

// Règle 3-2-1 d'une donnée : exemplaires (volumes distincts), supports (disques), hors de la maison,
// historique (au moins un flux qui n'est pas une simple synchro).
function analyser(d, ix) {
  const flux = ix.flux.filter(f => (f.donnees || []).includes(d.id));
  const volumes = [...new Set([d.volume, ...flux.map(f => f.vers)])];
  const supports = new Set(volumes.map(v => ix.disqueDe(v)?.id).filter(Boolean)).size;
  const hors = volumes.some(v => ix.horsMaison(v));
  const historique = flux.some(f => f.mode !== "synchro");
  const manques = [];
  if (volumes.length < 3) manques.push(`${volumes.length} exemplaire${volumes.length > 1 ? "s" : ""} sur 3`);
  if (supports < 2) manques.push("un seul support");
  if (!hors) manques.push("rien hors de la maison");
  if (!historique) manques.push("pas d'historique");
  // hors_regle = "raison" : donnée sans enjeu (en sommeil, se reconstruit) ; ses manques ne comptent pas.
  if (d.hors_regle) return { flux, volumes, supports, hors, historique, manques: [], etat: "ok", horsRegle: d.hors_regle };
  const etat = volumes.length < 2 ? "critique" : manques.length ? "attention" : "ok";
  return { flux, volumes, supports, hors, historique, manques, etat };
}

function construireSauvegardes(etat) {
  const zone = document.getElementById("sauvegardes");
  const s = etat.page?.sauvegardes;
  if (!s) { zone.replaceChildren(el("p", "discret", "Pas de description des sauvegardes (sauvegardes.toml absent).")); return; }
  const ix = indexer(s), trouver = pastillesSauv(etat);
  const analyses = new Map([...ix.donnees.values()].map(d => [d.id, analyser(d, ix)]));
  const fiche = f => f && etat.page.fiches ? etat.page.fiches + encodeURIComponent(f) : null;
  const ctx = { ix, trouver, analyses, fiche, etat };
  ctxSauv = ctx;

  // Barre : présentations, puis le bilan 3-2-1 en une ligne.
  const barre = el("div", "barre-sauv");
  const choix = el("div", "vues");
  for (const [id, nom] of [["schema", "Schéma"], ["flux", "Flux"], ["321", "Règle 3-2-1"]]) {
    const b = el("button", id === ongletSauv ? "choisi" : "", nom);
    b.type = "button";
    b.addEventListener("click", () => {
      ongletSauv = id;
      try { localStorage.setItem("supervision-sauvegardes", id); } catch { /* idem */ }
      construireSauvegardes(dernier);
    });
    choix.append(b);
  }
  const bilan = el("p", "discret bilan-sauv");
  const n = e => [...analyses.values()].filter(a => a.etat === e).length;
  bilan.append(`${analyses.size} données : `, el("span", "compte-321 ok", `${n("ok")} conformes`), ", ",
    el("span", "compte-321 attention", `${n("attention")} à améliorer`), ", ",
    el("span", "compte-321 critique", `${n("critique")} en un seul exemplaire`), ` · ${ix.flux.length} flux`);
  barre.append(choix, bilan);

  const corps = ongletSauv === "flux" ? tableauFlux(ctx) : ongletSauv === "321" ? tableau321(ctx) : schemaSauv(ctx);
  zone.replaceChildren(barre, corps);
  if (ongletSauv === "schema") requestAnimationFrame(() => tracerFlux(ctx));
}

// --- Schéma -------------------------------------------------------------------------------------------

function schemaSauv(ctx) {
  const { ix, trouver } = ctx;
  const cadre = el("div", "schema-sauv");
  const plan = el("div", "plan-sauv");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.classList.add("fleches-sauv");
  plan.append(svg);
  for (const lieu of ix.lieux) {
    const machines = [...ix.machines.values()].filter(m => (m.lieu || "maison") === lieu.id);
    if (!machines.length) continue;
    const bloc = el("section", "lieu-sauv " + (lieu.id === "maison" ? "maison" : "dehors"));
    bloc.append(el("h3", "", lieu.nom));
    // Colonnes de machines (champ colonne, sinon une par machine) : les flèches passent entre elles.
    const grille = el("div", "machines-sauv"), colonnes = new Map();
    machines.forEach((m, i) => {
      const k = m.colonne ?? 100 + i;
      if (!colonnes.has(k)) colonnes.set(k, el("div", "colonne-sauv"));
    });
    [...colonnes.keys()].sort((a, b) => a - b).forEach(k => grille.append(colonnes.get(k)));
    for (const [i, m] of machines.entries()) {
      const carte = el("div", "machine-sauv");
      const tete = el("div", "tete-machine-sauv"), titres = el("div", "titres-noeud");
      titres.append(el("strong", "", m.nom));
      if (m.sous_titre) titres.append(el("small", "discret", m.sous_titre));
      tete.append(grandeIcone(m.icone), titres);
      cliquable(tete, "machine", m.id, ctx);
      carte.append(tete);
      for (const d of [...ix.disques.values()].filter(x => x.machine === m.id)) {
        const disque = el("div", "disque-sauv");
        const td = el("div", "tete-disque-sauv");
        const p = d.pastille && trouver(d.pastille);
        td.append(el("span", "pastille " + (p ? p.etat : "inconnu")), el("span", "", d.nom));
        if (!p) td.firstChild.classList.add("sans");
        if (d.detail) td.title = d.detail;
        cliquable(td, "disque", d.id, ctx);
        disque.append(td);
        const materiel = [d.connectique, d.support, d.taille].filter(Boolean).join(" · ");
        if (materiel || d.role) {
          const badges = el("div", "badges-disque");
          if (materiel) badges.append(el("span", "badge-sauv", materiel));
          if (d.role) badges.append(el("span", "badge-sauv role", d.role));
          disque.append(badges);
        }
        for (const v of [...ix.volumes.values()].filter(x => x.disque === d.id)) disque.append(volumeSauv(v, ctx));
        carte.append(disque);
      }
      colonnes.get(m.colonne ?? 100 + i).append(carte);
    }
    bloc.append(grille);
    plan.append(bloc);
  }
  const info = el("aside", "info-sauv");
  remplirInfo(info, ctx);
  cadre.append(plan, info);
  return cadre;
}

// En-tête de machine ou de disque : sélectionnable à la souris et au clavier.
function cliquable(e, type, id, ctx) {
  e.classList.add("selectionnable");
  e.dataset.sel = type + ":" + id;
  e.tabIndex = 0;
  e.setAttribute("role", "button");
  e.addEventListener("click", () => choisirSauv(type, id, ctx));
  e.addEventListener("keydown", ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); choisirSauv(type, id, ctx); } });
}

// Volumes d'une machine, d'un disque ou d'un volume sélectionné.
function volumesDe(type, id, ix) {
  const vols = [...ix.volumes.values()];
  if (type === "volume") return [id];
  if (type === "disque") return vols.filter(v => v.disque === id).map(v => v.id);
  return vols.filter(v => ix.disques.get(v.disque)?.machine === id).map(v => v.id);
}

function volumeSauv(v, ctx) {
  const { ix, analyses } = ctx;
  const b = el("div", "volume-sauv");
  b.dataset.vol = v.id;
  const tete = el("button", "tete-volume-sauv");
  tete.type = "button";
  const p = v.pastille && ctx.trouver(v.pastille);
  if (p) tete.append(el("span", "pastille " + p.etat));
  tete.append(el("span", "nom-volume", v.nom));
  tete.title = v.detail || "";
  tete.addEventListener("click", () => choisirSauv("volume", v.id, ctx));
  b.append(tete);
  if (v.couche) b.append(el("small", "couche-volume", v.couche));
  if (v.detail) b.append(el("small", "discret detail-volume", v.detail));
  // Données dont l'original est ici : une puce colorée selon la règle 3-2-1.
  const origines = [...ix.donnees.values()].filter(d => d.volume === v.id);
  if (origines.length) {
    const puces = el("div", "puces-sauv");
    for (const d of origines) {
      const a = analyses.get(d.id);
      const pu = el("button", "puce-donnee " + a.etat, d.nom);
      pu.type = "button";
      pu.dataset.donnee = d.id;
      pu.title = `${d.nom} : ${a.horsRegle ? "hors règle, " + a.horsRegle : a.manques.length ? a.manques.join(", ") : "règle 3-2-1 respectée"}`;
      pu.addEventListener("click", e => { e.stopPropagation(); choisirSauv("donnee", d.id, ctx); });
      puces.append(pu);
    }
    b.append(puces);
  }
  return b;
}

// Un clic ailleurs que sur un élément du schéma (vide, page, autre cadre) ou Échap : plus de sélection.
// Le panneau d'explication garde la sienne (ses liens en changent).
let ctxSauv = null;
const deselectionner = () => {
  if (!selSauv || !ctxSauv) return;
  selSauv = null;
  appliquerSelection(ctxSauv);
  remplirInfo(document.querySelector("#sauvegardes .info-sauv"), ctxSauv);
};
document.addEventListener("click", e => {
  if (vue !== "sauvegardes" || ongletSauv !== "schema") return;
  if (!e.target.closest(".tete-volume-sauv, .selectionnable, .puce-donnee, .fleche-sauv, .info-sauv, .barre-sauv")) deselectionner();
});
document.addEventListener("keydown", e => { if (e.key === "Escape" && vue === "sauvegardes") deselectionner(); });

function choisirSauv(type, id, ctx) {
  selSauv = selSauv && selSauv.type === type && selSauv.id === id ? null : { type, id };
  appliquerSelection(ctx);
  remplirInfo(document.querySelector("#sauvegardes .info-sauv"), ctx);
}

// Ce que la sélection concerne : flux, volumes et donnée mis en avant, le reste estompé.
function concernes(ctx) {
  const { ix, analyses } = ctx;
  if (!selSauv) return null;
  if (selSauv.type === "donnee") {
    const a = analyses.get(selSauv.id);
    return { flux: new Set(a.flux.map(f => f.id)), volumes: new Set(a.volumes), donnee: selSauv.id };
  }
  if (selSauv.type === "flux") {
    const f = ix.flux.find(x => x.id === selSauv.id);
    return { flux: new Set([f.id]), volumes: new Set([f.de, f.vers]) };
  }
  const ici = new Set(volumesDe(selSauv.type, selSauv.id, ix));
  const fl = ix.flux.filter(f => ici.has(f.de) || ici.has(f.vers));
  return { flux: new Set(fl.map(f => f.id)), volumes: new Set([...ici, ...fl.flatMap(f => [f.de, f.vers])]) };
}

function appliquerSelection(ctx) {
  const c = concernes(ctx), zone = document.querySelector("#sauvegardes .schema-sauv");
  if (!zone) return;
  zone.classList.toggle("avec-selection", !!c);
  zone.querySelectorAll("[data-vol]").forEach(e => {
    e.classList.toggle("concerne", !!c && c.volumes.has(e.dataset.vol));
    e.classList.toggle("choisi", !!selSauv && selSauv.type === "volume" && selSauv.id === e.dataset.vol);
  });
  zone.querySelectorAll("[data-sel]").forEach(e =>
    e.classList.toggle("choisi", !!selSauv && e.dataset.sel === selSauv.type + ":" + selSauv.id));
  zone.querySelectorAll("[data-flux]").forEach(e => e.classList.toggle("concerne", !!c && c.flux.has(e.dataset.flux)));
  zone.querySelectorAll(".puce-donnee").forEach(e => e.classList.toggle("choisi", !!c && c.donnee === e.dataset.donnee));
}

// Flèches : de volume à volume. Côté de sortie et d'entrée selon la position relative ; plusieurs flux
// sur un même côté d'un volume sont répartis sur sa hauteur ; deux volumes dans la même colonne sont
// reliés par une boucle sur la droite.
function tracerFlux(ctx) {
  const { ix, trouver } = ctx;
  const plan = document.querySelector("#sauvegardes .plan-sauv");
  if (!plan) return;
  const svg = plan.querySelector("svg.fleches-sauv");
  const base = plan.getBoundingClientRect();
  svg.setAttribute("width", plan.scrollWidth);
  svg.setAttribute("height", plan.scrollHeight);
  const boite = id => {
    const e = plan.querySelector(`[data-vol="${CSS.escape(id)}"]`);
    if (!e) return null;
    const r = e.getBoundingClientRect();
    return { g: r.left - base.left, d: r.right - base.left, h: r.top - base.top, b: r.bottom - base.top };
  };
  // Côtés : pour chaque extrémité, « g » ou « d » ; puis répartition sur la hauteur.
  const traces = [];
  for (const f of ix.flux) {
    const a = boite(f.de), b = boite(f.vers);
    if (!a || !b) continue;
    const ca = (a.g + a.d) / 2, cb = (b.g + b.d) / 2;
    const meme = Math.abs(ca - cb) < 40;
    const sa = meme ? "d" : cb > ca ? "d" : "g", sb = meme ? "d" : cb > ca ? "g" : "d";
    traces.push({ f, a, b, sa, sb, meme });
  }
  const parCote = new Map();
  const noter = (vol, cote, t, bout) => {
    const k = vol + "|" + cote;
    if (!parCote.has(k)) parCote.set(k, []);
    parCote.get(k).push([t, bout]);
  };
  for (const t of traces) { noter(t.f.de, t.sa, t, "ya"); noter(t.f.vers, t.sb, t, "yb"); }
  for (const [k, liste] of parCote) {
    const [vol] = k.split("|"), r = boite(vol);
    // Ordre vertical : selon la hauteur de l'autre extrémité, pour limiter les croisements.
    liste.sort((x, y) => (x[1] === "ya" ? x[0].b.h : x[0].a.h) - (y[1] === "ya" ? y[0].b.h : y[0].a.h));
    const haut = r.h + 10, bas = Math.max(r.h + 12, r.b - 8);
    liste.forEach(([t, bout], i) => { t[bout] = liste.length === 1 ? (r.h + Math.min(r.b, r.h + 40)) / 2 : haut + (bas - haut) * i / (liste.length - 1); });
  }
  const ns = "http://www.w3.org/2000/svg";
  const defs = document.createElementNS(ns, "defs");
  for (const e of ["ok", "inconnu", "attention", "critique"]) {
    const m = document.createElementNS(ns, "marker");
    Object.entries({ id: "pointe-" + e, viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: "auto-start-reverse" })
      .forEach(([k, v]) => m.setAttribute(k, v));
    const p = document.createElementNS(ns, "path");
    p.setAttribute("d", "M0,0 L10,5 L0,10 z");
    p.setAttribute("class", "pointe-sauv " + e);
    m.append(p);
    defs.append(m);
  }
  svg.replaceChildren(defs);
  traces.forEach((t, i) => {
    const { f, a, b } = t;
    const xa = t.sa === "d" ? a.d : a.g, xb = t.sb === "d" ? b.d : b.g;
    const ecart = t.meme ? 36 + (i % 4) * 10 : Math.max(40, Math.abs(xb - xa) / 2.4);
    const c1 = xa + (t.sa === "d" ? ecart : -ecart), c2 = xb + (t.sb === "d" ? ecart : -ecart);
    const d = `M${xa},${t.ya} C${c1},${t.ya} ${c2},${t.yb} ${xb},${t.yb}`;
    const { etat } = etatFlux(f, trouver);
    const g = document.createElementNS(ns, "g");
    g.dataset.flux = f.id;
    g.setAttribute("class", "fleche-sauv " + etat + (f.mode === "synchro" ? " synchro" : "") + (f.a_verifier ? " a-verifier" : ""));
    const zone = document.createElementNS(ns, "path");  // large et invisible : plus facile à viser
    zone.setAttribute("d", d);
    zone.setAttribute("class", "zone-fleche");
    const trait = document.createElementNS(ns, "path");
    trait.setAttribute("d", d);
    trait.setAttribute("class", "trait-fleche");
    trait.setAttribute("marker-end", `url(#pointe-${etat})`);
    if (f.mode === "synchro") trait.setAttribute("marker-start", `url(#pointe-${etat})`);
    const titre = document.createElementNS(ns, "title");
    titre.textContent = `${f.nom} : ${f.outil}, ${f.rythme || ""}`;
    g.append(titre, zone, trait);
    g.addEventListener("click", () => choisirSauv("flux", f.id, ctx));
    svg.append(g);
  });
  appliquerSelection(ctx);
}

// Fiche d'un disque ou d'un volume dans le panneau : les champs renseignés dans sauvegardes.toml.
const CHAMPS_DISQUE = [["connectique", "Connectique"], ["support", "Support"], ["taille", "Taille"], ["role", "Rôle"]];
const CHAMPS_VOLUME = [["couche", "Couche"], ["montage", "Monté"], ["invites", "Invités"], ["contenu", "Contenu"],
  ["outils", "Écrit par"], ["protection", "Protégé par"]];
function ficheSauv(o, champs) {
  const dl = el("dl", "fiche-sauv");
  for (const [k, titre] of champs) {
    const v = o[k];
    if (!v || (Array.isArray(v) && !v.length)) continue;
    const dd = el("dd");
    if (Array.isArray(v)) {
      const ul = el("ul");
      ul.append(...v.map(x => el("li", "", x)));
      dd.append(ul);
    } else dd.textContent = v;
    dl.append(el("dt", "", titre), dd);
  }
  return dl;
}

// Détail d'une pastille (vues Liste et Schéma) : si c'est celle d'un disque ou d'un volume de
// sauvegardes.toml, sa fiche (et celles des volumes d'un disque). Clés avec ou sans « distant/ ».
function ficheMateriel(cle, etat) {
  const s = etat?.page?.sauvegardes;
  if (!s) return null;
  const meme = p => p && (p === cle || p === "distant/" + cle || "distant/" + p === cle);
  const b = el("div", "materiel-detail");
  const d = (s.disque || []).find(x => meme(x.pastille));
  if (d) {
    b.append(ficheSauv(d, CHAMPS_DISQUE));
    for (const v of (s.volume || []).filter(x => x.disque === d.id)) b.append(el("strong", "", v.nom), ficheSauv(v, CHAMPS_VOLUME));
    return b;
  }
  const v = (s.volume || []).find(x => meme(x.pastille));
  if (!v) return null;
  b.append(ficheSauv(v, CHAMPS_VOLUME));
  return b;
}

// Panneau de droite : explication de la sélection, ou légende et données à risque.
function remplirInfo(info, ctx) {
  if (!info) return;
  const { ix, analyses, trouver } = ctx;
  const nomVol = v => `${ix.machineDe(v)?.nom || ""} · ${ix.volumes.get(v)?.nom || v}`;
  if (!selSauv) {
    const pires = [...ix.donnees.values()].filter(d => analyses.get(d.id).etat !== "ok")
      .sort((x, y) => ORDRE.indexOf(analyses.get(y.id).etat) - ORDRE.indexOf(analyses.get(x.id).etat) || !!y.essentielle - !!x.essentielle);
    const l = el("ul", "liste-sauv");
    l.append(...pires.slice(0, 8).map(d => {
      const li = el("li"), a = analyses.get(d.id), b = el("button", "lien-sauv", d.nom);
      b.type = "button";
      b.addEventListener("click", () => choisirSauv("donnee", d.id, ctx));
      li.append(el("span", "pastille " + a.etat), b, el("small", "discret", " " + a.manques.join(", ")));
      return li;
    }));
    info.replaceChildren(el("h3", "", "Lire le schéma"),
      el("p", "discret", "Chaque flèche est un flux de copie, colorée selon sa pastille (gris : non surveillé). Pointillés : synchronisation, sans historique. Les puces sont les données dont l'original est dans ce volume, colorées selon la règle 3-2-1."),
      el("p", "discret", "Cliquer sur une donnée, un volume ou une flèche pour voir son chemin."),
      el("h3", "", "Données à améliorer"), l);
    return;
  }
  const blocs = [];
  if (selSauv.type === "donnee") {
    const d = ix.donnees.get(selSauv.id), a = analyses.get(d.id);
    blocs.push(el("h3", "", d.nom));
    if (d.detail) blocs.push(el("p", "discret", d.detail));
    blocs.push(verdict321(a));
    const l = el("ol", "liste-sauv");
    l.append(el("li", "", `Original : ${nomVol(d.volume)}`));
    for (const f of a.flux)
      l.append(el("li", f.vers === d.volume ? "discret" : "", `${nomVol(f.vers)} : ${f.nom} (${f.outil}, ${f.rythme || "?"})${f.vers === d.volume ? ", même volume que l'original" : ""}`));
    blocs.push(el("h4", "", "Exemplaires"), l);
  } else if (selSauv.type === "flux") {
    blocs.push(...detailFlux(ix.flux.find(f => f.id === selSauv.id), ctx));
  } else {
    // Volume, disque ou machine : les flux qui sortent de ses volumes, qui y entrent, ou qui restent dedans.
    const { type, id } = selSauv;
    const objet = type === "volume" ? ix.volumes.get(id) : type === "disque" ? ix.disques.get(id) : ix.machines.get(id);
    blocs.push(el("h3", "", type === "volume" ? nomVol(id) : type === "disque" ? `${ix.machines.get(objet.machine)?.nom} · ${objet.nom}` : objet.nom));
    if (objet.detail || objet.sous_titre) blocs.push(el("p", "discret", objet.detail || objet.sous_titre));
    const ici = new Set(volumesDe(type, id, ix));
    // Du matériel aux usages : le disque (connectique, rôle), puis chaque volume (couche, montage,
    // invités, contenu, outils qui y écrivent).
    if (type === "disque") {
      blocs.push(ficheSauv(objet, CHAMPS_DISQUE));
      for (const v of ici) {
        const vol = ix.volumes.get(v), b = el("button", "lien-sauv titre-fiche-volume", vol.nom);
        b.type = "button";
        b.addEventListener("click", () => choisirSauv("volume", v, ctx));
        const h = el("h4");
        h.append(b);
        blocs.push(h, ficheSauv(vol, CHAMPS_VOLUME));
      }
    } else if (type === "volume") {
      const d = ix.disques.get(objet.disque);
      blocs.push(el("p", "discret", `Sur ${d.nom}` + (d.connectique ? ` (${[d.connectique, d.support].filter(Boolean).join(", ")})` : "") + (d.role ? `, rôle : ${d.role}` : "")),
        ficheSauv(objet, CHAMPS_VOLUME));
    } else {
      const l = el("ul", "liste-sauv");
      l.append(...[...ix.disques.values()].filter(d => d.machine === id).map(d => {
        const li = el("li"), b = el("button", "lien-sauv", d.nom);
        b.type = "button";
        b.addEventListener("click", () => choisirSauv("disque", d.id, ctx));
        li.append(b, el("small", "discret", " " + [d.connectique, d.role].filter(Boolean).join(" · ")));
        return li;
      }));
      blocs.push(el("h4", "", "Disques"), l);
    }
    const sortants = ix.flux.filter(f => ici.has(f.de) && !ici.has(f.vers)), entrants = ix.flux.filter(f => ici.has(f.vers) && !ici.has(f.de));
    const internes = ix.flux.filter(f => ici.has(f.de) && ici.has(f.vers) && type !== "volume");
    const liste = (titre, fl, autre) => {
      if (!fl.length) return [];
      const l = el("ul", "liste-sauv");
      l.append(...fl.map(f => {
        const li = el("li"), b = el("button", "lien-sauv", f.nom);
        b.type = "button";
        b.addEventListener("click", () => choisirSauv("flux", f.id, ctx));
        li.append(el("span", "pastille " + etatFlux(f, trouver).etat), b, el("small", "discret", " " + nomVol(f[autre])));
        return li;
      }));
      return [el("h4", "", titre), l];
    };
    blocs.push(...liste("Copié vers", sortants, "vers"), ...liste("Reçoit", entrants, "de"),
      ...liste(type === "machine" ? "Dans la machine" : "Dans le disque", internes, "vers"));
    if (!sortants.length && !entrants.length && !internes.length) blocs.push(el("p", "discret", "Aucun flux déclaré."));
  }
  const fermer = el("button", "fermer-sauv", "×");
  fermer.type = "button";
  fermer.title = "Fermer";
  fermer.addEventListener("click", () => { selSauv = null; appliquerSelection(ctx); remplirInfo(info, ctx); });
  info.replaceChildren(fermer, ...blocs);
}

function verdict321(a) {
  const p = el("p", "verdict-321 " + a.etat);
  p.append(el("span", "pastille " + a.etat),
    a.horsRegle ? `Hors règle 3-2-1 : ${a.horsRegle}.` : a.manques.length ? `À améliorer : ${a.manques.join(", ")}.` : "Règle 3-2-1 respectée.");
  return p;
}

function detailFlux(f, ctx) {
  const { ix, trouver, fiche } = ctx;
  const nomVol = v => `${ix.machineDe(v)?.nom || ""} · ${ix.volumes.get(v)?.nom || v}`;
  const { etat, controles } = etatFlux(f, trouver);
  const dl = el("dl", "champs-sauv");
  const champ = (k, v) => { if (v) dl.append(el("dt", "", k), el("dd", "", v)); };
  champ("De", nomVol(f.de));
  champ("Vers", nomVol(f.vers));
  champ("Outil", f.outil);
  champ("Mode", MODES[f.mode] || f.mode);
  champ("Rythme", f.rythme);
  champ("Conservation", f.conservation);
  champ("Chiffré", f.chiffre === undefined ? "" : f.chiffre ? "oui" : "non");
  champ("Données", (f.donnees || []).map(id => ix.donnees.get(id)?.nom || id).join(", "));
  const blocs = [el("h3", "", f.nom)];
  if (f.a_verifier) blocs.push(el("p", "verdict-321 attention", "Déclaré de mémoire : à vérifier."));
  blocs.push(dl);
  if (f.note) blocs.push(el("p", "discret", f.note));
  const etatP = el("p", "etat-flux");
  etatP.append(el("span", "pastille " + etat),
    controles.length ? controles.map(c => `${c.titre} : ${c.valeur}`).join(" · ") : "Pas de pastille pour ce flux.");
  blocs.push(etatP);
  const lien = fiche(f.fiche);
  if (lien) { const a = el("a", "", "Ouvrir la fiche"); a.href = lien; blocs.push(el("p", "", "")); blocs.at(-1).append(a); }
  return blocs;
}

// --- Tableau des flux ---------------------------------------------------------------------------------

function tableauFlux(ctx) {
  const { ix, trouver } = ctx;
  const nomVol = v => `${ix.machineDe(v)?.nom || ""} · ${ix.volumes.get(v)?.nom || v}`;
  const t = el("table", "tableau-sauv");
  const tete = el("tr");
  for (const c of ["", "Flux", "De → vers", "Outil", "Rythme", "Conservation", "Chiffré", "Données"]) tete.append(el("th", "", c));
  t.append(el("thead"));
  t.tHead.append(tete);
  const corps = el("tbody");
  for (const f of ix.flux) {
    const tr = el("tr");
    const { etat, controles } = etatFlux(f, trouver);
    const p = el("td");
    p.append(el("span", "pastille " + etat));
    p.title = controles.map(c => `${c.titre} : ${c.valeur}`).join("\n") || "Pas de pastille";
    const nom = el("td");
    nom.append(el("strong", "", f.nom));
    if (f.a_verifier) nom.append(el("small", "a-verifier", " à vérifier"));
    if (f.note) nom.append(el("small", "discret bloc", f.note));
    const chemin = el("td", "", `${nomVol(f.de)} → ${nomVol(f.vers)}`);
    tr.append(p, nom, chemin, el("td", "", f.outil || ""), el("td", "", f.rythme || ""), el("td", "", f.conservation || ""),
      el("td", "", f.chiffre ? "oui" : "non"),
      el("td", "", (f.donnees || []).map(id => ix.donnees.get(id)?.nom || id).join(", ")));
    if (f.mode === "synchro") tr.classList.add("synchro");
    corps.append(tr);
  }
  t.append(corps);
  const enveloppe = el("div", "defile-sauv");
  enveloppe.append(t);
  return enveloppe;
}

// --- Règle 3-2-1 --------------------------------------------------------------------------------------

function tableau321(ctx) {
  const { ix, analyses } = ctx;
  const nomVol = v => `${ix.machineDe(v)?.nom || ""} · ${ix.volumes.get(v)?.nom || v}`;
  const t = el("table", "tableau-sauv");
  const tete = el("tr");
  for (const c of ["", "Donnée", "Exemplaires", "Supports", "Hors maison", "Historique", "Où"]) tete.append(el("th", "", c));
  t.append(el("thead"));
  t.tHead.append(tete);
  const corps = el("tbody");
  const donnees = [...ix.donnees.values()].sort((x, y) =>
    ORDRE.indexOf(analyses.get(y.id).etat) - ORDRE.indexOf(analyses.get(x.id).etat) || !!y.essentielle - !!x.essentielle);
  const oui = (ok, texte) => el("td", ok ? "oui-321" : "non-321", texte);
  for (const d of donnees) {
    const a = analyses.get(d.id), tr = el("tr");
    const p = el("td");
    p.append(el("span", "pastille " + a.etat));
    const nom = el("td");
    nom.append(el("strong", "", d.nom));
    if (d.essentielle) nom.append(el("small", "essentielle", " essentielle"));
    if (d.detail) nom.append(el("small", "discret bloc", d.detail));
    const ou = el("td");
    const l = el("ul", "liste-sauv");
    l.append(el("li", "", `${nomVol(d.volume)} (original)`), ...a.flux.map(f =>
      el("li", f.vers === d.volume ? "discret" : "", `${nomVol(f.vers)} : ${f.nom}${f.vers === d.volume ? " (même volume que l'original : ne compte pas)" : ""}`)));
    ou.append(l);
    tr.append(p, nom, oui(a.volumes.length >= 3, `${a.volumes.length} / 3`), oui(a.supports >= 2, `${a.supports} / 2`),
      oui(a.hors, a.hors ? "oui" : "non"), oui(a.historique, a.historique ? "oui" : "non"), ou);
    corps.append(tr);
  }
  t.append(corps);
  const enveloppe = el("div", "defile-sauv");
  enveloppe.append(el("p", "discret", "Règle 3-2-1 : au moins 3 exemplaires, sur 2 supports différents, dont 1 hors de la maison ; et au moins une copie avec historique (une synchronisation recopie aussi les erreurs et les suppressions)."), t);
  return enveloppe;
}

// Les flèches suivent la mise en page : à retracer quand la fenêtre change de taille.
let minuterieSauv = null;
window.addEventListener("resize", () => {
  if (vue !== "sauvegardes" || ongletSauv !== "schema") return;
  clearTimeout(minuterieSauv);
  minuterieSauv = setTimeout(() => construireSauvegardes(dernier), 150);
});
