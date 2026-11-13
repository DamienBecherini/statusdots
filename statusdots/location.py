"""Emplacement des données du service et des images locales, réglable depuis la page « Nouvel onglet ».

Le seul fichier qui ne bouge jamais est emplacement.json, dans %LOCALAPPDATA%\\supervision (avec le
journal du service) : il dit où sont les données ({"donnees": …, "images": …}). Sans lui, les valeurs
de config.toml s'appliquent.

Données : les fichiers listés dans FICHIERS_DONNEES. Un dossier « contient des données » s'il a le
fichier témoin MARQUEUR. Après un changement, le service redémarre (ses composants gardent leurs chemins).
"""
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

# Linux (service du serveur) : dossier d'état donné par systemd (StateDirectory), sinon ~/.local/state.
FIXED = (Path(os.path.expandvars(r"%LOCALAPPDATA%\supervision")) if os.name == "nt"
        else Path(os.environ.get("STATE_DIRECTORY") or "~/.local/state/supervision").expanduser())
FILE = FIXED / "location.json"
MARKER = "supervision-data.txt"
FILES_DATA = ("state.json", "history.jsonl", "preferences.json", "tab.json", "tasks.json",
                    "exclusions.json", MARKER)
EXTENSIONS_IMAGES = {".jpg", ".jpeg", ".png", ".webp", ".avif"}


def read():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write(**values):
    FIXED.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps({**read(), **values}, ensure_ascii=False, indent=1), encoding="utf-8")


def mark(folder):
    """Dépose le fichier témoin qui signale un dossier de données de l'application."""
    f = Path(folder) / MARKER
    if not f.exists():
        f.write_text("Dossier de données du service de supervision.\n"
                     "Ne pas supprimer : il signale ce dossier lors d'un changement d'emplacement.\n", encoding="utf-8")


def analyze(what, path, current):
    """Ce que contient le dossier visé, pour proposer les bons choix à l'utilisateur."""
    p = Path(os.path.expandvars(path))
    info = {"path": str(p), "exists": p.is_dir(), "same": False, "empty": True,
            "contains_data": False, "images": 0}
    if p.exists() and not p.is_dir():
        info["error"] = "Ce chemin est un fichier, pas un dossier."
        return info
    try:
        info["same"] = p.resolve() == Path(current).resolve()
    except OSError:
        pass
    if p.is_dir():
        content = list(p.iterdir())
        info["empty"] = not content
        info["contains_data"] = (p / MARKER).exists() or (p / "tab.json").exists()
        info["images"] = sum(1 for f in content if f.suffix.lower() in EXTENSIONS_IMAGES)
    if what == "data" and _in(p, Path(current)):
        info["error"] = "Le nouveau dossier ne peut pas être à l'intérieur de l'actuel."
    return info


def _in(p, parent):
    try:
        p.resolve().relative_to(parent.resolve())
        return p.resolve() != parent.resolve()
    except (ValueError, OSError):
        return False


def move_data(current, target, action):
    """action : « deplacer » (cible vide ou sans données), « utiliser » (garder celles de la cible),
    « remplacer » (copier les nôtres par-dessus ; celles de la cible sont gardées en .avant-AAAAMMJJ-HHMM)."""
    current, target = Path(current), Path(os.path.expandvars(target))
    target.mkdir(parents=True, exist_ok=True)
    if action == "use":
        mark(target)
        write(data=str(target))
        return "Les données déjà présentes dans le dossier seront utilisées ; les actuelles restent à leur place."
    timestamp = datetime.now().strftime("%Y%m%d-%H%M")
    copies = []
    for name in FILES_DATA:
        source, dest = current / name, target / name
        if not source.exists():
            continue
        if dest.exists() and action == "replace":
            dest.rename(dest.with_name(f"{dest.name}.avant-{timestamp}"))
        shutil.copy2(source, dest)
        if dest.stat().st_size != source.stat().st_size:
            raise OSError(f"copie incomplète de {name}")
        copies.append(source)
    mark(target)
    write(data=str(target))
    # Les copies sont vérifiées et l'emplacement enregistré : les originaux peuvent partir.
    for source in copies:
        source.unlink(missing_ok=True)
    return f"{len(copies)} fichier(s) déplacé(s) vers {target}."


def move_images(current, target, action):
    """action : « fusionner » (déplacer nos images dans la cible ; nom déjà pris = renommé, rien n'est
    écrasé) ou « utiliser » (pointer vers la cible sans rien déplacer)."""
    current, target = Path(current), Path(os.path.expandvars(target))
    target.mkdir(parents=True, exist_ok=True)
    moved = 0
    if action == "merge" and current.is_dir() and current.resolve() != target.resolve():
        for f in list(current.iterdir()):
            if f.suffix.lower() not in EXTENSIONS_IMAGES:
                continue
            dest = _free(target / f.name)
            shutil.move(str(f), dest)
            details = f.with_suffix(".json")  # crédit d'un favori
            if details.exists():
                shutil.move(str(details), dest.with_suffix(".json"))
            moved += 1
    write(images=str(target))
    return f"{moved} image(s) déplacée(s) vers {target}." if action == "merge" else f"Images lues dans {target}."


def _free(path):
    """Chemin non utilisé : « nom.jpg », sinon « nom (2).jpg », « nom (3).jpg »…"""
    if not path.exists() and not path.with_suffix(".json").exists():
        return path
    n = 2
    while True:
        other = path.with_name(f"{path.stem} ({n}){path.suffix}")
        if not other.exists() and not other.with_suffix(".json").exists():
            return other
        n += 1
