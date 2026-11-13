"use strict";
// Connexion : le service teste l'accès à Internet (résultat gardé 5 s, donc une requête quel que soit
// le nombre d'onglets) ; la page le demande toutes les 15 s, seulement quand elle est visible.
const STATES_CONNECTION = { ok: "En ligne", slow: "Connexion lente", offline: "Hors ligne" };
let lastConnection = null;

async function updateConnection(el) {
  let c;
  try { c = await (await fetch("/api/connection")).json(); } catch { c = { state: "unknown", ms: null }; }
  if (el) {
    el.querySelector("i").className = `dot ${c.state}`;
    el.querySelector("span").textContent = (STATES_CONNECTION[c.state] || "Service injoignable") + (c.ms != null ? ` · ${c.ms} ms` : "");
    el.title = `Connexion à Internet, vérifiée toutes les 15 s (dernière : ${new Date().toLocaleTimeString("fr-FR")})`;
  }
  if (c.state !== "offline" && lastConnection === "offline" && photoPending()) loadPhoto(photoWanted);
  lastConnection = c.state;
}


setInterval(ifVisible(() => {
  const els = document.querySelectorAll(".mod-connection");
  els.length ? els.forEach(updateConnection) : updateConnection(null);
}), 15000);
document.addEventListener("visibilitychange", ifVisible(() => document.querySelectorAll(".mod-connection").forEach(updateConnection)));

Tab.module({
  type: "connection", name: "Connexion Internet", sizes: [9, 24], fallback: { size: 12, settings: {} },
  render(el) {
    el.innerHTML = '<i class="dot"></i><span>…</span>';
    updateConnection(el);
  },
  ready() { if (!document.querySelector(".mod-connection")) updateConnection(null); },   // la photo se recharge au retour du réseau
});
