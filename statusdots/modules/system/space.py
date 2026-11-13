"""Espace libre de volumes ou de partages réseau.

Paramètres : volumes = [{chemin, nom}], orange_pct (15), rouge_pct (5) en % libre.
Chemin : ~ et variables d'environnement acceptés. Un chemin injoignable (partage éteint, lecteur non monté) donne un état critique.
"""
import os
import shutil

from statusdots.model import gauge, Result


def _gb(bytes):
    return f"{bytes / 1e9:,.0f} Go".replace(",", " ")


def check(p, ctx):
    orange, red = p.get("orange_pct", 15), p.get("red_pct", 5)
    results = []
    for v in p["volumes"]:
        path, name = os.path.expanduser(os.path.expandvars(v["path"])), v.get("name", v["path"])
        key = f"space/{name}"
        try:
            u = shutil.disk_usage(path)
        except OSError as e:
            results.append(Result(key, name, "critical", "injoignable", f"{path} : {e}"))
            continue
        free = 100 * u.free / u.total
        state = "critical" if free < red else "warning" if free < orange else "ok"
        results.append(Result(
            key, name, state, f"{free:.0f} % libre ({_gb(u.free)})",
            f"{path} : {_gb(u.free)} libres sur {_gb(u.total)} ; seuils {orange} % / {red} % libres.",
            {"free": u.free, "total": u.total,
             "gauges": [gauge("", 100 - free, u.total, [100 - orange, 100 - red])]}))
    return results
