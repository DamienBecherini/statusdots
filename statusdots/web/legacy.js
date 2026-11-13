"use strict";
// TRANSITION(english-v1): remove in wave 3 (with its <script> tags in index.html and tab.html).
// Before the English rename, the pages kept their choices under French names: this browser's saved settings are
// moved once to the new keys, and old links (/?vue=schema, &sauv=321, &sel=donnee:coffre) are rewritten.
(() => {
  const KEYS = {
    "supervision-groupes": "supervision-groups", "supervision-vue": "supervision-view",
    "supervision-parties": "supervision-parts", "supervision-liste": "supervision-items",
    "supervision-sauvegardes": "supervision-backups", "supervision-cadres": "supervision-frames",
    "supervision-ordre": "supervision-order", "supervision-tailles": "supervision-sizes",
    "supervision-disposition": "supervision-layout", "supervision-largeurs": "supervision-widths",
    "supervision-dessous": "supervision-below", "supervision-partages": "supervision-shares",
    "onglet-popup-position": "tab-popup-position", "voir-faites": "see-done",
  };
  const VALUES = { liste: "list", sauvegardes: "backups", flux: "flow" };
  const TYPES = { donnee: "dataset", flux: "flow", disque: "drive" };
  try {
    for (const [old, key] of Object.entries(KEYS)) {
      const v = localStorage.getItem(old);
      if (v === null) continue;
      if (localStorage.getItem(key) === null) localStorage.setItem(key, VALUES[v] ?? v);
      localStorage.removeItem(old);
    }
  } catch { /* storage unavailable */ }
  const q = new URLSearchParams(location.search);
  let changed = false;
  for (const [old, key] of [["vue", "view"], ["sauv", "backup"], ["sel", "selection"]]) {
    if (!q.has(old)) continue;
    let v = q.get(old);
    if (key === "selection") {
      const [type, id] = v.split(":");
      v = `${TYPES[type] ?? type}:${id ?? ""}`;
    } else v = VALUES[v] ?? v;
    q.delete(old);
    if (!q.has(key)) q.set(key, v);
    changed = true;
  }
  if (changed) history.replaceState(null, "", `${location.pathname}?${q}${location.hash}`);
})();
