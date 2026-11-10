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
FIXE = (Path(os.path.expandvars(r"%LOCALAPPDATA%\supervision")) if os.name == "nt"
        else Path(os.environ.get("STATE_DIRECTORY") or "~/.local/state/supervision").expanduser())
FICHIER = FIXE / "emplacement.json"
MARQUEUR = "supervision-donnees.txt"
FICHIERS_DONNEES = ("etat.json", "historique.jsonl", "preferences.json", "onglet.json", "taches.json",
                    "exclusions.json", MARQUEUR)
EXTENSIONS_IMAGES = {".jpg", ".jpeg", ".png", ".webp", ".avif"}


def lire():
    try:
        return json.loads(FICHIER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ecrire(**valeurs):
    FIXE.mkdir(parents=True, exist_ok=True)
    FICHIER.write_text(json.dumps({**lire(), **valeurs}, ensure_ascii=False, indent=1), encoding="utf-8")


def marquer(dossier):
    """Dépose le fichier témoin qui signale un dossier de données de l'application."""
    f = Path(dossier) / MARQUEUR
    if not f.exists():
        f.write_text("Dossier de données du service de supervision.\n"
                     "Ne pas supprimer : il signale ce dossier lors d'un changement d'emplacement.\n", encoding="utf-8")


def analyser(quoi, chemin, actuel):
    """Ce que contient le dossier visé, pour proposer les bons choix à l'utilisateur."""
    p = Path(os.path.expandvars(chemin))
    info = {"chemin": str(p), "existe": p.is_dir(), "meme": False, "vide": True,
            "contient_donnees": False, "images": 0}
    if p.exists() and not p.is_dir():
        info["erreur"] = "Ce chemin est un fichier, pas un dossier."
        return info
    try:
        info["meme"] = p.resolve() == Path(actuel).resolve()
    except OSError:
        pass
    if p.is_dir():
        contenu = list(p.iterdir())
        info["vide"] = not contenu
        info["contient_donnees"] = (p / MARQUEUR).exists() or (p / "onglet.json").exists()
        info["images"] = sum(1 for f in contenu if f.suffix.lower() in EXTENSIONS_IMAGES)
    if quoi == "donnees" and _dans(p, Path(actuel)):
        info["erreur"] = "Le nouveau dossier ne peut pas être à l'intérieur de l'actuel."
    return info


def _dans(p, parent):
    try:
        p.resolve().relative_to(parent.resolve())
        return p.resolve() != parent.resolve()
    except (ValueError, OSError):
        return False


def deplacer_donnees(actuel, cible, action):
    """action : « deplacer » (cible vide ou sans données), « utiliser » (garder celles de la cible),
    « remplacer » (copier les nôtres par-dessus ; celles de la cible sont gardées en .avant-AAAAMMJJ-HHMM)."""
    actuel, cible = Path(actuel), Path(os.path.expandvars(cible))
    cible.mkdir(parents=True, exist_ok=True)
    if action == "utiliser":
        marquer(cible)
        ecrire(donnees=str(cible))
        return "Les données déjà présentes dans le dossier seront utilisées ; les actuelles restent à leur place."
    horodatage = datetime.now().strftime("%Y%m%d-%H%M")
    copies = []
    for nom in FICHIERS_DONNEES:
        source, dest = actuel / nom, cible / nom
        if not source.exists():
            continue
        if dest.exists() and action == "remplacer":
            dest.rename(dest.with_name(f"{dest.name}.avant-{horodatage}"))
        shutil.copy2(source, dest)
        if dest.stat().st_size != source.stat().st_size:
            raise OSError(f"copie incomplète de {nom}")
        copies.append(source)
    marquer(cible)
    ecrire(donnees=str(cible))
    # Les copies sont vérifiées et l'emplacement enregistré : les originaux peuvent partir.
    for source in copies:
        source.unlink(missing_ok=True)
    return f"{len(copies)} fichier(s) déplacé(s) vers {cible}."


def deplacer_images(actuel, cible, action):
    """action : « fusionner » (déplacer nos images dans la cible ; nom déjà pris = renommé, rien n'est
    écrasé) ou « utiliser » (pointer vers la cible sans rien déplacer)."""
    actuel, cible = Path(actuel), Path(os.path.expandvars(cible))
    cible.mkdir(parents=True, exist_ok=True)
    deplacees = 0
    if action == "fusionner" and actuel.is_dir() and actuel.resolve() != cible.resolve():
        for f in list(actuel.iterdir()):
            if f.suffix.lower() not in EXTENSIONS_IMAGES:
                continue
            dest = _libre(cible / f.name)
            shutil.move(str(f), dest)
            infos = f.with_suffix(".json")  # crédit d'un favori
            if infos.exists():
                shutil.move(str(infos), dest.with_suffix(".json"))
            deplacees += 1
    ecrire(images=str(cible))
    return f"{deplacees} image(s) déplacée(s) vers {cible}." if action == "fusionner" else f"Images lues dans {cible}."


def _libre(chemin):
    """Chemin non utilisé : « nom.jpg », sinon « nom (2).jpg », « nom (3).jpg »…"""
    if not chemin.exists() and not chemin.with_suffix(".json").exists():
        return chemin
    n = 2
    while True:
        autre = chemin.with_name(f"{chemin.stem} ({n}){chemin.suffix}")
        if not autre.exists() and not autre.with_suffix(".json").exists():
            return autre
        n += 1
