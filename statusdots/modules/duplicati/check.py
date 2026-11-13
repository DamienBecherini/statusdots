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

from statusdots.model import Result, since, local_time, now, by_thresholds
from statusdots.system import active_process


def _open(path):
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)


def _date(text):
    # Format des métadonnées Duplicati : 20261026T110539Z
    return datetime.strptime(text, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc) if text else None


def _last_result(db_local):
    """Résultat JSON de la dernière opération Backup de la base locale, ou None."""
    try:
        with _open(db_local) as c:
            r = c.execute("select l.Message from LogData l join Operation o on o.ID = l.OperationID "
                          "where l.Type = 'Result' and o.Description = 'Backup' "
                          "order by l.ID desc limit 1").fetchone()
        return json.loads(r[0]) if r else None
    except (sqlite3.Error, ValueError):
        return None


CANDIDATES = ("~/.config/Duplicati", "~/Library/Application Support/Duplicati", "/root/.config/Duplicati",
             "/var/lib/duplicati")


def default_folder():
    if os.name == "nt":
        return Path(os.path.expandvars(r"%LOCALAPPDATA%\Duplicati"))
    paths = [Path(c).expanduser() for c in CANDIDATES]
    for c in paths:
        try:
            if (c / "Duplicati-server.sqlite").exists():
                return c
        except OSError:                 # dossier d'un autre utilisateur (root) : illisible
            continue
    return paths[0]


def check(p, ctx):
    folder = (Path(os.path.expanduser(os.path.expandvars(p["folder"]))) if p.get("folder")
               else default_folder())
    orange_h, red_h = p.get("orange_h", 26), p.get("red_h", 50)
    wanted = set(p.get("tasks", []))
    results = []

    active = active_process("Duplicati")
    results.append(Result("duplicati/service", "Duplicati en marche",
                              "ok" if active else "critical",
                              "en marche" if active else "arrêté : aucune sauvegarde ne partira"))

    with _open(folder / "Duplicati-server.sqlite") as c:
        tasks = c.execute("select ID, Name, DBPath from Backup order by ID").fetchall()
        meta = {}
        for bid, name, val in c.execute("select BackupID, Name, Value from Metadata"):
            meta.setdefault(bid, {})[name] = val

    for bid, name, db_local in tasks:
        if wanted and name not in wanted:
            continue
        m = meta.get(bid, {})
        end = _date(m.get("LastBackupFinished"))
        err = _date(m.get("LastErrorDate"))
        res = _last_result(db_local) or {}
        status = res.get("ParsedResult")
        num_warn = res.get("WarningsActualLength", 0)
        detail = [f"Tâche n° {bid}"]

        if end is None:
            state, value = "critical", "aucune sauvegarde terminée"
        else:
            age_h = (now() - end).total_seconds() / 3600
            state = by_thresholds(age_h, orange_h, red_h)
            value = f"{since(end)} ({local_time(end)})"
            detail.append(f"Dernière sauvegarde terminée : {local_time(end)} ; seuils {orange_h} h / {red_h} h.")
            if status in ("Error", "Fatal"):
                state, value = "critical", f"échec {since(end)}"
            elif status == "Warning" and state == "ok":
                state, value = "warning", f"{num_warn} avertissement(s), {since(end)}"
        if err and (end is None or err > end):
            state, value = "critical", f"erreur {since(err)}"
            detail.append(f"Dernière erreur ({local_time(err)}) : {m.get('LastErrorMessage', '?')}")
        if status:
            detail.append(f"Résultat de la dernière sauvegarde : {status}, "
                          f"{num_warn} avertissement(s), {res.get('ErrorsActualLength', 0)} erreur(s).")

        results.append(Result(f"duplicati/{name}", name, state, value, "\n".join(detail),
                                  {"end": end.isoformat() if end else None, "status": status}))
    return results
