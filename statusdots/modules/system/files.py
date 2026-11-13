"""Taille de fichiers qui grossissent sans prévenir (disques virtuels WSL, Docker…).

Paramètres : fichiers = [{chemin, nom}], orange_go (80), rouge_go (120). Chemin : ~ et variables acceptés.
"""
import os

from statusdots.model import Result, by_thresholds


def check(p, ctx):
    orange, red = p.get("orange_gb", 80), p.get("red_gb", 120)
    results = []
    for f in p["files"]:
        name = f.get("name", os.path.basename(f["path"]))
        try:
            gb = os.path.getsize(os.path.expanduser(os.path.expandvars(f["path"]))) / 1e9
        except OSError as e:
            results.append(Result(f"file/{name}", name, "unknown", "introuvable", str(e)))
            continue
        results.append(Result(
            f"file/{name}", name, by_thresholds(gb, orange, red), f"{gb:.0f} Go",
            f"{f['path']}\nSeuils {orange} Go / {red} Go (au-delà : compacter le disque virtuel).",
            {"bytes": round(gb * 1e9)}))
    return results
