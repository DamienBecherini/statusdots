"""Mesures par SSH sur une machine du homelab, en lecture seule (df, du, find).

Paramètres : elements = [{nom, hote, mesure, chemin, …}], où mesure vaut :
  espace    % libre du système de fichiers de `chemin` ; orange_pct, rouge_pct en % libre (défaut 20, 10)
  taille    taille de `chemin` (du) ; orange_go, rouge_go
  conflits  fichiers en conflit de Syncthing (*.sync-conflict-*) sous `chemin` : orange dès un conflit,
            rouge si l'un concerne un fichier dont l'extension est dans `sensibles` (défaut [".kdbx"])
  maj       paquets à mettre à jour (apt list --upgradable, sans `chemin`) : orange dès qu'il y en a,
            rouge à partir de rouge_nb (défaut 100) ; le cache d'apt est rafraîchi par la machine elle-même
  temoin    fichier témoin d'une tâche, une ligne « OK|<epoch>|résumé » ou « ECHEC|<epoch>|détail » :
            rouge si ECHEC ; orange après orange_h heures sans passage (défaut 30), rouge après rouge_h (54)
`hote` : nom d'hôte ou alias de ~/.ssh/config ; la clé de l'utilisateur du service doit y être autorisée.
Chaque élément peut aussi avoir `bloc` et `icone` (affichage).
"""
import shlex
import subprocess
import time

from statusdots.model import Unavailable, Result, gauge, by_thresholds


def _gb(bytes):
    return f"{bytes / 1e9:,.1f} Go".replace(",", " ").replace(".", ",")


def _ssh(host, command, timeout=120):
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, command],
                           capture_output=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as e:
        raise Unavailable(f"{host} : {e}") from e
    if r.returncode == 255:  # erreur de SSH lui-même (hôte injoignable, clé refusée)
        raise Unavailable(f"{host} : {r.stderr.decode('utf-8', 'replace').strip()}")
    return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")


def check(p, ctx):
    res = []
    for e in p["elements"]:
        name, key, path = e["name"], f"ssh/{e['host']}/{e['name']}", shlex.quote(e.get("path", ""))
        try:
            r = _MEASURES[e["measured"]](e, name, key, path)
            r.block, r.icon = e.get("block", r.block), e.get("icon", r.icon)
            res.append(r)
        except Unavailable as x:
            res.append(Result(key, name, "critical", "injoignable", str(x)))
        except (ValueError, IndexError) as x:
            res.append(Result(key, name, "unknown", "réponse illisible", str(x)))
    return res


def _space(e, name, key, path):
    code, out, err = _ssh(e["host"], f"df -B1 --output=size,avail {path} | tail -1")
    total, free = (int(x) for x in out.split())
    pct = 100 * free / total
    orange, red = e.get("orange_pct", 20), e.get("red_pct", 10)
    state = "critical" if pct < red else "warning" if pct < orange else "ok"
    return Result(key, name, state, f"{pct:.0f} % libre ({_gb(free)})",
                    f"{e['host']}:{e['path']} : {_gb(free)} libres sur {_gb(total)} ; "
                    f"seuils {orange} % / {red} % libres.",
                    {"free": free, "total": total, "gauges": [gauge("", 100 - pct, total, [100 - orange, 100 - red])]})


def _size(e, name, key, path):
    code, out, err = _ssh(e["host"], f"du -sb {path}")
    if not out.strip():
        raise ValueError(err.strip() or "du n'a rien renvoyé")
    bytes = int(out.split()[0])
    orange, red = e.get("orange_gb"), e.get("red_gb")
    return Result(key, name, by_thresholds(bytes / 1e9, orange, red), _gb(bytes),
                    f"{e['host']}:{e['path']}" + (f" ; seuils {orange} / {red} Go." if orange else ".")
                    + (f"\n{err.strip()}" if err.strip() else ""), {"bytes": bytes})


def _conflicts(e, name, key, path):
    code, out, err = _ssh(e["host"], f"find {path} -name '*.sync-conflict-*' 2>/dev/null | head -200")
    files = [l for l in out.splitlines() if l.strip()]
    sensitive = tuple(x.lower() for x in e.get("sensitive", [".kdbx"]))
    severe = [f for f in files if f.lower().endswith(sensitive)]
    state = "critical" if severe else "warning" if files else "ok"
    value = "none" if not files else f"{len(files)} fichier{'s' if len(files) > 1 else ''} en conflit"
    return Result(key, name, state, value, "\n".join(severe + [f for f in files if f not in severe]),
                    {"count": len(files), "sensitive": len(severe)}, icon="alert")


def _updated(e, name, key, path):
    code, out, err = _ssh(e["host"], "apt list --upgradable 2>/dev/null")
    packages = [l for l in out.splitlines() if "/" in l and "[" in l]  # « nom/source version arch [upgradable from: …] »
    safety = [l for l in packages if "-security" in l.split()[0]]
    red = e.get("red_num", 100)
    state = "ok" if not packages else "critical" if len(packages) >= red else "warning"
    value = "à jour" if not packages else f"{len(packages)} à installer" + (f", dont {len(safety)} de sécurité" if safety else "")
    names = [l.split("/")[0] for l in safety + [l for l in packages if l not in safety]]
    return Result(key, name, state, value,
                    (", ".join(names[:40]) + ("…" if len(names) > 40 else "") + ". " if names else "")
                    + f"Rouge à partir de {red} paquets.", {"count": len(packages), "safety": len(safety)})


def _sentinel(e, name, key, path):
    code, out, err = _ssh(e["host"], f"cat {path}")
    if code != 0 or not out.strip():
        return Result(key, name, "critical", "aucun passage", f"{e['host']}:{e['path']} absent ou vide. {err.strip()}")
    state_task, epoch, detail = out.strip().splitlines()[-1].split("|", 2)
    hours = (time.time() - int(epoch)) / 3600
    orange, red = e.get("orange_h", 30), e.get("red_h", 54)
    when = time.strftime("%d/%m %H:%M", time.localtime(int(epoch)))
    if state_task != "OK":
        return Result(key, name, "critical", f"échec le {when}", detail, {"hours": hours})
    state = "critical" if hours > red else "warning" if hours > orange else "ok"
    return Result(key, name, state, f"le {when}", f"{detail}\nSeuils {orange} h / {red} h.", {"hours": hours})


_MEASURES = {"space": _space, "size": _size, "conflicts": _conflicts, "updated": _updated, "sentinel": _sentinel}
