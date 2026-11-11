"use strict";
// Services locaux ([[service_local]] de la configuration, ex. mon-service) : état relu toutes les 2 s pendant un
// démarrage, 15 s sinon ; un module affiche le service choisi dans ses réglages (le premier déclaré par défaut),
// avec Lancer/Arrêter et Ouvrir. Chaque service est interrogé à part (/api/services/<id>) : un module s'affiche dès
// que le sien répond, sans attendre les autres.
const ETATS_SERVICE = { arrete: ["Arrêté", "inconnu"], demarrage: ["Démarrage…", "attention"], pret: ["En marche", "ok"],
                        erreur: ["Erreur", "critique"] };
let servicesConnus = {}, ordreServices = [], listeServices = null, prochainService = 0, majServicesEnCours = null;

// Services déclarés (id, nom, url), sans vérification : réponse immédiate, lue une fois.
async function chargerListeServices() {
  if (listeServices) return listeServices;
  try {
    const r = await fetch("/api/services?etat=0");
    listeServices = r.status === 404 ? [] : await r.json();
  } catch { return null; /* service de supervision injoignable */ }
  ordreServices = listeServices.map(s => s.id);
  return listeServices;
}

// Une seule mise à jour à la fois : au chargement, chaque module la demande.
function majServices() {
  majServicesEnCours ||= majServicesMaintenant().finally(() => { majServicesEnCours = null; });
  return majServicesEnCours;
}

async function majServicesMaintenant() {
  const liste = await chargerListeServices();
  const modules = [...document.querySelectorAll(".mod-service")];
  if (!liste) {
    modules.forEach(el => afficherService(el, null, null));
    prochainService = Date.now() + 15000;
    return;
  }
  for (const el of modules) {
    if (!ordreServices.includes(el.dataset.service)) el.dataset.service = ordreServices[0] || "";
    const d = liste.find(s => s.id === el.dataset.service);
    if (d && !servicesConnus[d.id]) el.querySelector(".titre-ia").textContent = d.nom;   // nom tout de suite
    if (!d) afficherService(el, null, liste);
  }
  let actif = false, occupe = false;
  const ids = [...new Set(modules.map(el => el.dataset.service).filter(Boolean))];
  await Promise.all(ids.map(async id => {
    let s = null, joignable = true;
    try {
      const r = await fetch(`/api/services/${encodeURIComponent(id)}`);
      if (r.ok) s = await r.json();
    } catch { joignable = false; }
    if (s) servicesConnus[id] = s;
    for (const el of document.querySelectorAll(".mod-service")) {
      if (el.dataset.service !== id) continue;
      // Fin de l'attente : état visé atteint, erreur, ou délai dépassé.
      const attente = el.dataset.attente;
      if (attente && s && (s.etat === (attente === "demarrer" ? "pret" : "arrete") || s.etat === "erreur"
                           || Date.now() > Number(el.dataset.attenteFin))) delete el.dataset.attente;
      afficherService(el, s, joignable ? liste : null);
      actif ||= !!el.dataset.attente || (!!s && s.etat === "demarrage");
      occupe ||= !!s?.occupe;
    }
  }));
  prochainService = Date.now() + (actif ? 2000 : occupe ? 5000 : 15000);  // l'activité affichée (« lot 3/22 ») reste à jour
}

// Temps restant annoncé par le service : « reste ~12 min », arrondi à la minute.
function resteTravail(s) {
  if (s == null) return "";
  if (s < 60) return " · fin imminente";
  const min = Math.round(s / 60);
  return ` · reste ~${min >= 60 ? `${Math.floor(min / 60)} h ${String(min % 60).padStart(2, "0")}` : `${min} min`}`;
}

