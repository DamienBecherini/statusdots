"""Taille de fichiers qui grossissent sans prévenir (disques virtuels WSL, Docker…).

Paramètres : fichiers = [{chemin, nom}], orange_go (80), rouge_go (120). Chemin : ~ et variables acceptés.
"""
import os

from statusdots.modele import Resultat, selon_seuils


def controler(p, ctx):
    orange, rouge = p.get("orange_go", 80), p.get("rouge_go", 120)
    resultats = []
    for f in p["fichiers"]:
        nom = f.get("nom", os.path.basename(f["chemin"]))
        try:
            go = os.path.getsize(os.path.expanduser(os.path.expandvars(f["chemin"]))) / 1e9
        except OSError as e:
            resultats.append(Resultat(f"fichier/{nom}", nom, "inconnu", "introuvable", str(e)))
            continue
        resultats.append(Resultat(
            f"fichier/{nom}", nom, selon_seuils(go, orange, rouge), f"{go:.0f} Go",
            f"{f['chemin']}\nSeuils {orange} Go / {rouge} Go (au-delà : compacter le disque virtuel).",
            {"octets": round(go * 1e9)}))
    return resultats
