"use strict";
// Local services ([[local_service]] of the configuration, for example my-service): state read again every 2 s while
// starting, 15 s otherwise; a module shows the service chosen in its settings (the first declared by default),
// with Start/Stop and Open. Each service is asked separately (/api/services/<id>): a module shows up as soon as
// its own answers, without waiting for the others.
const STATES_SERVICE = { stopped: ["Arrêté", "unknown"], starting: ["Démarrage…", "warning"], ready: ["En marche", "ok"],
                        error: ["Erreur", "critical"] };
let servicesKnown = {}, orderServices = [], itemsServices = null, upcomingService = 0, updateServicesRunning = null;

// Declared services (id, name, url), not checked: immediate answer, read once.
async function loadItemsServices() {
  if (itemsServices) return itemsServices;
  try {
    const r = await fetch("/api/services?state=0");
    itemsServices = r.status === 404 ? [] : await r.json();
  } catch { return null; /* service de supervision injoignable */ }
  orderServices = itemsServices.map(s => s.id);
  return itemsServices;
}

// A single update at a time: on load, each module asks for it.
function updateServices() {
  updateServicesRunning ||= updateServicesNow().finally(() => { updateServicesRunning = null; });
  return updateServicesRunning;
}

async function updateServicesNow() {
  const items = await loadItemsServices();
  const modules = [...document.querySelectorAll(".mod-service")];
  if (!items) {
    modules.forEach(el => displayService(el, null, null));
    upcomingService = Date.now() + 15000;
    return;
  }
  for (const el of modules) {
    if (!orderServices.includes(el.dataset.service)) el.dataset.service = orderServices[0] || "";
    const d = items.find(s => s.id === el.dataset.service);
    if (d && !servicesKnown[d.id]) el.querySelector(".title-ai").textContent = d.name;   // nom tout de suite
    if (!d) displayService(el, null, items);
  }
  let active = false, busy = false;
  const ids = [...new Set(modules.map(el => el.dataset.service).filter(Boolean))];
  await Promise.all(ids.map(async id => {
    let s = null, reachable = true;
    try {
      const r = await fetch(`/api/services/${encodeURIComponent(id)}`);
      if (r.ok) s = await r.json();
    } catch { reachable = false; }
    if (s) servicesKnown[id] = s;
    for (const el of document.querySelectorAll(".mod-service")) {
      if (el.dataset.service !== id) continue;
      // End of the wait: target state reached, error, or delay exceeded.
      const waiting = el.dataset.waiting;
      if (waiting && s && (s.state === (waiting === "start" ? "ready" : "stopped") || s.state === "error"
                           || Date.now() > Number(el.dataset.waitingEnd))) delete el.dataset.waiting;
      displayService(el, s, reachable ? items : null);
      active ||= !!el.dataset.waiting || (!!s && s.state === "starting");
      busy ||= !!s?.busy;
    }
  }));
  upcomingService = Date.now() + (active ? 2000 : busy ? 5000 : 15000);  // the activity shown (« lot 3/22 ») stays up to date
}

// Remaining time announced by the service: « reste ~12 min », rounded to the minute.
function remainingWork(s) {
  if (s == null) return "";
  if (s < 60) return " · fin imminente";
  const min = Math.round(s / 60);
  return ` · reste ~${min >= 60 ? `${Math.floor(min / 60)} h ${String(min % 60).padStart(2, "0")}` : `${min} min`}`;
}

function displayService(el, s, items) {
  const waiting = el.dataset.waiting;
  let [label, color] = !items ? ["Supervision injoignable", "unknown"]
                         : s ? STATES_SERVICE[s.state] || [s.state, "unknown"] : ["Aucun service [[local_service]] configuré", "unknown"];
  if (s?.state === "ready" && (s.busy || s.activity)) label = `En marche · ${s.activity || "occupé"}${remainingWork(s.remaining_work_s)}`;
  const remaining = s?.idle?.remaining_s;
  el.title = s?.busy ? "Travail en cours : pas d'arrêt automatique"
           : s?.state === "ready" && remaining != null ? `Sans activité, arrêt automatique dans ${Math.ceil(remaining / 60)} min` : "";
  if (waiting) [label, color] = [waiting === "start" ? "Démarrage…" : "Arrêt…", "warning"];
  el.querySelector("i").className = `dot ${color}`;
  el.querySelector(".title-ai").textContent = s ? s.name : "Service local";
  el.querySelector(".state-ai").textContent = label;
  const launch = el.querySelector(".launch");
  launch.textContent = waiting ? (waiting === "start" ? "Démarrage…" : "Arrêt…")
                     : s && ["ready", "starting"].includes(s.state) ? "Arrêter" : "Lancer";
  launch.classList.toggle("waiting", !!waiting);
  launch.disabled = !s || !!waiting;
  el.querySelector(".open").disabled = !s || s.state !== "ready" || waiting === "stop";
  el.querySelector(".open").title = s ? s.url : "";
  // A refused start (program missing…) leaves the service stopped, not in error: its message stays until the next click.
  if (s && s.state !== "stopped") delete el.dataset.launchError;
  if (!waiting) displayErrorModule(el, s && s.state === "error" ? `${s.message}\n${s.log}` : el.dataset.launchError || "");
}


setInterval(ifVisible(() => { if (Date.now() >= upcomingService && document.querySelector(".mod-service")) updateServices(); }), 1000);

Tab.module({
  type: "service", name: "Service local", sizes: [9, 24], fallback: { size: 13, settings: { service: "" } },
  render(el, r) {
    el.dataset.service = r.service || "";
    el.innerHTML = '<div class="row"><i class="dot"></i><span class="title-ai">…</span><small class="state-ai">…</small></div>' +
      '<div class="buttons"><button type="button" class="launch"></button><button type="button" class="open">Ouvrir</button></div>' +
      '<div class="error-ai" hidden></div>';
    el.querySelector(".launch").addEventListener("click", async ev => {
      const s = servicesKnown[el.dataset.service];
      if (!s || el.dataset.waiting) return;
      // The button keeps waiting (spinner) until /api/services shows the target state, an error, or 90 s.
      const action = ["ready", "starting"].includes(s.state) ? "stop" : "start";
      if (action === "stop" && s.busy && !confirm(`${s.name} travaille${s.activity ? ` (${s.activity})` : ""}. L'arrêter quand même ?`)) return;
      el.dataset.waiting = action;
      el.dataset.waitingEnd = String(Date.now() + 90000);
      delete el.dataset.launchError;
      displayErrorModule(el, "");
      displayService(el, s, true);
      try {
        await post(`/api/services/${encodeURIComponent(s.id)}/${action}`);
      } catch (e) { el.dataset.launchError = e.message; displayErrorModule(el, e.message); delete el.dataset.waiting; }
      upcomingService = 0;
      updateServices();
    });
    el.querySelector(".open").addEventListener("click", () => {
      const s = servicesKnown[el.dataset.service];
      if (s) window.open(s.url, "_blank", "noopener");
    });
    updateServices();
  },
  settings(m) {
    const r = m.settings || {};
    return field("Service", orderServices.length
      ? `<select data-setting="service">${orderServices.map(id => `<option value="${escape(id)}"${(r.service || orderServices[0]) === id ? " selected" : ""}>${escape((itemsServices || []).find(s => s.id === id)?.name || id)}</option>`).join("")}</select>`
      : '<p class="hint">Aucun service : ajouter une section [[local_service]] à config.toml.</p>',
      "Services déclarés dans config.toml ([[service_local]]) : seuls eux peuvent être lancés.");
  },
});