function afficherService(el, s, liste) {
  const attente = el.dataset.attente;
  let [libelle, couleur] = !liste ? ["Supervision injoignable", "inconnu"]
                         : s ? ETATS_SERVICE[s.etat] || [s.etat, "inconnu"] : ["Aucun service [[service_local]] configuré", "inconnu"];
  if (s?.etat === "pret" && (s.occupe || s.activite)) libelle = `En marche · ${s.activite || "occupé"}${resteTravail(s.reste_travail_s)}`;
  const reste = s?.inactivite?.restant_s;
  el.title = s?.occupe ? "Travail en cours : pas d'arrêt automatique"
           : s?.etat === "pret" && reste != null ? `Sans activité, arrêt automatique dans ${Math.ceil(reste / 60)} min` : "";
  if (attente) [libelle, couleur] = [attente === "demarrer" ? "Démarrage…" : "Arrêt…", "attention"];
  el.querySelector("i").className = `pastille ${couleur}`;
  el.querySelector(".titre-ia").textContent = s ? s.nom : "Service local";
  el.querySelector(".etat-ia").textContent = libelle;
  const lancer = el.querySelector(".lancer");
  lancer.textContent = attente ? (attente === "demarrer" ? "Démarrage…" : "Arrêt…")
                     : s && ["pret", "demarrage"].includes(s.etat) ? "Arrêter" : "Lancer";
  lancer.classList.toggle("attente", !!attente);
  lancer.disabled = !s || !!attente;
  el.querySelector(".ouvrir").disabled = !s || s.etat !== "pret" || attente === "arreter";
  el.querySelector(".ouvrir").title = s ? s.url : "";
  if (!attente) afficherErreurModule(el, s && s.etat === "erreur" ? `${s.message}\n${s.journal}` : "");
}


setInterval(siVisible(() => { if (Date.now() >= prochainService && document.querySelector(".mod-service")) majServices(); }), 1000);

Onglet.module({
  type: "service", nom: "Service local", tailles: [9, 24], defaut: { taille: 13, reglages: { service: "" } },
  rendre(el, r) {
    el.dataset.service = r.service || "";
    el.innerHTML = '<div class="ligne"><i class="pastille"></i><span class="titre-ia">…</span><small class="etat-ia">…</small></div>' +
      '<div class="boutons"><button type="button" class="lancer"></button><button type="button" class="ouvrir">Ouvrir</button></div>' +
      '<div class="erreur-ia" hidden></div>';
    el.querySelector(".lancer").addEventListener("click", async ev => {
      const s = servicesConnus[el.dataset.service];
      if (!s || el.dataset.attente) return;
      // Le bouton reste en attente (roue) jusqu'à ce que /api/services montre l'état visé, une erreur, ou 90 s.
      const action = ["pret", "demarrage"].includes(s.etat) ? "arreter" : "demarrer";
      if (action === "arreter" && s.occupe && !confirm(`${s.nom} travaille${s.activite ? ` (${s.activite})` : ""}. L'arrêter quand même ?`)) return;
      el.dataset.attente = action;
      el.dataset.attenteFin = String(Date.now() + 90000);
      afficherErreurModule(el, "");
      afficherService(el, s, true);
      try {
        await poster(`/api/services/${encodeURIComponent(s.id)}/${action}`);
      } catch (e) { afficherErreurModule(el, e.message); delete el.dataset.attente; }
      prochainService = 0;
      majServices();
    });
    el.querySelector(".ouvrir").addEventListener("click", () => {
      const s = servicesConnus[el.dataset.service];
      if (s) window.open(s.url, "_blank", "noopener");
    });
    majServices();
  },
  reglages(m) {
    const r = m.reglages || {};
    return champ("Service", ordreServices.length
      ? `<select data-reglage="service">${ordreServices.map(id => `<option value="${echapper(id)}"${(r.service || ordreServices[0]) === id ? " selected" : ""}>${echapper((listeServices || []).find(s => s.id === id)?.nom || id)}</option>`).join("")}</select>`
      : '<p class="aide">Aucun service : ajouter une section [[service_local]] à config.toml.</p>',
      "Services déclarés dans config.toml ([[service_local]]) : seuls eux peuvent être lancés.");
  },
});
