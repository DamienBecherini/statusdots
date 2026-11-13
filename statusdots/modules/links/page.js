"use strict";
// Choix d'une icône parmi toutes les icônes Feather, avec recherche.
function openChoiceIcon(button, m, j) {
  const box = $("#choice-icon");
  const r = button.getBoundingClientRect();
  box.style.left = `${Math.min(r.left, innerWidth - 340)}px`;
  box.style.top = `${Math.min(r.bottom + 6, innerHeight - 370)}px`;
  box.innerHTML = '<input type="text" placeholder="Rechercher une icône (en anglais)…"><div class="grid-icons"></div>';
  const grid = box.querySelector(".grid-icons");
  const fill = filter => {
    grid.innerHTML = NAMES_ICONS.filter(n => n.includes(filter)).map(n =>
      `<button data-icon="${n}" title="${n}">${icon(n)}</button>`).join("");
  };
  fill("");
  box.querySelector("input").addEventListener("input", ev => fill(ev.target.value.trim().toLowerCase()));
  grid.onclick = ev => {
    const choice = ev.target.closest("[data-icon]");
    if (!choice) return;
    m.settings.links[j].icon = choice.dataset.icon;
    box.hidden = true;
    change(true, m);
  };
  box.hidden = false;
  box.querySelector("input").focus();
}
document.addEventListener("mousedown", ev => {
  if (!$("#choice-icon").hidden && !ev.target.closest("#choice-icon, [data-action=icon]")) $("#choice-icon").hidden = true;
});


function moveLink(b, m, remove_item) {
  const j = Number(b.closest("[data-link]").dataset.link), links = m.settings.links;
  if (remove_item) links.splice(j, 1);
  else if (j > 0) [links[j - 1], links[j]] = [links[j], links[j - 1]];
  change(true, m);
}

Tab.module({
  type: "links", name: "Liens", sizes: [12, 40], fallback: { size: 22, settings: { columns: 1, new_tab: false, links: [] } },
  render(el, r) {
    const links = r.links || [];
    const rows = Math.max(1, Math.ceil(links.length / (r.columns || 1)));
    const target = r.new_tab ? ' target="_blank" rel="noopener"' : "";
    el.innerHTML = (r.title ? `<div class="title-links">${escape(r.title)}</div>` : "") +
      `<div class="grid" style="grid-template-rows: repeat(${rows}, auto)">` + links.map(l =>
      `<a href="${escape(l.url)}"${target}>${icon(l.icon)}<span>${escape(l.name)}</span></a>`).join("") + "</div>";
  },
  settings(m) {
    const r = m.settings || {};
    return `${field("Titre", `<input type="text" data-setting="title" value="${escape(r.title || "")}" placeholder="Facultatif (Homelab, IA…)">`)}
      ${field("Colonnes", `<input type="number" min="1" max="8" data-setting="columns" value="${r.columns || 1}">`)}
      <label class="case"><input type="checkbox" data-setting="new_tab" ${r.new_tab ? "checked" : ""}> Ouvrir dans un nouvel onglet</label>
      <div class="items-links">${(r.links || []).map((l, j) => `
        <div class="link" data-link="${j}">
          <button class="small" data-action="icon" title="Changer l'icône">${icon(l.icon)}</button>
          <div class="fields">
            <input type="text" data-link-field="name" value="${escape(l.name)}" placeholder="Nom">
            <input type="url" data-link-field="url" value="${escape(l.url)}" placeholder="https://…">
          </div>
          <div class="buttons">
            <button class="small" data-action="link-raise" title="Monter">${icon("arrow-up")}</button>
            <button class="small" data-action="link-delete" title="Supprimer">${icon("x")}</button>
          </div>
        </div>`).join("")}</div>
      <button class="button" data-action="link-add">${icon("more")} Ajouter un lien</button>`;
  },
  input(t, m) {
    if (!t.dataset.linkField) return;
    m.settings.links[Number(t.closest("[data-link]").dataset.link)][t.dataset.linkField] = t.value;
    change(false, m);
  },
  actions: {
    "link-add"(_b, m) { m.settings.links.push({ name: "", url: "https://", icon: "link" }); change(true, m); },
    "link-delete"(b, m) { moveLink(b, m, true); },
    "link-raise"(b, m) { moveLink(b, m, false); },
    icon(b, m) { openChoiceIcon(b, m, Number(b.closest("[data-link]").dataset.link)); },
  },
});
