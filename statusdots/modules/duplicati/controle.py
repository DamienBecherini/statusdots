"""Duplicati : dernière sauvegarde de chaque tâche, et service en marche.

Lecture seule de la base du serveur (`Duplicati-server.sqlite`) pour les dates
et erreurs, et de la base locale de chaque tâche pour le résultat détaillé
(Success / Warning / Error) de la dernière sauvegarde.

Paramètres : dossier (défaut : le premier qui contient Duplicati-server.sqlite parmi %LOCALAPPDATA%\\Duplicati
sous Windows ; ~/.config/Duplicati, ~/Library/Application Support/Duplicati, /root/.config/Duplicati,
/var/lib/duplicati ailleurs ; le service Linux tourne souvent en root : sa base n'est alors lisible qu'en root),
orange_h (26), rouge_h (50), taches (liste de noms ; défaut toutes).
"""
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from statusdots.modele import Resultat, depuis, heure_locale, maintenant, selon_seuils
from statusdots.systeme import processus_actif


def _ouvrir(chemin):
    return sqlite3.connect(f"file:{chemin}?mode=ro", uri=True, timeout=10)


def _date(texte):
    # Format des métadonnées Duplicati : 20261026T110539Z
    return datetime.strptime(texte, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc) if texte else None


def _dernier_resultat(db_locale):
    """Résultat JSON de la dernière opération Backup de la base locale, ou None."""
    try:
        with _ouvrir(db_locale) as c:
            r = c.execute("select l.Message from LogData l join Operation o on o.ID = l.OperationID "
                          "where l.Type = 'Result' and o.Description = 'Backup' "
                          "order by l.ID desc limit 1").fetchone()
        return json.loads(r[0]) if r else None
    except (sqlite3.Error, ValueError):
        return None


CANDIDATS = ("~/.config/Duplicati", "~/Library/Application Support/Duplicati", "/root/.config/Duplicati",
             "/var/lib/duplicati")


def dossier_par_defaut():
    if os.name == "nt":
        return Path(os.path.expandvars(r"%LOCALAPPDATA%\Duplicati"))
    chemins = [Path(c).expanduser() for c in CANDIDATS]
    for c in chemins:
        try:
            if (c / "Duplicati-server.sqlite").exists():
                return c
        except OSError:                 # dossier d'un autre utilisateur (root) : illisible
            continue
    return chemins[0]


def controler(p, ctx):
    dossier = (Path(os.path.expanduser(os.path.expandvars(p["dossier"]))) if p.get("dossier")
               else dossier_par_defaut())
    orange_h, rouge_h = p.get("orange_h", 26), p.get("rouge_h", 50)
    voulues = set(p.get("taches", []))
    resultats = []

    actif = processus_actif("Duplicati")
    resultats.append(Resultat("duplicati/service", "Duplicati en marche",
                              "ok" if actif else "critique",
                              "en marche" if actif else "arrêté : aucune sauvegarde ne partira"))

    with _ouvrir(dossier / "Duplicati-server.sqlite") as c:
        taches = c.execute("select ID, Name, DBPath from Backup order by ID").fetchall()
        meta = {}
        for bid, nom, val in c.execute("select BackupID, Name, Value from Metadata"):
            meta.setdefault(bid, {})[nom] = val

    for bid, nom, db_locale in taches:
        if voulues and nom not in voulues:
            continue
        m = meta.get(bid, {})
        fin = _date(m.get("LastBackupFinished"))
        err = _date(m.get("LastErrorDate"))
        res = _dernier_resultat(db_locale) or {}
        statut = res.get("ParsedResult")
        nb_avert = res.get("WarningsActualLength", 0)
        detail = [f"Tâche n° {bid}"]

        if fin is None:
            etat, valeur = "critique", "aucune sauvegarde terminée"
        else:
            age_h = (maintenant() - fin).total_seconds() / 3600
            etat = selon_seuils(age_h, orange_h, rouge_h)
            valeur = f"{depuis(fin)} ({heure_locale(fin)})"
            detail.append(f"Dernière sauvegarde terminée : {heure_locale(fin)} ; seuils {orange_h} h / {rouge_h} h.")
            if statut in ("Error", "Fatal"):
                etat, valeur = "critique", f"échec {depuis(fin)}"
            elif statut == "Warning" and etat == "ok":
                etat, valeur = "attention", f"{nb_avert} avertissement(s), {depuis(fin)}"
        if err and (fin is None or err > fin):
            etat, valeur = "critique", f"erreur {depuis(err)}"
            detail.append(f"Dernière erreur ({heure_locale(err)}) : {m.get('LastErrorMessage', '?')}")
        if statut:
            detail.append(f"Résultat de la dernière sauvegarde : {statut}, "
                          f"{nb_avert} avertissement(s), {res.get('ErrorsActualLength', 0)} erreur(s).")

        resultats.append(Resultat(f"duplicati/{nom}", nom, etat, valeur, "\n".join(detail),
                                  {"fin": fin.isoformat() if fin else None, "statut": statut}))
    return resultats
