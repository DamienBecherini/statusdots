"use strict";

const LIBELLES = { ok: "Tout va bien", inconnu: "État inconnu", attention: "À surveiller", critique: "À traiter" };
const COULEURS = { ok: "#2e9e5b", inconnu: "#8a8f98", attention: "#e8a33d", critique: "#d64545" };
const ouverts = new Set();  // contrôles dépliés, conservés d'une actualisation à l'autre

// Groupes dépliés ou repliés par l'utilisateur (mémorisé dans ce navigateur) ; sans choix : un groupe
// tout vert est replié, les autres dépliés.
let choixGroupes = {};
try { choixGroupes = JSON.parse(localStorage.getItem("supervision-groupes") || "{}"); } catch { /* stockage indisponible */ }
// Vue choisie (Liste, Schéma ou Sauvegardes), mémorisée dans ce navigateur.
let vue = "liste";
try { vue = localStorage.getItem("supervision-vue") || "liste"; } catch { /* stockage indisponible */ }
vue = new URLSearchParams(location.search).get("vue") || vue;  // lien direct : /?vue=schema
// ?widget=1 : la page dans la fenêtre du mode L du widget de bureau (vue_web.py) : liste seule, compacte.
const WIDGET = new URLSearchParams(location.search).has("widget");
if (WIDGET) { vue = "liste"; document.documentElement.classList.add("widget"); }
// Petit écran (téléphone) : pas de vue Schéma, illisible (bouton masqué par style.css) ; la liste à la place,
// sans effacer le choix mémorisé (il revient sur un écran plus large).
const PETIT_ECRAN = matchMedia("(max-width: 700px)");
const vueAffichee = () => (vue === "schema" && PETIT_ECRAN.matches ? "liste" : vue);
PETIT_ECRAN.addEventListener("change", () => { if (vue === "schema" && dernier) afficher(dernier, true); });
document.querySelectorAll(".vues button").forEach(b => b.addEventListener("click", () => {
  vue = b.dataset.vue;
  try { localStorage.setItem("supervision-vue", vue); } catch { /* idem */ }
  afficher(dernier, true);
}));

// forces : groupes ouverts le temps d'y conduire depuis un point à regarder (non mémorisé).
const forces = new Set();
const groupeOuvert = g => forces.has(g.nom) || (choixGroupes[g.nom] ?? g.etat !== "ok");
function basculerGroupe(g) {
  choixGroupes[g.nom] = !groupeOuvert(g);
  forces.delete(g.nom);
  try { localStorage.setItem("supervision-groupes", JSON.stringify(choixGroupes)); } catch { /* idem */ }
  afficher(dernier, true);
}

const el = (balise, classe, texte) => {
  const e = document.createElement(balise);
  if (classe) e.className = classe;
  if (texte !== undefined) e.textContent = texte;
  return e;
};

function depuis(iso) {
  const s = (Date.now() - new Date(iso)) / 1000;
  if (s < 90) return "à l'instant";
  if (s < 5400) return `il y a ${Math.round(s / 60)} min`;
  if (s < 172800) return `il y a ${Math.round(s / 3600)} h`;
  return `il y a ${Math.round(s / 86400)} j`;
}

const heure = iso => new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });

