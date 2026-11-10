"use strict";
// --- Tâches (comme le widget de Tabliss) --------------------------------------------------------
// ○ à faire / ✓ faite (un clic bascule) ; texte modifiable au clic, l'icône devient une corbeille pendant
// la saisie ; texte vidé = tâche supprimée ; tâches faites masquées, le bouton rond du bas les affiche.
// Données côté serveur (taches.json), communes à tous les onglets.

let listeTaches = [];
let voirFaites = false;
try { voirFaites = localStorage.getItem("voir-faites") === "1"; } catch {}

async function appelTaches(chemin, corps) {
  listeTaches = await poster("/api/taches" + chemin, corps);
  document.querySelectorAll(".mod-taches").forEach(afficherTaches);
}

function ligneTache(t, conteneur) {
  const li = document.createElement("li");
  const bouton = document.createElement("button");
  const texte = document.createElement("span");
  bouton.type = "button";
  const icones = () => {
    const edition = document.activeElement === texte;
    bouton.innerHTML = icone(edition ? "trash-2" : t.fait ? "check-circle" : "circle");
    bouton.title = edition ? "Supprimer" : t.fait ? "Marquer à faire" : "Marquer faite";
  };
  texte.textContent = t.texte;
  texte.contentEditable = "true";
  texte.spellcheck = false;
  // mousedown + preventDefault : le clic sur la corbeille passe avant la perte du focus du texte.
  bouton.addEventListener("mousedown", ev => {
    ev.preventDefault();
    if (document.activeElement === texte) {
      texte.dataset.supprimer = "1";
      texte.blur();
    } else if (t.id) {
      appelTaches("/" + t.id, { fait: !t.fait });
    }
  });
  texte.addEventListener("focus", icones);
  texte.addEventListener("keydown", ev => {
    if (ev.key === "Enter") { ev.preventDefault(); texte.blur(); }
    if (ev.key === "Escape") { texte.textContent = t.texte; texte.blur(); }
  });
  texte.addEventListener("blur", () => {
    const nouveau = texte.dataset.supprimer ? "" : texte.textContent.trim();
    if (!t.id) return nouveau ? appelTaches("", { texte: nouveau }) : afficherTaches(conteneur);
    if (nouveau !== t.texte) return appelTaches("/" + t.id, { texte: nouveau });
    icones();
  });
  icones();
  li.append(bouton, texte);
  return { li, texte };
}

function afficherTaches(el) {
  el.querySelector("ul").replaceChildren(...listeTaches.filter(t => voirFaites || !t.fait).map(t => ligneTache(t, el).li));
  const voir = el.querySelector(".voir-faites");
  voir.innerHTML = icone(voirFaites ? "check-circle" : "circle");
  voir.title = voirFaites ? "Masquer les tâches faites" : "Afficher les tâches faites";
}

function nouvelleTache(el) {
  const { li, texte } = ligneTache({ id: null, texte: "", fait: false }, el);
  el.querySelector("ul").append(li);
  texte.focus();
}

function brancherTaches(el) {
  const ajouter = el.querySelector(".ajouter");
  ajouter.innerHTML = icone("plus");
  ajouter.addEventListener("mousedown", ev => { ev.preventDefault(); nouvelleTache(el); });
  el.querySelector(".voir-faites").addEventListener("click", () => {
    voirFaites = !voirFaites;
    try { localStorage.setItem("voir-faites", voirFaites ? "1" : "0"); } catch {}
    document.querySelectorAll(".mod-taches").forEach(afficherTaches);
  });
  afficherTaches(el);
}

// Raccourci « T » (comme Tabliss), sauf pendant une saisie.
document.addEventListener("keydown", ev => {
  const a = document.activeElement;
  const saisie = a.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(a.tagName);
  const el = document.querySelector(".mod-taches");
  if (el && ev.key.toLowerCase() === "t" && !ev.ctrlKey && !ev.altKey && !ev.metaKey && !saisie) {
    ev.preventDefault();
    nouvelleTache(el);
  }
});

Onglet.module({
  type: "taches", nom: "Tâches", tailles: [12, 40], defaut: { taille: 20, reglages: {} },
  async charger() { listeTaches = await fetch("/api/taches").then(r => r.json()); },
  rendre(el) {
    el.innerHTML = '<ul></ul><div class="actions"><button type="button" class="ajouter" title="Ajouter une tâche (raccourci : T)"></button>' +
                   '<button type="button" class="voir-faites"></button></div>';
    brancherTaches(el);
  },
});
