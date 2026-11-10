"use strict";
// Choix d'une icône parmi toutes les icônes Feather, avec recherche.
function ouvrirChoixIcone(bouton, m, j) {
  const boite = $("#choix-icone");
  const r = bouton.getBoundingClientRect();
  boite.style.left = `${Math.min(r.left, innerWidth - 340)}px`;
  boite.style.top = `${Math.min(r.bottom + 6, innerHeight - 370)}px`;
  boite.innerHTML = '<input type="text" placeholder="Rechercher une icône (en anglais)…"><div class="grille-icones"></div>';
  const grille = boite.querySelector(".grille-icones");
  const remplir = filtre => {
    grille.innerHTML = NOMS_ICONES.filter(n => n.includes(filtre)).map(n =>
      `<button data-icone="${n}" title="${n}">${icone(n)}</button>`).join("");
  };
  remplir("");
  boite.querySelector("input").addEventListener("input", ev => remplir(ev.target.value.trim().toLowerCase()));
  grille.onclick = ev => {
    const choix = ev.target.closest("[data-icone]");
    if (!choix) return;
    m.reglages.liens[j].icone = choix.dataset.icone;
    boite.hidden = true;
    changement(true, m);
  };
  boite.hidden = false;
  boite.querySelector("input").focus();
}
document.addEventListener("mousedown", ev => {
  if (!$("#choix-icone").hidden && !ev.target.closest("#choix-icone, [data-action=icone]")) $("#choix-icone").hidden = true;
});


function deplacerLien(b, m, supprimer) {
  const j = Number(b.closest("[data-lien]").dataset.lien), liens = m.reglages.liens;
  if (supprimer) liens.splice(j, 1);
  else if (j > 0) [liens[j - 1], liens[j]] = [liens[j], liens[j - 1]];
  changement(true, m);
}

Onglet.module({
  type: "liens", nom: "Liens", tailles: [12, 40], defaut: { taille: 22, reglages: { colonnes: 1, nouvel_onglet: false, liens: [] } },
  rendre(el, r) {
    const liens = r.liens || [];
    const lignes = Math.max(1, Math.ceil(liens.length / (r.colonnes || 1)));
    const cible = r.nouvel_onglet ? ' target="_blank" rel="noopener"' : "";
    el.innerHTML = (r.titre ? `<div class="titre-liens">${echapper(r.titre)}</div>` : "") +
      `<div class="grille" style="grid-template-rows: repeat(${lignes}, auto)">` + liens.map(l =>
      `<a href="${echapper(l.url)}"${cible}>${icone(l.icone)}<span>${echapper(l.nom)}</span></a>`).join("") + "</div>";
  },
  reglages(m) {
    const r = m.reglages || {};
    return `${champ("Titre", `<input type="text" data-reglage="titre" value="${echapper(r.titre || "")}" placeholder="Facultatif (Homelab, IA…)">`)}
      ${champ("Colonnes", `<input type="number" min="1" max="8" data-reglage="colonnes" value="${r.colonnes || 1}">`)}
      <label class="case"><input type="checkbox" data-reglage="nouvel_onglet" ${r.nouvel_onglet ? "checked" : ""}> Ouvrir dans un nouvel onglet</label>
      <div class="liste-liens">${(r.liens || []).map((l, j) => `
        <div class="lien" data-lien="${j}">
          <button class="petit" data-action="icone" title="Changer l'icône">${icone(l.icone)}</button>
          <div class="champs">
            <input type="text" data-lien-champ="nom" value="${echapper(l.nom)}" placeholder="Nom">
            <input type="url" data-lien-champ="url" value="${echapper(l.url)}" placeholder="https://…">
          </div>
          <div class="boutons">
            <button class="petit" data-action="lien-monter" title="Monter">${icone("arrow-up")}</button>
            <button class="petit" data-action="lien-supprimer" title="Supprimer">${icone("x")}</button>
          </div>
        </div>`).join("")}</div>
      <button class="bouton" data-action="lien-ajouter">${icone("plus")} Ajouter un lien</button>`;
  },
  saisie(t, m) {
    if (!t.dataset.lienChamp) return;
    m.reglages.liens[Number(t.closest("[data-lien]").dataset.lien)][t.dataset.lienChamp] = t.value;
    changement(false, m);
  },
  actions: {
    "lien-ajouter"(_b, m) { m.reglages.liens.push({ nom: "", url: "https://", icone: "link" }); changement(true, m); },
    "lien-supprimer"(b, m) { deplacerLien(b, m, true); },
    "lien-monter"(b, m) { deplacerLien(b, m, false); },
    icone(b, m) { ouvrirChoixIcone(b, m, Number(b.closest("[data-lien]").dataset.lien)); },
  },
});