function favicon(etat) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><circle cx="8" cy="8" r="7" fill="${COULEURS[etat]}"/></svg>`;
  document.getElementById("favicon").href = "data:image/svg+xml," + encodeURIComponent(svg);
}

// Historique par contrôle, gardé en mémoire : une zone dépliée se redessine aussitôt avec la dernière
// version connue, puis se met à jour en arrière-plan (pas de liste vide qui clignote).
const historiques = new Map();

function remplirHistorique(liste, evts) {
  liste.replaceChildren(...evts.slice(0, 10).map(e =>
    el("li", "", `${heure(e.t)} : ${LIBELLES[e.de] ?? "—"} → ${LIBELLES[e.a]} (${e.valeur})`)));
  if (!liste.children.length) liste.append(el("li", "", "Aucun changement enregistré."));
}

async function chargerHistorique(cle, liste) {
  if (historiques.has(cle)) remplirHistorique(liste, historiques.get(cle));
  const evts = await (await fetch("/api/historique?cle=" + encodeURIComponent(cle))).json();
  if (JSON.stringify(evts) === JSON.stringify(historiques.get(cle))) return;
  historiques.set(cle, evts);
  remplirHistorique(liste, evts);
}

// Action d'un contrôle (tâche planifiée Windows déclarée dans la configuration, ex. relancer une
// sauvegarde). Avec « confirmer » : un 1er clic affiche l'avertissement, un 2e dans les 6 s lance.
// « En cours » vient du service, jusqu'à la fin de la tâche ; la pastille est alors recalculée.
// Un résultat peut en avoir plusieurs (c.actions, ex. « Lancer » et « Déverrouiller ») : un bouton chacune.
const actionsDe = c => c.actions || (c.action ? [c.action] : []);
function boutonAction(c, a = c.action) {
  const repos = a.en_cours ? "En cours…" : a.libelle || "Lancer";
  const b = el("button", "action" + (a.en_cours ? " en-cours" : ""), repos);
  b.type = "button";
  b.disabled = a.en_cours;
  b.title = a.confirmer || (a.hote ? `Lance « ${a.tache} » sur ${a.hote}` : `Lance la tâche planifiée « ${a.tache} »`);
  b.addEventListener("click", async ev => {
    ev.stopPropagation();
    if (a.confirmer && !b.dataset.arme) {
      b.dataset.arme = "1";
      b.classList.add("arme");
      b.textContent = `${a.confirmer} Cliquer à nouveau pour lancer.`;
      setTimeout(() => { delete b.dataset.arme; b.classList.remove("arme"); b.textContent = repos; }, 6000);
      return;
    }
    b.disabled = true;
    b.textContent = "Lancement…";
    const r = await fetch("/api/action", { method: "POST", headers: { "Content-Type": "application/json" },
                                           body: JSON.stringify({ tache: a.tache }) });
    if (!r.ok) {
      b.textContent = "Échec : " + ((await r.json().catch(() => ({}))).erreur || r.status);
      b.disabled = false;
      return;
    }
    actualiser();
  });
  return b;
}

// Parties repliables du détail (fiche matériel, changements d'état) : un choix vaut pour toutes les
// pastilles, mémorisé dans ce navigateur.
let partiesRepliees = {};
try { partiesRepliees = JSON.parse(localStorage.getItem("supervision-parties") || "{}"); } catch { /* stockage indisponible */ }
function partie(id, titre, ...contenu) {
  const p = el("details", "partie-detail");
  p.open = !partiesRepliees[id];
  p.append(el("summary", "", titre), ...contenu);
  p.addEventListener("toggle", () => {
    partiesRepliees[id] = !p.open;
    try { localStorage.setItem("supervision-parties", JSON.stringify(partiesRepliees)); } catch { /* idem */ }
  });
  return p;
}

function detail(c) {
  const d = el("div", "detail");
  if (c.note) d.append(el("p", "note", c.note));
  if (c.detail) d.append(el("pre", "", c.detail));
  const materiel = ficheMateriel(c.cle, dernier);
  if (materiel) d.append(partie("materiel", "Matériel et usages", materiel));
  if (actionsDe(c).length) { const p = el("p", "actions"); p.append(...actionsDe(c).map(a => boutonAction(c, a))); d.append(p); }
  d.append(el("p", "discret", `Mesuré le ${heure(c.mesure)}${c.duree != null ? ` en ${c.duree} s` : ""}.`));
  if (c.fiche) {
    const p = el("p"), a = el("a", "", "Ouvrir la fiche de procédure");
    a.href = c.fiche;
    p.append(a);
    d.append(p);
  }
  const ol = el("ol");
  d.append(partie("historique", "Changements d'état", ol));
  chargerHistorique(c.cle, ol);
  return d;
}

// Icônes (Feather, licence MIT) devant les noms : champ « icone » des résultats.
const ICONES = {
  dossier: '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>',
  appareil: TRACES.appareil,
  corbeille: '<polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
  disque: TRACES.disque,
  ssd: '<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><line x1="9" y1="1" x2="9" y2="4"/><line x1="15" y1="1" x2="15" y2="4"/><line x1="9" y1="20" x2="9" y2="23"/><line x1="15" y1="20" x2="15" y2="23"/>',
  stockage: '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"/><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/>',
  serveur: '<rect x="2" y="2" width="20" height="8" rx="2"/><rect x="2" y="14" width="20" height="8" rx="2"/><line x1="6" y1="6" x2="6.01" y2="6"/><line x1="6" y1="18" x2="6.01" y2="18"/>',
  ct: TRACES.ct,
  vm: '<rect x="2" y="3" width="20" height="14" rx="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/>',
  alerte: '<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
  paquet: '<line x1="16.5" y1="9.4" x2="7.5" y2="4.21"/><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/>',
  sauvegarde: '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 12a9 3 0 0 0 5 2.69"/><path d="M21 9.3V5"/><path d="M3 5v14a9 3 0 0 0 6.47 2.88"/><path d="M12 12v4h4"/><path d="M13 20a5 5 0 0 0 9-3 4.5 4.5 0 0 0-4.5-4.5c-1.33 0-2.54.54-3.41 1.41L12 16"/>',
  historique: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
  globe: '<circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>',
  partage: '<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><line x1="8.59" y1="13.51" x2="15.42" y2="17.49"/><line x1="15.41" y1="6.51" x2="8.59" y2="10.49"/>',
};
// Petits logos (Simple Icons, CC0) : remplis de la couleur de la marque.
const MARQUES = {
  duplicati: { c: "#5b8def", d: "M8.571 1.286A1.72 1.72 0 0 0 6.857 3v10.286c0 .634.353 1.183.868 1.48.251.144.538.234.846.234h13.715A1.72 1.72 0 0 0 24 13.286V3a1.72 1.72 0 0 0-1.714-1.714Zm.56 12.087zm3.166 0zm-10.583-.087A1.72 1.72 0 0 0 0 15v6a1.72 1.72 0 0 0 1.714 1.714h8.572a1.715 1.715 0 0 0 1.473-.857c.148-.253.241-.544.241-.857v-4.286H8.571c-.296 0-.582-.042-.857-.114a3.439 3.439 0 0 1-2.571-3.314Zm18 3.428h-6V21H18a1.72 1.72 0 0 0 1.714-1.714z" },
  keepass: { c: "#6CAC4D", d: "M12 0C5.378 0 0 5.378 0 12c0 6.623 5.378 12 12 12 6.623 0 12-5.377 12-12 0-6.622-5.377-12-12-12zm0 .791a11.203 11.203 0 0 1 11.209 11.21A11.202 11.202 0 0 1 12 23.208 11.203 11.203 0 0 1 .791 12 11.203 11.203 0 0 1 12.001.791zm0 1.871a9.356 9.356 0 0 0-1.705.162A1.746 1.746 0 0 0 12 4.95a1.746 1.746 0 0 0 1.706-2.126A9.342 9.342 0 0 0 12 2.662zM7.2 4a9.338 9.338 0 0 0-4.54 8 9.338 9.338 0 0 0 18.677 0 9.338 9.338 0 0 0-4.54-7.998 4.888 4.888 0 0 1-2.701 5.365l-.12 2.066 1.482 1.483-1.483 1.482.989.989-.989.988.12 1.857L12 20.328l-2.096-2.096V9.367A4.89 4.89 0 0 1 7.2 4zm3.4 6.543v6.99h.7v-6.99z" },
  ubuntu: { c: "#E95420", d: "M17.61.455a3.41 3.41 0 0 0-3.41 3.41 3.41 3.41 0 0 0 3.41 3.41 3.41 3.41 0 0 0 3.41-3.41 3.41 3.41 0 0 0-3.41-3.41zM12.92.8C8.923.777 5.137 2.941 3.148 6.451a4.5 4.5 0 0 1 .26-.007 4.92 4.92 0 0 1 2.585.737A8.316 8.316 0 0 1 12.688 3.6 4.944 4.944 0 0 1 13.723.834 11.008 11.008 0 0 0 12.92.8zm9.226 4.994a4.915 4.915 0 0 1-1.918 2.246 8.36 8.36 0 0 1-.273 8.303 4.89 4.89 0 0 1 1.632 2.54 11.156 11.156 0 0 0 .559-13.089zM3.41 7.932A3.41 3.41 0 0 0 0 11.342a3.41 3.41 0 0 0 3.41 3.409 3.41 3.41 0 0 0 3.41-3.41 3.41 3.41 0 0 0-3.41-3.41zm2.027 7.866a4.908 4.908 0 0 1-2.915.358 11.1 11.1 0 0 0 7.991 6.698 11.234 11.234 0 0 0 2.422.249 4.879 4.879 0 0 1-.999-2.85 8.484 8.484 0 0 1-.836-.136 8.304 8.304 0 0 1-5.663-4.32zm11.405.928a3.41 3.41 0 0 0-3.41 3.41 3.41 3.41 0 0 0 3.41 3.41 3.41 3.41 0 0 0 3.41-3.41 3.41 3.41 0 0 0-3.41-3.41z" },
  veeam: { svg: '<rect x="2" y="2" width="20" height="20" rx="5" fill="#00B336"/><path d="M6.5 7l5.5 10.5L17.5 7" fill="none" stroke="#fff" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>' },  // le logo officiel est un logo-texte, illisible en petit
  invoiceninja: { c: "currentColor", d: "M16.247 10.326a1.164 1.164 0 11-2.328 0 1.164 1.164 0 012.328 0zm-6.288 0a1.164 1.164 0 11-2.329 0 1.164 1.164 0 012.329 0zm-.14 13.52c-4.712-.98-8.227-4.257-9.482-8.842-.421-1.537-.421-4.49 0-6.027C1.506 4.709 4.73 1.485 8.997.316c1.538-.421 4.49-.421 6.028 0 4.267 1.169 7.492 4.393 8.66 8.66.24.874.294 1.43.294 3.014 0 1.584-.054 2.14-.293 3.014-1.17 4.271-4.439 7.536-8.661 8.65-1.391.367-3.916.46-5.206.192zm6.64-9.315c-3.047-1.348-4.054-1.737-4.5-1.737-.446 0-1.433.38-4.38 1.684-2.091.926-3.828 1.76-3.86 1.79h16.663zm-9.873-.361c1.621-.729 3.06-1.387 3.196-1.464.258-.145.337-.09-5.285-3.682-.56-.358-1.023-.698-1.025-.65V15.564a790.1 790.1 0 003.114-1.394zm14.078-2.194V8.417c0-.11-1.676.993-3.496 2.12-3 1.854-3.281 2.06-3.004 2.185 1.345.611 6.42 2.862 6.5 2.872zm-8.169.11c.545.125.643.104 1.226-.263.349-.22.655-.419.681-.442.026-.024-.05-.181-.167-.35-.118-.168-.215-.5-.215-.739V9.86l-.569.21c-.726.267-2.28.27-3 .005l-.556-.205.013.452c.007.26-.088.563-.225.715-.232.256-.22.276.45.726.64.432.725.455 1.23.327a2.349 2.349 0 011.132-.002zm-4.23-2.65c-.105-.113-2.97-.954-3.033-.891-.03.03.504.414 1.186.854l1.24.8.34-.344c.186-.188.307-.377.268-.42zm9.76-.373c.473-.306.8-.555.728-.555-.155 0-2.877.804-3.027.894-.057.034.033.229.2.433l.304.37.47-.293c.257-.162.854-.544 1.326-.85zm-1.636-.555c2.11-.59 3.867-1.102 3.904-1.139H3.59c.187.187 7.779 2.195 8.323 2.202.41.005 2.014-.376 4.476-1.063z" },
};
function icone(nom) {
  if (MARQUES[nom]) {
    const m = el("span", "icone marque");
    const g = MARQUES[nom];
    m.innerHTML = g.svg ? `<svg viewBox="0 0 24 24" aria-hidden="true">${g.svg}</svg>`
      : `<svg viewBox="0 0 24 24" aria-hidden="true" style="fill:${g.c}"><path d="${g.d}"/></svg>`;
    return m;
  }
  const s = el("span", "icone");
  if (ICONES[nom]) s.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONES[nom]}</svg>`;
  return s;
}

