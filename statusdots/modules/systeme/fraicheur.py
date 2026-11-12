"""Fraîcheur de fichiers : âge du plus récent fichier correspondant à un motif.

Pour les sauvegardes déposées par d'autres outils (copies rapatriées, exports…) :
si le plus récent fichier est trop vieux, la chaîne qui les produit est en panne.

Paramètres : elements = [{nom, dossier, motif (glob, défaut « * »), orange_h, rouge_h, aide, tentative}]
`aide` : où regarder en cas de problème (affiché dans le détail).
`tentative` (facultatif) : fichier JSON du même dossier, réécrit par l'outil à chaque exécution, réussie ou non :
    {"date": "2026-11-11T13:00:04+01:00", "statut": "ok" | "echec", "raisons": ["…"], …}
Une tentative en échec plus récente que le dernier succès met la pastille au moins à l'orange, avec sa raison
(« échec le 11/11 13:00 : rotation : dépôt verrouillé ») au lieu du seul âge : on sait aussitôt que la tâche a
tourné et pourquoi elle a échoué. Sans tentative depuis `orange_h` heures, le détail dit que la tâche n'a pas
tourné (PC éteint, tâche désactivée). Ses raisons servent aussi de condition aux boutons (`si` des actions).
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from statusdots.modele import Resultat, depuis, heure_locale, maintenant, pire, selon_seuils


def _tentative(dossier, nom):
    """Contenu du fichier de tentative, avec sa date en datetime ; None s'il manque ou est illisible."""
    try:
        t = json.loads((dossier / nom).read_text(encoding="utf-8"))
        t["date"] = datetime.fromisoformat(t["date"]).astimezone(timezone.utc)
        return t
    except (OSError, ValueError, KeyError, TypeError):
        return None


def controler(p, ctx):
    resultats = []
    for e in p["elements"]:
        nom, dossier, motif = e["nom"], Path(os.path.expanduser(os.path.expandvars(e["dossier"]))), e.get("motif", "*")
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
        etat, valeur = selon_seuils(age_h, orange, rouge), f"{depuis(date)} ({heure_locale(date)})"
        lignes, donnees = "", {"dernier": dernier.name, "date": date.isoformat()}
        t = _tentative(dossier, e["tentative"]) if e.get("tentative") else None
        if t:
            raisons = [str(r) for r in t.get("raisons") or []]
            reussie = t.get("statut") == "ok"
            lignes = (f"\nDernière tentative : {heure_locale(t['date'])} ({depuis(t['date'])}), "
                      f"{'réussie' if reussie else 'échec'}" + "".join(f"\n  - {r}" for r in raisons))
            if not reussie and t["date"] >= date:
                etat = pire([etat, "attention"])
                cause = (raisons[0] if raisons else "voir le journal") + (f" (+{len(raisons) - 1})" if len(raisons) > 1 else "")
                valeur = f"échec le {heure_locale(t['date'])} : {cause} ; dernière réussite {depuis(date)}"
            if (maintenant() - t["date"]).total_seconds() / 3600 >= orange:
                lignes += f"\nAucune tentative depuis {depuis(t['date'])} : la tâche n'a pas tourné (PC éteint ?)."
            donnees["tentative"] = {**t, "date": t["date"].isoformat()}
        resultats.append(Resultat(
            cle, nom, etat, valeur,
            f"Plus récent : {dernier.name} ({heure_locale(date)}), {len(fichiers)} fichier(s) dans {dossier}.\n"
            f"Seuils {orange} h / {rouge} h.{lignes}{aide}",
            donnees))
    return resultats
