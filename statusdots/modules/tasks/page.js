"use strict";
// --- Tâches (comme le widget de Tabliss) --------------------------------------------------------
// ○ à faire / ✓ faite (un clic bascule) ; texte modifiable au clic, l'icône devient une corbeille pendant
// la saisie ; texte vidé = tâche supprimée ; tâches faites masquées, le bouton rond du bas les affiche.
// Données côté serveur (taches.json), communes à tous les onglets.

let itemsTasks = [];
let seeDone = false;
try { seeDone = localStorage.getItem("see-done") === "1"; } catch {}

async function callTasks(path, body) {
  itemsTasks = await post("/api/tasks" + path, body);
  document.querySelectorAll(".mod-tasks").forEach(displayTasks);
}

function rowTask(t, container) {
  const li = document.createElement("li");
  const button = document.createElement("button");
  const text = document.createElement("span");
  button.type = "button";
  const icons = () => {
    const editing = document.activeElement === text;
    button.innerHTML = icon(editing ? "trash-2" : t.done ? "check-circle" : "circle");
    button.title = editing ? "Supprimer" : t.done ? "Marquer à faire" : "Marquer faite";
  };
  text.textContent = t.text;
  text.contentEditable = "true";
  text.spellcheck = false;
  // mousedown + preventDefault : le clic sur la corbeille passe avant la perte du focus du texte.
  button.addEventListener("mousedown", ev => {
    ev.preventDefault();
    if (document.activeElement === text) {
      text.dataset.delete = "1";
      text.blur();
    } else if (t.id) {
      callTasks("/" + t.id, { done: !t.done });
    }
  });
  text.addEventListener("focus", icons);
  text.addEventListener("keydown", ev => {
    if (ev.key === "Enter") { ev.preventDefault(); text.blur(); }
    if (ev.key === "Escape") { text.textContent = t.text; text.blur(); }
  });
  text.addEventListener("blur", () => {
    const fresh = text.dataset.delete ? "" : text.textContent.trim();
    if (!t.id) return fresh ? callTasks("", { text: fresh }) : displayTasks(container);
    if (fresh !== t.text) return callTasks("/" + t.id, { text: fresh });
    icons();
  });
  icons();
  li.append(button, text);
  return { li, text };
}

function displayTasks(el) {
  el.querySelector("ul").replaceChildren(...itemsTasks.filter(t => seeDone || !t.done).map(t => rowTask(t, el).li));
  const see = el.querySelector(".see-done");
  see.innerHTML = icon(seeDone ? "check-circle" : "circle");
  see.title = seeDone ? "Masquer les tâches faites" : "Afficher les tâches faites";
}

function newTask(el) {
  const { li, text } = rowTask({ id: null, text: "", done: false }, el);
  el.querySelector("ul").append(li);
  text.focus();
}

function wireTasks(el) {
  const add = el.querySelector(".add");
  add.innerHTML = icon("more");
  add.addEventListener("mousedown", ev => { ev.preventDefault(); newTask(el); });
  el.querySelector(".see-done").addEventListener("click", () => {
    seeDone = !seeDone;
    try { localStorage.setItem("see-done", seeDone ? "1" : "0"); } catch {}
    document.querySelectorAll(".mod-tasks").forEach(displayTasks);
  });
  displayTasks(el);
}

// Raccourci « T » (comme Tabliss), sauf pendant une saisie.
document.addEventListener("keydown", ev => {
  const a = document.activeElement;
  const input = a.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(a.tagName);
  const el = document.querySelector(".mod-tasks");
  if (el && ev.key.toLowerCase() === "t" && !ev.ctrlKey && !ev.altKey && !ev.metaKey && !input) {
    ev.preventDefault();
    newTask(el);
  }
});

Tab.module({
  type: "tasks", name: "Tâches", sizes: [12, 40], fallback: { size: 20, settings: {} },
  async load() { itemsTasks = await fetch("/api/tasks").then(r => r.json()); },
  render(el) {
    el.innerHTML = '<ul></ul><div class="actions"><button type="button" class="add" title="Ajouter une tâche (raccourci : T)"></button>' +
                   '<button type="button" class="see-done"></button></div>';
    wireTasks(el);
  },
});