function grandeIcone(nom) {
  const s = el("span", "grande-icone");
  s.innerHTML = svgGrandeIcone(nom);
  return s;
}

// Barres de remplissage (champ « jauges ») : couleur selon les seuils, texte dans la barre.
const taille = o => o >= 1e12 ? `${(o / 1e12).toFixed(1).replace(".", ",")} To`
  : o >= 1e10 ? `${Math.round(o / 1e9)} Go` : `${(o / 1e9).toFixed(1).replace(".", ",")} Go`;
function jauges(liste) {
  const bloc = el("span", "jauges");
  for (const j of liste) {
    const [o, r] = j.seuils || [101, 101];
    const etat = j.neutre ? "neutre" : j.pct >= r ? "critique" : j.pct >= o ? "attention" : "ok";
    const b = el("span", "jauge " + etat), rempli = el("span", "rempli");
    rempli.style.width = `${Math.max(0, Math.min(100, j.pct))}%`;
    const texte = j.texte || `${Math.round(j.pct)} %${j.total ? ` de ${taille(j.total)}` : ""}`;
    b.append(rempli, el("span", "texte", (j.nom ? j.nom + " " : "") + texte));
    b.title = (j.nom ? j.nom + " : " : "") + texte;
    bloc.append(b);
  }
  return bloc;
}

