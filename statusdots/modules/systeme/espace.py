"""Espace libre de volumes ou de partages réseau.

Paramètres : volumes = [{chemin, nom}], orange_pct (15), rouge_pct (5) en % libre.
Chemin : ~ et variables d'environnement acceptés. Un chemin injoignable (partage éteint, lecteur non monté) donne un état critique.
"""
import os
import shutil

from statusdots.modele import jauge, Resultat


def _go(octets):
    return f"{octets / 1e9:,.0f} Go".replace(",", " ")


def controler(p, ctx):
    orange, rouge = p.get("orange_pct", 15), p.get("rouge_pct", 5)
    resultats = []
    for v in p["volumes"]:
        chemin, nom = os.path.expanduser(os.path.expandvars(v["chemin"])), v.get("nom", v["chemin"])
        cle = f"espace/{nom}"
        try:
            u = shutil.disk_usage(chemin)
        except OSError as e:
            resultats.append(Resultat(cle, nom, "critique", "injoignable", f"{chemin} : {e}"))
            continue
        libre = 100 * u.free / u.total
        etat = "critique" if libre < rouge else "attention" if libre < orange else "ok"
        resultats.append(Resultat(
            cle, nom, etat, f"{libre:.0f} % libre ({_go(u.free)})",
            f"{chemin} : {_go(u.free)} libres sur {_go(u.total)} ; seuils {orange} % / {rouge} % libres.",
            {"libre": u.free, "total": u.total,
             "jauges": [jauge("", 100 - libre, u.total, [100 - orange, 100 - rouge])]}))
    return resultats
