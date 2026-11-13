"use strict";
// Heure
function updateClock(el) {
  el.textContent = new Date().toLocaleTimeString("fr-FR",
    el.dataset.seconds ? { hour: "2-digit", minute: "2-digit", second: "2-digit" } : { hour: "2-digit", minute: "2-digit" });
}


setInterval(() => document.querySelectorAll(".mod-clock").forEach(updateClock), 1000);

Tab.module({
  type: "clock", name: "Heure", sizes: [24, 200], fallback: { size: 88, settings: { seconds: false } },
  render(el, r) {
    el.dataset.seconds = r.seconds ? "1" : "";
    updateClock(el);
  },
  settings(m) {
    const r = m.settings || {};
    return `<label class="case"><input type="checkbox" data-setting="seconds" ${r.seconds ? "checked" : ""}> Afficher les secondes</label>`;
  },
});
