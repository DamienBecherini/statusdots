"use strict";
// Heure
function majHeure(el) {
  el.textContent = new Date().toLocaleTimeString("fr-FR",
    el.dataset.secondes ? { hour: "2-digit", minute: "2-digit", second: "2-digit" } : { hour: "2-digit", minute: "2-digit" });
}


setInterval(() => document.querySelectorAll(".mod-heure").forEach(majHeure), 1000);

Onglet.module({
  type: "heure", nom: "Heure", tailles: [24, 200], defaut: { taille: 88, reglages: { secondes: false } },
  rendre(el, r) {
    el.dataset.secondes = r.secondes ? "1" : "";
    majHeure(el);
  },
  reglages(m) {
    const r = m.reglages || {};
    return `<label class="case"><input type="checkbox" data-reglage="secondes" ${r.secondes ? "checked" : ""}> Afficher les secondes</label>`;
  },
});
