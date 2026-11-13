"""Relevé de l'état des dépôts git sous des dossiers racines.

Autonome (bibliothèque standard seulement) : le contrôle `git` l'exécute tel
quel côté Windows, et l'envoie à `python3 -` dans WSL pour les dépôts Linux.

Usage : python git_releve.py <racine>[:profondeur] ...   → JSON sur la sortie standard
"""
import json
import os
import subprocess
import sys

_NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _git(repo, *args):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, timeout=60,
                       creationflags=_NO_WIN)
    return r.returncode, r.stdout.decode("utf-8", "replace")


def find(root, depth):
    root = os.path.expanduser(root)
    if os.path.isdir(os.path.join(root, ".git")):
        yield root
        return
    if depth <= 0:
        return
    try:
        entries = sorted(os.scandir(root), key=lambda e: e.name.lower())
    except OSError:
        return
    for e in entries:
        if e.is_dir(follow_symlinks=False) and not e.name.startswith(".") and e.name != "node_modules":
            yield from find(e.path, depth - 1)


def sample(repo):
    d = {"path": repo, "name": os.path.basename(repo.rstrip("/\\"))}
    _, d["branch"] = _git(repo, "branch", "--show-current")
    d["branch"] = d["branch"].strip()
    _, remotes = _git(repo, "remote")
    d["remote"] = bool(remotes.strip())
    code, upstream = _git(repo, "rev-parse", "--abbrev-ref", "@{u}")
    d["upstream"] = upstream.strip() if code == 0 else None
    d["unpushed"], d["oldest_unpushed"] = 0, None
    if d["upstream"]:
        _, dates = _git(repo, "log", "@{u}..HEAD", "--format=%ct")
        dates = [int(x) for x in dates.split()]
        d["unpushed"] = len(dates)
        d["oldest_unpushed"] = min(dates) if dates else None
    _, status = _git(repo, "status", "--porcelain", "-z", "--untracked-files=normal")
    paths = [e[3:] for e in status.split("\0") if len(e) > 3]
    mtimes = []
    for c in paths:
        try:
            mtimes.append(os.stat(os.path.join(repo, c)).st_mtime)
        except OSError:
            pass  # fichier supprimé, ou 2e moitié d'un renommage
    d["modified"] = len(paths)
    d["oldest_change"] = min(mtimes) if mtimes else None
    return d


def main(args):
    repos = []
    for a in args:
        root, _, depth = a.rpartition(":") if a.rpartition(":")[2].isdigit() else (a, "", "0")
        repos.extend(find(root, int(depth)))
    print(json.dumps([sample(d) for d in repos]))


if __name__ == "__main__":
    main(sys.argv[1:])
