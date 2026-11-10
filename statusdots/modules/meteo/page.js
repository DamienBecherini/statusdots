"use strict";
// Météo (Open-Meteo, sans clé)
function temps(code) {
  if (code === 0) return ["sun", "Ciel dégagé"];
  if (code <= 2) return ["cloud", "Peu nuageux"];
  if (code === 3) return ["cloud", "Couvert"];
  if (code <= 48) return ["cloud", "Brouillard"];
  if (code <= 57) return ["cloud-drizzle", "Bruine"];
  if (code <= 67 || (code >= 80 && code <= 82)) return ["cloud-rain", "Pluie"];
  if (code <= 77 || code === 85 || code === 86) return ["cloud-snow", "Neige"];
  return ["cloud-lightning", "Orage"];
}

async function majMeteo(el, r) {
  try {
    const url = `https://api.open-meteo.com/v1/forecast?latitude=${r.latitude}&longitude=${r.longitude}` +
                "&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code&timezone=auto";
    const c = (await (await fetch(url)).json()).current;
    const [ico, libelle] = temps(c.weather_code);
    el.innerHTML = `<div class="ville" title="${libelle}">${echapper(r.nom)} ${icone(ico)} ${Math.round(c.temperature_2m)}°</div>` +
      (r.details ? `<div class="details"><div><b>${Math.round(c.apparent_temperature)}°</b>Ressenti</div>` +
                   `<div><b>${c.relative_humidity_2m} %</b>Humidité</div></div>` : "");
  } catch {
    el.innerHTML = `<div class="ville">${echapper(r.nom)}</div>`;
  }
}

let rechercheVille = null;
function chercherVille(champ) {
  clearTimeout(rechercheVille);
  rechercheVille = setTimeout(async () => {
    const zone = champ.closest(".carte").querySelector(".resultats");
    const q = champ.value.trim();
    if (q.length < 2) { zone.innerHTML = ""; return; }
    try {
      const d = await (await fetch(`https://geocoding-api.open-meteo.com/v1/search?name=${encodeURIComponent(q)}&count=6&language=fr`)).json();
      zone.innerHTML = (d.results || []).map(v =>
        `<button data-action="choisir-ville" data-nom="${echapper(v.name)}" data-lat="${v.latitude}" data-lon="${v.longitude}">` +
        `${echapper(v.name)} <small>${echapper([v.admin1, v.country].filter(Boolean).join(", "))}</small></button>`).join("") ||
        '<p class="aide">Aucune ville trouvée.</p>';
    } catch { zone.innerHTML = '<p class="aide">Recherche impossible (connexion ?).</p>'; }
  }, 350);
}


setInterval(siVisible(() => R && R.modules.filter(m => m.actif && m.type === "meteo").forEach(m => {
  const el = document.querySelector(`.module[data-id="${m.id}"]`);
  if (el && m.reglages.latitude != null) majMeteo(el, m.reglages);
})), 15 * 60000);

Onglet.module({
  type: "meteo", nom: "Météo", tailles: [12, 40], defaut: { taille: 20, reglages: { nom: "", latitude: null, longitude: null, details: true } },
  rendre(el, r) {
    el.innerHTML = `<div class="ville">${echapper(r.nom || "Choisir une ville dans les réglages")}</div>`;
    if (r.latitude != null) majMeteo(el, r);
  },
  reglages(m) {
    const r = m.reglages || {};
    return `${champ("Ville", `<input type="text" data-action="chercher-ville" value="${echapper(r.nom || "")}" placeholder="Rechercher une ville…">`,
              r.latitude != null ? `Coordonnées : ${r.latitude}, ${r.longitude}` : "")}
      <div class="resultats"></div>
      <label class="case"><input type="checkbox" data-reglage="details" ${r.details ? "checked" : ""}> Ressenti et humidité</label>`;
  },
  saisie(t) { if (t.dataset.action === "chercher-ville") chercherVille(t); },
  actions: {
    "choisir-ville"(b, m) {
      Object.assign(m.reglages, { nom: b.dataset.nom, latitude: Number(b.dataset.lat), longitude: Number(b.dataset.lon) });
      changement(false, m);
      dessinerPanneau();
    },
  },
});