const basculer = cle => { ouverts.has(cle) ? ouverts.delete(cle) : ouverts.add(cle); afficher(dernier, true); };
const nomControle = c => c.ligne ? `${c.ligne} : ${c.colonne.toLowerCase()}` : c.titre;

// Une ligne : pastille, nom, résumé ; un clic déplie le détail. contexte : groupe (bloc « À traiter »).
// Carte d'un point à regarder : un clic ouvre son groupe, fait défiler jusqu'à la pastille et la
// met en évidence (ainsi que son cadre) quelques secondes.
const genres = new Map();  // ligne d'invité → "ct" ou "vm"
const NOMS_GENRES = { ct: "Conteneur LXC", vm: "Machine virtuelle" };
function carteProbleme(c, groupe) {
  // Avec une action, la carte contient un bouton : elle ne peut pas en être un elle-même.
  const b = el(c.action ? "div" : "button", "carte-pb " + c.etat);
  if (c.action) {
    b.setAttribute("role", "button");
    b.tabIndex = 0;
    b.addEventListener("keydown", e => { if (e.target === b && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); allerA(c.cle, groupe); } });
  } else b.type = "button";
  b.title = "Voir dans la page";
  const texte = el("span", "texte-pb");
  const nom = el("span", "nom-pb");
  const ico = c.icone || genres.get(c.ligne);
  if (ico) nom.append(icone(ico));
  nom.append(nomControle(c));
  texte.append(el("small", "contexte", groupe), nom, el("span", "valeur-pb", c.valeur));
  if (actionsDe(c).length) {
    const boutons = el("span", "actions-pb");
    boutons.append(...actionsDe(c).map(a => boutonAction(c, a)));
    texte.append(boutons);
  }
  b.append(el("span", "pastille " + c.etat), texte);
  b.addEventListener("click", () => allerA(c.cle, groupe));
  return b;
}

function allerA(cle, groupe) {
  if (vue === "sauvegardes") vue = "liste";  // les pastilles n'y sont pas : retour à la liste (non mémorisé)
  const enSchema = vueAffichee() === "schema";
  if (enSchema && cadreDe.has(cle)) forcesCadres.add(cadreDe.get(cle));
  else forces.add(groupe);
  afficher(dernier, true);
  const cible = [...document.querySelectorAll(enSchema ? "#schema [data-cle]" : "#groupes [data-cle]")].find(e => e.dataset.cle === cle);
  if (!cible) return;
  const cadre = cible.closest(enSchema ? ".cadre, .mini" : ".groupe");
  cible.scrollIntoView({ behavior: "smooth", block: "center" });
  for (const e of [cible, cadre]) {
    e.classList.remove("surbrillance");
    void e.offsetWidth;  // relance l'animation si on clique deux fois
    e.classList.add("surbrillance");
  }
  setTimeout(() => { cible.classList.remove("surbrillance"); cadre?.classList.remove("surbrillance"); }, 2600);
}

// Lignes dont la valeur est passée sous le nom (pas la place à droite) : alignée à gauche. À refaire
// quand la largeur change (rendu, fenêtre, poignées) ; le changement d'alignement ne bouge rien d'autre.
function marquerRetours() {
  for (const b of document.querySelectorAll(".controle > button.ligne")) {
    const t = b.querySelector(".titre"), v = b.querySelector(".valeur");
    // Sur la même ligne, la valeur (calée sur la ligne de base du nom) commence dans la hauteur de sa
    // première ligne ; passée dessous, elle commence après.
    if (!t || !v) continue;
    const cs = getComputedStyle(t), lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.2;
    b.classList.toggle("retour", v.offsetTop >= t.offsetTop + lh * .8);
  }
}
addEventListener("resize", () => requestAnimationFrame(marquerRetours));

