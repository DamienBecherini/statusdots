"""Freshness of files: age of the newest file matching a pattern.

For backups dropped by other tools (copies brought back, exports…): when the newest file is too old, the chain that
produces them is broken.

Parameters: elements = [{name, folder, pattern (glob, default "*"), orange_h, red_h, hint, attempt}]
`hint`: where to look when there is a problem (shown in the detail).
`attempt` (optional): JSON file of the same folder, rewritten by the tool on every run, successful or not:
    {"date": "2026-11-11T13:00:04+01:00", "status": "ok" | "failure", "reasons": ["…"], "lock": false, …}
    (the French form {"statut": "ok" | "echec", "raisons": […], "verrou": …} is still read during the transition).
A failed attempt more recent than the last success turns the dot orange at least, with its reason
(« échec le 11/11 13:00 : rotation : dépôt verrouillé ») instead of the age alone: one knows right away that the task
ran and why it failed. Without any attempt for `orange_h` hours, the detail says that the task did not run (PC off,
task disabled). Its reasons are also used as conditions of the buttons (`when` of the actions).
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from statusdots.model import Result, since, local_time, now, worst, by_thresholds

# TRANSITION(english-v1): remove in wave 3 (attempt files written in French by the backup scripts of _outils:
# windows/sauvegarde-kopia.ps1, wsl/sauvegarde-restic.sh)
_V1_KEYS = {"statut": "status", "raisons": "reasons", "verrou": "lock"}
_V1_STATUS = {"echec": "failure"}


def _attempt(folder, name):
    """Content of the attempt file, with its date as a datetime; None when missing or unreadable."""
    try:
        t = json.loads((folder / name).read_text(encoding="utf-8"))
        for old, new in _V1_KEYS.items():   # TRANSITION(english-v1): remove in wave 3
            if old in t and new not in t:
                t[new] = t.pop(old)
        t["status"] = _V1_STATUS.get(t.get("status"), t.get("status"))
        t["date"] = datetime.fromisoformat(t["date"]).astimezone(timezone.utc)
        return t
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def check(p, ctx):
    results = []
    for e in p["elements"]:
        name, folder, pattern = e["name"], Path(os.path.expanduser(os.path.expandvars(e["folder"]))), e.get("pattern", "*")
        orange, red = e.get("orange_h", 26), e.get("red_h", 50)
        key = f"freshness/{name}"
        hint = f"\n{e['hint']}" if e.get("hint") else ""
        try:
            files = [f for f in folder.glob(pattern) if f.is_file()]
        except OSError as err:
            results.append(Result(key, name, "critical", "dossier injoignable", f"{folder} : {err}{hint}"))
            continue
        if not files:
            results.append(Result(key, name, "critical", "aucun fichier", f"{folder / pattern}{hint}"))
            continue
        last = max(files, key=lambda f: f.stat().st_mtime)
        date = datetime.fromtimestamp(last.stat().st_mtime, timezone.utc)
        age_h = (now() - date).total_seconds() / 3600
        state, value = by_thresholds(age_h, orange, red), f"{since(date)} ({local_time(date)})"
        lines, data = "", {"last": last.name, "date": date.isoformat()}
        t = _attempt(folder, e["attempt"]) if e.get("attempt") else None
        if t:
            reasons = [str(r) for r in t.get("reasons") or []]
            succeeded = t.get("status") == "ok"
            lines = (f"\nDernière tentative : {local_time(t['date'])} ({since(t['date'])}), "
                     f"{'réussie' if succeeded else 'échec'}" + "".join(f"\n  - {r}" for r in reasons))
            if not succeeded and t["date"] >= date:
                state = worst([state, "warning"])
                cause = (reasons[0] if reasons else "voir le journal") + (f" (+{len(reasons) - 1})" if len(reasons) > 1 else "")
                value = f"échec le {local_time(t['date'])} : {cause} ; dernière réussite {since(date)}"
            if (now() - t["date"]).total_seconds() / 3600 >= orange:
                lines += f"\nAucune tentative depuis {since(t['date'])} : la tâche n'a pas tourné (PC éteint ?)."
            data["attempt"] = {**t, "date": t["date"].isoformat()}
        results.append(Result(
            key, name, state, value,
            f"Plus récent : {last.name} ({local_time(date)}), {len(files)} fichier(s) dans {folder}.\n"
            f"Seuils {orange} h / {red} h.{lines}{hint}",
            data))
    return results
