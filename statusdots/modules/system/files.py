"""Size of files that grow without warning (WSL virtual disks, Docker…).

Parameters: files = [{path, name}], orange_gb (80), red_gb (120). Path: ~ and variables accepted.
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