function ligne(c, contexte) {
  const li = el("li", "controle " + c.etat);
  li.dataset.cle = c.cle;
  const b = el("button", "ligne " + c.etat);
  b.type = "button";
  b.setAttribute("aria-expanded", ouverts.has(c.cle));
  const titre = el("span", "titre");
  if (contexte) titre.append(el("small", "contexte", contexte));
  const nom = el("span", "nom-controle");
  if (c.icone) nom.append(icone(c.icone));
  nom.append(nomControle(c));
  if (c.lien) nom.append(lienExterne(c.lien, c.titre));  // ex. le site testé, dans un nouvel onglet
  titre.append(nom);
  if (c.contenu && !contexte) titre.append(el("small", "contenu", c.contenu));
  const droite = el("span", "valeur");
  // Dans le bloc des points à regarder : toujours le texte ; ailleurs, les barres s'il y en a.
  // Texte et barres (disques physiques) : le texte à droite du nom, les barres dessous, sur toute la
  // largeur après la pastille.
  let dessous = null;
  if (c.jauges?.length && !contexte) {
    if (c.avec_valeur) {
      droite.textContent = c.valeur;
      dessous = el("span", "jauges-dessous");
      dessous.append(jauges(c.jauges));
    } else droite.append(jauges(c.jauges));
  } else droite.textContent = c.valeur;
  b.append(el("span", "pastille " + c.etat), titre, droite);
  if (dessous) b.append(dessous);
  b.title = `${LIBELLES[c.etat]} : ${c.valeur}`;
  b.addEventListener("click", () => basculer(c.cle));
  li.append(b);
  if (ouverts.has(c.cle)) li.append(detail(c));
  return li;
}

// Résultats d'un groupe qui ont une « ligne » (ex. invités) : une fiche par ligne. En-tête : pastille,
// nom, type (CT/VM), puis une puce par colonne sans barres (« sauvegarde il y a 9 h ») ; dessous, les
// barres des colonnes qui en ont (RAM, disque), côte à côte. Un clic déplie le détail sous la fiche.
function tableau(controles) {
  const rangees = new Map();
  for (const c of controles) {
    if (!rangees.has(c.ligne)) rangees.set(c.ligne, []);
    rangees.get(c.ligne).push(c);
  }
  const liste = el("ul", "fiches");
  for (const [nom, cases] of rangees) {
    const li = el("li", "fiche"), tete = el("div", "tete");
    const pire = cases.map(c => c.etat).sort((a, b) => ORDRE.indexOf(b) - ORDRE.indexOf(a))[0];
    const genre = cases.find(c => ["ct", "vm"].includes(c.icone))?.icone;
    tete.append(el("span", "pastille " + pire));
    if (genre) { const i = icone(genre); i.classList.add("genre"); i.title = NOMS_GENRES[genre]; tete.append(i); }
    tete.append(el("span", "nom", nom));
    const puces = el("span", "puces"), barres = el("div", "barres");
    let ouvert = null;
    for (const c of cases) {
      const b = el("button", "case " + c.etat);
      b.type = "button";
      b.dataset.cle = c.cle;
      b.title = `${c.colonne} : ${LIBELLES[c.etat]}, ${c.valeur}`;
      b.setAttribute("aria-expanded", ouverts.has(c.cle));
      b.addEventListener("click", () => basculer(c.cle));
      if (c.jauges?.length) { b.append(jauges(c.jauges)); barres.append(b); }
      else { b.append(el("span", "pastille " + c.etat), el("span", "", c.valeur.toLowerCase().includes(c.colonne.toLowerCase()) ? c.valeur : `${c.colonne.toLowerCase()} ${c.valeur}`)); puces.append(b); }
      if (ouverts.has(c.cle)) ouvert = c;
    }
    tete.append(puces);
    li.append(tete);
    if (barres.children.length) li.append(barres);
    if (ouvert) li.append(el("strong", "titre-detail", nomControle(ouvert)), detail(ouvert));
    liste.append(li);
  }
  return liste;
}

const ORDRE = ["ok", "inconnu", "attention", "critique"];

function resume(g) {
  const n = { ok: 0, inconnu: 0, attention: 0, critique: 0 };
  g.controles.forEach(c => { n[c.etat]++; });
  const morceaux = [];
  if (n.critique) morceaux.push(`${n.critique} à traiter`);
  if (n.attention) morceaux.push(`${n.attention} à surveiller`);
  if (n.inconnu) morceaux.push(`${n.inconnu} inconnu${n.inconnu > 1 ? "s" : ""}`);
  morceaux.push(`${n.ok} OK`);
  return morceaux.join(" · ");
}

let dernier = null;
let derniereEmpreinte = null;

// Thème : choix de ce navigateur (bouton ◐, gardé dans localStorage) s'il y en a un, sinon celui du service
// (icône du PC : auto / clair / sombre ; serveur : auto). « auto » suit le thème de l'appareil.
const THEMES = { auto: ["◐", "Thème automatique (celui de l'appareil)"], clair: ["☀", "Thème clair"],
                 sombre: ["☾", "Thème sombre"] };
function themeChoisi() { try { return localStorage.getItem("statusdots.theme"); } catch { return null; } }
function appliquerTheme(themeService) {
  const t = THEMES[themeChoisi()] ? themeChoisi() : (themeService || "auto");
  if (t === "auto") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = t;
  const b = document.getElementById("theme");
  if (b) { b.textContent = THEMES[t][0]; b.title = THEMES[t][1] + " : cliquer pour changer (ce navigateur seulement)"; }
}
document.getElementById("theme")?.addEventListener("click", () => {
  const ordre = Object.keys(THEMES);
  const actuel = THEMES[themeChoisi()] ? themeChoisi() : (dernier?.theme || "auto");
  try { localStorage.setItem("statusdots.theme", ordre[(ordre.indexOf(actuel) + 1) % ordre.length]); } catch { /* navigation privée */ }
  appliquerTheme(dernier?.theme);
});

