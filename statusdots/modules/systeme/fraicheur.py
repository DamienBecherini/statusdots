"""Fraîcheur de fichiers : âge du plus récent fichier correspondant à un motif.

Pour les sauvegardes déposées par d'autres outils (copies rapatriées, exports…) :
si le plus récent fichier est trop vieux, la chaîne qui les produit est en panne.

Paramètres : elements = [{nom, dossier, motif (glob, défaut « * »), orange_h, rouge_h, aide}]
`aide` : où regarder en cas de problème (affiché dans le détail).
"""
from datetime import datetime, timezone
from pathlib import Path

from statusdots.modele import Resultat, depuis, heure_locale, maintenant, selon_seuils


def controler(p, ctx):
    resultats = []
    for e in p["elements"]:
        nom, dossier, motif = e["nom"], Path(e["dossier"]), e.get("motif", "*")
        orange, rouge = e.get("orange_h", 26), e.get("rouge_h", 50)
        cle = f"fraicheur/{nom}"
        aide = f"\n{e['aide']}" if e.get("aide") else ""
        try:
            fichiers = [f for f in dossier.glob(motif) if f.is_file()]
        except OSError as err:
            resultats.append(Resultat(cle, nom, "critique", "dossier injoignable", f"{dossier} : {err}{aide}"))
            continue
        if not fichiers:
            resultats.append(Resultat(cle, nom, "critique", "aucun fichier", f"{dossier}\\{motif}{aide}"))
            continue
        dernier = max(fichiers, key=lambda f: f.stat().st_mtime)
        date = datetime.fromtimestamp(dernier.stat().st_mtime, timezone.utc)
        age_h = (maintenant() - date).total_seconds() / 3600
        resultats.append(Resultat(
            cle, nom, selon_seuils(age_h, orange, rouge), f"{depuis(date)} ({heure_locale(date)})",
            f"Plus récent : {dernier.name} ({heure_locale(date)}), {len(fichiers)} fichier(s) dans {dossier}.\n"
            f"Seuils {orange} h / {rouge} h.{aide}",
            {"dernier": dernier.name, "date": date.isoformat()}))
    return resultats
