"use strict";
// Weather (Open-Meteo, no key)
function time(code) {
  if (code === 0) return ["sun", "Ciel dégagé"];
  if (code <= 2) return ["cloud", "Peu nuageux"];
  if (code === 3) return ["cloud", "Couvert"];
  if (code <= 48) return ["cloud", "Brouillard"];
  if (code <= 57) return ["cloud-drizzle", "Bruine"];
  if (code <= 67 || (code >= 80 && code <= 82)) return ["cloud-rain", "Pluie"];
  if (code <= 77 || code === 85 || code === 86) return ["cloud-snow", "Neige"];
  return ["cloud-lightning", "Orage"];
}

async function updateWeather(el, r) {
  try {
    const url = `https://api.open-meteo.com/v1/forecast?latitude=${r.latitude}&longitude=${r.longitude}` +
                "&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code&timezone=auto";
    const c = (await (await fetch(url)).json()).current;
    const [ico, label] = time(c.weather_code);
    el.innerHTML = `<div class="city" title="${label}">${escape(r.name)} ${icon(ico)} ${Math.round(c.temperature_2m)}°</div>` +
      (r.details ? `<div class="details"><div><b>${Math.round(c.apparent_temperature)}°</b>Ressenti</div>` +
                   `<div><b>${c.relative_humidity_2m} %</b>Humidité</div></div>` : "");
  } catch {
    el.innerHTML = `<div class="city">${escape(r.name)}</div>`;
  }
}

let citySearch = null;
function searchCity(field) {
  clearTimeout(citySearch);
  citySearch = setTimeout(async () => {
    const zone = field.closest(".card").querySelector(".results");
    const q = field.value.trim();
    if (q.length < 2) { zone.innerHTML = ""; return; }
    try {
      const d = await (await fetch(`https://geocoding-api.open-meteo.com/v1/search?name=${encodeURIComponent(q)}&count=6&language=fr`)).json();
      zone.innerHTML = (d.results || []).map(v =>
        `<button data-action="choose-city" data-name="${escape(v.name)}" data-lat="${v.latitude}" data-lon="${v.longitude}">` +
        `${escape(v.name)} <small>${escape([v.admin1, v.country].filter(Boolean).join(", "))}</small></button>`).join("") ||
        '<p class="hint">Aucune ville trouvée.</p>';
    } catch { zone.innerHTML = '<p class="hint">Recherche impossible (connexion ?).</p>'; }
  }, 350);
}


setInterval(ifVisible(() => R && R.modules.filter(m => m.active && m.type === "weather").forEach(m => {
  const el = document.querySelector(`.module[data-id="${m.id}"]`);
  if (el && m.settings.latitude != null) updateWeather(el, m.settings);
})), 15 * 60000);

Tab.module({
  type: "weather", name: "Météo", sizes: [12, 40], fallback: { size: 20, settings: { name: "", latitude: null, longitude: null, details: true } },
  render(el, r) {
    el.innerHTML = `<div class="city">${escape(r.name || "Choisir une ville dans les réglages")}</div>`;
    if (r.latitude != null) updateWeather(el, r);
  },
  settings(m) {
    const r = m.settings || {};
    return `${field("Ville", `<input type="text" data-action="search-city" value="${escape(r.name || "")}" placeholder="Rechercher une ville…">`,
              r.latitude != null ? `Coordonnées : ${r.latitude}, ${r.longitude}` : "")}
      <div class="results"></div>
      <label class="case"><input type="checkbox" data-setting="details" ${r.details ? "checked" : ""}> Ressenti et humidité</label>`;
  },
  input(t) { if (t.dataset.action === "search-city") searchCity(t); },
  actions: {
    "choose-city"(b, m) {
      Object.assign(m.settings, { name: b.dataset.name, latitude: Number(b.dataset.lat), longitude: Number(b.dataset.lon) });
      change(false, m);
      drawPanel();
    },
  },
});