// Liens vers un service local (127.0.0.1, localhost : page Nouvel onglet et tableau de bord du PC) : ils ne mènent
// quelque part que sur l'appareil qui fait tourner ce service. Vus d'ailleurs (téléphone, autre PC), on vérifie
// qu'ils répondent (1,5 s au plus) et on les masque sinon. Réponse opaque (no-cors) : seule la joignabilité compte.
const LOCAUX = new Set(["127.0.0.1", "localhost", "[::1]"]);
function masquerLiensLocauxInjoignables(nav) {
  if (LOCAUX.has(location.hostname)) return;
  for (const a of nav.querySelectorAll("a")) {
    let url;
    try { url = new URL(a.href); } catch { continue; }
    if (!LOCAUX.has(url.hostname)) continue;
    a.hidden = true;                                   // visible seulement une fois la réponse obtenue
    fetch(url.origin + "/", { mode: "no-cors", cache: "no-store", signal: AbortSignal.timeout(1500) })
      .then(() => { a.hidden = false; }).catch(() => { /* service absent sur cet appareil : lien masqué */ });
  }
}

// force : redessiner même si rien n'a changé (dépliage d'une zone).
function afficher(etat, force = false) {
  dernier = etat;
  if ((glisse || redimension || glisseNoeud || glisseGroupe) && !force) return;  // glisser-déposer en cours (schema.js, vue Liste) : ne pas redessiner sous la souris
  // Rien de changé (hors heure d'actualisation) : on ne touche pas à la page, donc pas de clignotement.
  const empreinte = JSON.stringify([etat.groupes, etat.theme, [...ouverts]]);
  document.getElementById("global-sous-titre").textContent = `${etat.hote} · actualisé ${heure(etat.maj)}`;
  const page = etat.page || {};
  document.getElementById("page-titre").textContent = page.titre || "Supervision";
  document.getElementById("page-description").textContent = page.description || "";
  // Onglets vers les autres tableaux de bord (PC, serveur) ; celui de cette page en surbrillance.
  const nav = document.getElementById("pages");
  if (!nav.children.length && page.accueil) {  // ← : retour à la page Nouvel onglet, même fenêtre
    const a = el("a", "accueil", "←");
    a.href = page.accueil;
    a.title = "Revenir à la page Nouvel onglet";
    nav.append(a);
  }
  if (nav.children.length < 2 && (page.pages || []).length > 1) {
    nav.append(...page.pages.map(p => {
      const a = el("a", new URL(p.url).host === location.host ? "actuelle" : "", p.nom);
      a.href = p.url;
      return a;
    }));
    masquerLiensLocauxInjoignables(nav);
  }
  if (!force && empreinte === derniereEmpreinte) {
    document.querySelectorAll(".controle .age[data-mesure]").forEach(s => { s.textContent = depuis(s.dataset.mesure); });
    return;
  }
  derniereEmpreinte = empreinte;
  appliquerTheme(etat.theme);
  // Un compteur par gravité (rouge : à traiter, orange : à surveiller) plutôt qu'un total.
  const tous = etat.groupes.flatMap(g => g.controles);
  const comptes = [["critique", "à traiter"], ["attention", "à surveiller"]]
    .map(([e, libelle]) => [e, tous.filter(c => c.etat === e).length, libelle]).filter(([, n]) => n);
  document.getElementById("global-pastille").className = "pastille grande " + etat.global;
  const titre = document.getElementById("global-titre");
  if (comptes.length) titre.replaceChildren(...comptes.map(([e, n, libelle]) => el("span", "compteur " + e, `${n} ${libelle}`)));
  else titre.textContent = LIBELLES[etat.global];
  const resumeTitre = comptes.map(([, n, libelle]) => `${n} ${libelle}`).join(", ") || LIBELLES[etat.global];
  document.title = `${resumeTitre} · ${(etat.page || {}).titre || "Supervision"}`;
  favicon(etat.global);
  if (WIDGET) {
    document.getElementById("widget-pastille").className = "pastille " + etat.global;
    const r = document.getElementById("widget-resume");
    r.textContent = comptes.length ? comptes.map(([, n, libelle]) => `${n} ${libelle}`).join(" · ") : "tout va bien";
    r.className = comptes.length ? comptes[0][0] : "";
  }

  // En tête : tout ce qui n'est pas vert, du plus grave au moins grave.
  genres.clear();
  etat.groupes.flatMap(g => g.controles).forEach(c => { if (c.ligne && ["ct", "vm"].includes(c.icone)) genres.set(c.ligne, c.icone); });
  const problemes = etat.groupes.flatMap(g => g.controles.filter(c => c.etat !== "ok").map(c => [c, g.nom]))
    .sort((a, b) => ORDRE.indexOf(b[0].etat) - ORDRE.indexOf(a[0].etat));
  const bloc = document.getElementById("a-traiter");
  bloc.hidden = !problemes.length;
  bloc.querySelector(".cartes-pb").replaceChildren(...problemes.map(([c, g]) => carteProbleme(c, g)));

  requestAnimationFrame(marquerRetours);
  const v = vueAffichee();
  document.querySelectorAll(".vues button").forEach(b => b.classList.toggle("choisi", b.dataset.vue === v));
  document.getElementById("colonnes").hidden = v !== "liste";
  document.getElementById("schema").hidden = v !== "schema";
  document.getElementById("sauvegardes").hidden = v !== "sauvegardes";
  if (v === "schema") { construireSchema(etat); return; }
  if (v === "sauvegardes") { construireSauvegardes(etat); return; }

  const modele = document.getElementById("modele-groupe");
  const sections = new Map(etat.groupes.map(g => {
    const s = modele.content.firstElementChild.cloneNode(true), ouvert = groupeOuvert(g);
    s.dataset.nom = g.nom;
    const h2 = s.querySelector("h2");
    h2.draggable = true;
    h2.title = "Glisser pour déplacer ce cadre";
    h2.addEventListener("dragstart", e => {
      glisseGroupe = g.nom;
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", g.nom);
      requestAnimationFrame(() => s.classList.add("deplace"));
    });
    h2.addEventListener("dragend", () => { glisseGroupe = null; afficher(dernier, true); });
    const b = s.querySelector("button.entete-groupe");
    b.setAttribute("aria-expanded", ouvert);
    b.querySelector(".grande-icone").replaceWith(grandeIcone(g.icone));
    s.classList.toggle("avec-icone", !!GRANDES[g.icone]);
    b.querySelector(".pastille").className = "pastille " + g.etat;
    b.querySelector(".nom").textContent = g.nom;
    b.querySelector(".resume").textContent = resume(g);
    b.addEventListener("click", () => basculerGroupe(g));
    s.classList.toggle("replie", !ouvert);
    if (ouvert) {
      // Un sous-titre par bloc (dans l'ordre d'apparition) ; dans chaque bloc, tableau puis lignes.
      const ul = s.querySelector("ul");
      ul.remove();
      for (const bloc of [...new Set(g.controles.map(c => c.bloc || ""))]) {
        const du = g.controles.filter(c => (c.bloc || "") === bloc);
        if (bloc) s.append(el("h3", "bloc", bloc));
        const enTableau = du.filter(c => c.ligne), seuls = du.filter(c => !c.ligne);
        if (enTableau.length) s.append(tableau(enTableau));
        if (seuls.length) { const liste = el("ul"); liste.append(...seuls.map(c => ligne(c))); s.append(liste); }
      }
    }
    return [g.nom, s];
  }));
  document.getElementById("groupes").replaceChildren(...colonnesListe(etat.groupes).map((noms, i) => {
    const col = el("div", "colonne-liste");
    col.dataset.i = i;
    col.append(...noms.map(n => sections.get(n)));
    return col;
  }));
}

