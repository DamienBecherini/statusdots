"""Relevé de l'état des dépôts git sous des dossiers racines.

Autonome (bibliothèque standard seulement) : le contrôle `git` l'exécute tel
quel côté Windows, et l'envoie à `python3 -` dans WSL pour les dépôts Linux.

Usage : python git_releve.py <racine>[:profondeur] ...   → JSON sur la sortie standard
"""
import json
import os
import subprocess
import sys

_SANS_FENETRE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _git(depot, *args):
    r = subprocess.run(["git", "-C", depot, *args], capture_output=True, timeout=60,
                       creationflags=_SANS_FENETRE)
    return r.returncode, r.stdout.decode("utf-8", "replace")


def trouver(racine, profondeur):
    racine = os.path.expanduser(racine)
    if os.path.isdir(os.path.join(racine, ".git")):
        yield racine
        return
    if profondeur <= 0:
        return
    try:
        entrees = sorted(os.scandir(racine), key=lambda e: e.name.lower())
    except OSError:
        return
    for e in entrees:
        if e.is_dir(follow_symlinks=False) and not e.name.startswith(".") and e.name != "node_modules":
            yield from trouver(e.path, profondeur - 1)


def relever(depot):
    d = {"chemin": depot, "nom": os.path.basename(depot.rstrip("/\\"))}
    _, d["branche"] = _git(depot, "branch", "--show-current")
    d["branche"] = d["branche"].strip()
    _, distants = _git(depot, "remote")
    d["distant"] = bool(distants.strip())
    code, amont = _git(depot, "rev-parse", "--abbrev-ref", "@{u}")
    d["amont"] = amont.strip() if code == 0 else None
    d["non_pousses"], d["plus_ancien_non_pousse"] = 0, None
    if d["amont"]:
        _, dates = _git(depot, "log", "@{u}..HEAD", "--format=%ct")
        dates = [int(x) for x in dates.split()]
        d["non_pousses"] = len(dates)
        d["plus_ancien_non_pousse"] = min(dates) if dates else None
    _, statut = _git(depot, "status", "--porcelain", "-z", "--untracked-files=normal")
    chemins = [e[3:] for e in statut.split("\0") if len(e) > 3]
    mtimes = []
    for c in chemins:
        try:
            mtimes.append(os.stat(os.path.join(depot, c)).st_mtime)
        except OSError:
            pass  # fichier supprimé, ou 2e moitié d'un renommage
    d["modifies"] = len(chemins)
    d["plus_ancienne_modif"] = min(mtimes) if mtimes else None
    return d


def main(args):
    depots = []
    for a in args:
        racine, _, prof = a.rpartition(":") if a.rpartition(":")[2].isdigit() else (a, "", "0")
        depots.extend(trouver(racine, int(prof)))
    print(json.dumps([relever(d) for d in depots]))


if __name__ == "__main__":
    main(sys.argv[1:])
