"use strict";
// Connexion : le service teste l'accès à Internet (résultat gardé 5 s, donc une requête quel que soit
// le nombre d'onglets) ; la page le demande toutes les 15 s, seulement quand elle est visible.
const ETATS_CONNEXION = { ok: "En ligne", lente: "Connexion lente", hors_ligne: "Hors ligne" };
let derniereConnexion = null;

async function majConnexion(el) {
  let c;
  try { c = await (await fetch("/api/connexion")).json(); } catch { c = { etat: "inconnu", ms: null }; }
  if (el) {
    el.querySelector("i").className = `pastille ${c.etat}`;
    el.querySelector("span").textContent = (ETATS_CONNEXION[c.etat] || "Service injoignable") + (c.ms != null ? ` · ${c.ms} ms` : "");
    el.title = `Connexion à Internet, vérifiée toutes les 15 s (dernière : ${new Date().toLocaleTimeString("fr-FR")})`;
  }
  if (c.etat !== "hors_ligne" && derniereConnexion === "hors_ligne" && photoEnAttente()) chargerPhoto(photoVoulue);
  derniereConnexion = c.etat;
}


setInterval(siVisible(() => {
  const els = document.querySelectorAll(".mod-connexion");
  els.length ? els.forEach(majConnexion) : majConnexion(null);
}), 15000);
document.addEventListener("visibilitychange", siVisible(() => document.querySelectorAll(".mod-connexion").forEach(majConnexion)));

Onglet.module({
  type: "connexion", nom: "Connexion Internet", tailles: [9, 24], defaut: { taille: 12, reglages: {} },
  rendre(el) {
    el.innerHTML = '<i class="pastille"></i><span>…</span>';
    majConnexion(el);
  },
  pret() { if (!document.querySelector(".mod-connexion")) majConnexion(null); },   // la photo se recharge au retour du réseau
});