// Vue Liste : colonnes fixes. Chaque cadre garde sa colonne et sa place, choisies en le glissant par son
// titre et mémorisées dans ce navigateur pour chaque nombre de colonnes (selon la largeur de la fenêtre) :
// déplier ou replier un cadre ne déplace pas les autres. Cadre nouveau : dans la colonne la moins chargée.
const LARGEUR_COLONNE = WIDGET ? 290 : 400, ECART_COLONNES = WIDGET ? 10 : 16;
let dispoListe = {};
try { dispoListe = JSON.parse(localStorage.getItem("supervision-liste") || "{}"); } catch { /* stockage indisponible */ }
let glisseGroupe = null;  // cadre en cours de déplacement : pas de rafraîchissement automatique
const nbColonnes = () => Math.max(1, Math.floor((document.getElementById("colonnes").clientWidth + ECART_COLONNES) / (LARGEUR_COLONNE + ECART_COLONNES)));
const enregistrerListe = () => { try { localStorage.setItem("supervision-liste", JSON.stringify(dispoListe)); } catch { /* idem */ } };

function colonnesListe(groupes) {
  const n = nbColonnes(), noms = groupes.map(g => g.nom);
  // Charge d'un cadre : à peu près son nombre de lignes s'il est déplié, une s'il est replié.
  const poids = nom => { const g = groupes.find(x => x.nom === nom); return groupeOuvert(g) ? 3 + g.controles.length : 1.5; };
  const cols = Array.from({ length: n }, (_, i) => (dispoListe[n]?.[i] || []).filter(nom => noms.includes(nom)));
  for (const nom of noms)
    if (!cols.some(c => c.includes(nom))) {
      const charges = cols.map(c => c.reduce((s, x) => s + poids(x), 0));
      cols[charges.indexOf(Math.min(...charges))].push(nom);
    }
  dispoListe[n] = cols;
  enregistrerListe();
  colonnesAffichees = n;
  return cols;
}

// Repère du glisser-déposer : un trait à l'endroit où le cadre va être posé.
const repereListe = el("div", "repere-liste");
const zoneGroupes = document.getElementById("groupes");
zoneGroupes.addEventListener("dragover", e => {
  const col = glisseGroupe && e.target.closest(".colonne-liste");
  if (!col) return;
  e.preventDefault();
  const avant = [...col.querySelectorAll(":scope > .groupe")]
    .find(s => { const r = s.getBoundingClientRect(); return e.clientY < r.top + r.height / 2; });
  col.insertBefore(repereListe, avant || null);
});
zoneGroupes.addEventListener("drop", e => {
  const col = repereListe.parentElement;
  if (!glisseGroupe || !col) return;
  e.preventDefault();
  const n = nbColonnes(), cols = dispoListe[n].map(c => c.filter(x => x !== glisseGroupe));
  cols[+col.dataset.i] = [...col.children]
    .filter(x => x === repereListe || (x.classList.contains("groupe") && x.dataset.nom !== glisseGroupe))
    .map(x => x === repereListe ? glisseGroupe : x.dataset.nom);
  dispoListe[n] = cols;
  enregistrerListe();
  repereListe.remove();
});
document.getElementById("disposition-defaut").addEventListener("click", () => {
  delete dispoListe[nbColonnes()];
  enregistrerListe();
  afficher(dernier, true);
});
// Fenêtre élargie ou rétrécie : redessiner seulement si le nombre de colonnes change.
let colonnesAffichees = 0;
addEventListener("resize", () => {
  if (vue !== "liste" || !dernier || nbColonnes() === colonnesAffichees) return;
  afficher(dernier, true);
});

// etat : celui poussé par le flux (flux.js) ; absent, il est lu ; null : service injoignable.
async function actualiser(etat) {
  try {
    const e = etat === undefined ? await (await fetch("/api/etat")).json() : etat;
    if (!e) throw new Error("service injoignable");
    afficher(e);
    const h = await (await fetch("/api/historique")).json();
    const liste = document.getElementById("historique");
    if (liste.dataset.empreinte !== JSON.stringify(h.slice(0, 15))) {
      liste.dataset.empreinte = JSON.stringify(h.slice(0, 15));
      liste.replaceChildren(...h.slice(0, 15).map(e =>
        el("li", "", `${heure(e.t)} · ${e.titre} : ${LIBELLES[e.de] ?? "—"} → ${LIBELLES[e.a]}`)));
    }
  } catch {
    // Service arrêté : le dire clairement plutôt que de laisser un vieil état affiché.
    document.getElementById("global-pastille").className = "pastille grande critique";
    document.getElementById("global-titre").textContent = "Service de supervision injoignable";
    favicon("critique");
  }
}

// Relance : on attend que tous les contrôles aient une mesure postérieure au clic (60 s au plus), en réaffichant
// au fur et à mesure. Une source indisponible (note, ex. WSL arrêté) garde sa mesure ancienne : on ne l'attend pas.
async function relancerControles() {
  const debut = Date.now();
  await fetch("/api/relancer", { method: "POST" });
  while (Date.now() - debut < 60000) {
    await new Promise(ok => setTimeout(ok, 1500));
    if (!Flux.ouvert) await actualiser();    // avec le flux, les résultats arrivent seuls (dernier à jour)
    const controles = dernier ? dernier.groupes.flatMap(g => g.controles) : [];
    if (controles.length && controles.every(c => c.note || new Date(c.mesure) >= debut - 1000)) break;
  }
}
document.getElementById("relancer").addEventListener("click", async e => {
  const bouton = e.currentTarget;
  bouton.disabled = true;
  bouton.textContent = "Contrôles en cours…";
  await relancerControles();
  bouton.disabled = false;
  bouton.textContent = "Relancer les contrôles";
});

// --- Mode widget : barre S / M / L (S et M rendent la main à la fenêtre Tk du widget), cadenas, poignée
// de redimensionnement (la fenêtre, sans bordure, est redimensionnée par vue_web.py). ---
if (WIDGET) {
  const barre = document.getElementById("barre-widget"), poignee = document.getElementById("poignee-widget");
  const glisser = barre.querySelector(".glisser-widget"), verrou = document.getElementById("widget-verrou");
  barre.hidden = false;
  // Un clic n'importe où dans la page fait passer la fenêtre devant (vue_web.py, premier_plan).
  document.addEventListener("pointerdown", () => window.pywebview?.api.premier_plan(), true);
  const bureau = corps => fetch("/api/bureau", { method: "POST", headers: { "Content-Type": "application/json" },
                                                  body: JSON.stringify(corps) }).then(r => r.json());
  const appliquerVerrou = v => {
    verrou.textContent = v ? "🔒" : "🔓";
    verrou.title = v ? "Déverrouiller" : "Verrouiller (ni déplacement ni redimensionnement)";
    verrou.classList.toggle("choisi", v);
    glisser.classList.toggle("pywebview-drag-region", !v);
    poignee.hidden = v;
  };
  fetch("/api/bureau").then(r => r.json()).then(b => appliquerVerrou(b.verrou)).catch(() => appliquerVerrou(false));
  verrou.addEventListener("click", () => bureau({ verrou: !verrou.classList.contains("choisi") }).then(b => appliquerVerrou(b.verrou)));
  const relancer = document.getElementById("widget-relancer");
  relancer.addEventListener("click", async () => {
    if (relancer.classList.contains("tourne")) return;
    relancer.classList.add("tourne");
    await relancerControles();
    relancer.classList.remove("tourne");
  });
  barre.querySelectorAll("[data-mode]").forEach(b => b.addEventListener("click", () => {
    if (b.dataset.mode !== "L") bureau({ mode: b.dataset.mode });  // la fenêtre Tk reprend la main
  }));
  poignee.addEventListener("pointerdown", async ev => {
    ev.preventDefault();
    poignee.setPointerCapture(ev.pointerId);
    const [w0, h0] = await window.pywebview.api.taille(), x0 = ev.screenX, y0 = ev.screenY;
    let attente = false;
    const bouger = e => {
      if (attente) return;  // une demande à la fois : la fenêtre suit sans s'emballer
      attente = true;
      window.pywebview.api.redimensionner(w0 + e.screenX - x0, h0 + e.screenY - y0).finally(() => { attente = false; });
    };
    poignee.addEventListener("pointermove", bouger);
    poignee.addEventListener("pointerup", () => poignee.removeEventListener("pointermove", bouger), { once: true });
  });
}

// État poussé par le service à la connexion puis à chaque changement (flux.js), au lieu d'une lecture toutes les 15 s.
actualiser();
Flux.abonner("etat", e => actualiser(e), "/api/etat");
