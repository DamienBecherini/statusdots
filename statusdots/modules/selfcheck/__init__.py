"""Self-check of a remote machine, read over SSH: the machine judges itself and prints a report.

The machine runs its own checks and prints one JSON report; this check only reads it. The key used here should
be limited, on the machine, to that single command (ForceCommand in its SSH configuration): nothing else can then
be run with it, whatever is asked.

Report (format 1):
  {"format": 1, "host": "…", "date": "2026-12-08T00:10:00+01:00", "state": "ok" | "alert",
   "points": [{"check": "10-machine", "name": "disque /", "state": "ok" | "alert", "detail": "…"}]}
A point may also say "warning", "critical" or "unknown", taken as they are; "alert" becomes `alert_state`.

Dots, in one group per machine (`group`, default: its name):
  « Liaison »  the report was read. Otherwise, the time since the last report read: grey at first (a single miss
               must not alert), orange after orange_min, red after red_min (default 20 and 60). Never read: red.
               When none of the `internet` addresses answers either: grey, « non vérifiable : Internet coupé ».
               The cut is here, not on the machine: a single alert, the one of the Internet dot.
  one dot per point of the report. While no report is read, they are not shown: no green dot without a report.
               Block of each dot: its check without the number in front, « 30-certificats » → « Certificats »
               (subtitle in the group; in the « Schéma » view, one mini-block each with `split = true`).

Parameters:
  elements   [{name, host, group?, orange_min?, red_min?, alert_state?, icon?}]
             host: host name or alias of ~/.ssh/config, where the user, the key and the address are set
  command    word sent as the command (default "report"); a machine that forces its own command ignores it
  internet   [url, …]: addresses tested when a machine does not answer
  timeout    seconds allowed for one reading (default 90)
"""
import json
import re
import subprocess
import time
from datetime import datetime, timezone
from types import SimpleNamespace

from statusdots.model import Unavailable, Result, local_time, since
from statusdots.network import fetch

_STATES = ("ok", "unknown", "warning", "critical")


class Memory:
    """Time of the last report read from each machine, kept across restarts of the service."""

    def __init__(self, folder):
        self.file = folder / "selfcheck.json"
        try:
            self.last = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.last = {}

    def read(self, name):
        self.last[name] = time.time()
        try:
            self.file.write_text(json.dumps(self.last), encoding="utf-8")
        except OSError:
            pass  # the times stay in memory: only a restart during an outage would lose them


def _read(host, command, timeout):
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, command],
                           capture_output=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as e:
        raise Unavailable(f"{host} : {e}") from e
    if r.returncode == 255:  # error of SSH itself (host unreachable, key refused)
        raise Unavailable(f"{host} : {r.stderr.decode('utf-8', 'replace').strip()}")
    out = r.stdout.decode("utf-8", "replace")
    try:
        report = json.loads(out)
    except ValueError as e:
        raise ValueError(f"{host} : la réponse n'est pas un état ({(out or r.stderr.decode('utf-8', 'replace')).strip()[:200]})") from e
    if not isinstance(report, dict) or report.get("format") != 1 or not isinstance(report.get("points"), list):
        raise ValueError(f"{host} : format d'état inconnu ({str(report.get('format') if isinstance(report, dict) else report)[:50]})")
    return report


def _internet_cut(p, memo):
    """Does none of the `internet` addresses answer? Tested only once per run."""
    if "cut" not in memo:
        memo["cut"] = True
        for url in p["internet"]:
            try:
                fetch(url, timeout=10)
                memo["cut"] = False
                break
            except Unavailable:
                pass
    return memo["cut"]


def _silent(e, p, key, group, error, memory, memo):
    """Dot « Liaison » when no report could be read."""
    link = dict(key=f"{key}/link", title="Liaison", group=group, icon=e.get("icon", ""))
    unreachable = isinstance(error, Unavailable)
    if unreachable and p.get("internet") and _internet_cut(p, memo):
        return Result(state="unknown", value="non vérifiable : Internet coupé",
                      detail=f"Ni {e['host']} ni {', '.join(p['internet'])} ne répondent : Internet est coupé ici "
                             f"(voir la pastille Internet).\n{error}", **link)
    what = "injoignable" if unreachable else "état illisible"
    last = memory.last.get(e["name"])
    if last is None:
        return Result(state="critical", value=f"{what}, jamais lu", detail=str(error), **link)
    minutes = (time.time() - last) / 60
    orange, red = e.get("orange_min", 20), e.get("red_min", 60)
    state = "critical" if minutes >= red else "warning" if minutes >= orange else "unknown"
    date = datetime.fromtimestamp(last, timezone.utc)
    return Result(state=state, value=f"{what}, dernier état lu {since(date)}",
                  detail=f"Dernier état lu le {local_time(date)}. Gris d'abord, orange après {orange} min, "
                         f"rouge après {red} min.\n{error}", data={"silence_min": round(minutes, 1)}, **link)


def _block(check):
    """Name of the block of a check: « 30-certificats » → « Certificats »; a check without a name → « Autres »."""
    name = re.sub(r"^\d+[-_ .]*", "", check).replace("-", " ").replace("_", " ").strip()
    return name[:1].upper() + name[1:] if name else "Autres"


def _points(e, key, group, report):
    alert_state = e.get("alert_state", "critical")
    seen, res = set(), []
    for point in report["points"]:
        if not isinstance(point, dict):
            continue
        check, name = str(point.get("check", "")), str(point.get("name", "?"))
        k, n = f"{key}/{check}/{name}", 2
        while k in seen:  # two points of the same name in a check: both kept
            k, n = f"{key}/{check}/{name} ({n})", n + 1
        seen.add(k)
        state = point.get("state")
        state = alert_state if state == "alert" else state if state in _STATES else "unknown"
        detail = str(point.get("detail", ""))
        res.append(Result(k, name, state, detail.splitlines()[0][:160] if detail else "",
                          f"{detail}\nContrôle « {check} » de la machine.", {"check": check}, group=group,
                          block=_block(check)))
    return res


def check(p, _ctx, memory):
    res, memo = [], {}
    for e in p["elements"]:
        name, key, group = e["name"], f"selfcheck/{e['name']}", e.get("group", e["name"])
        try:
            report = _read(e["host"], p.get("command", "report"), p.get("timeout", 90))
        except (Unavailable, ValueError) as error:
            res.append(_silent(e, p, key, group, error, memory, memo))
            continue
        memory.read(name)
        points = _points(e, key, group, report)
        alerts = sum(1 for r in points if r.state != "ok")
        res.append(Result(f"{key}/link", "Liaison", "ok", "état lu",
                          f"État de {report.get('host', name)} lu par SSH ({e['host']}), daté du "
                          f"{str(report.get('date', '?'))[:16].replace('T', ' à ')} : {len(points)} points, "
                          f"{alerts} à regarder.", {"points": len(points), "alerts": alerts},
                          group=group, icon=e.get("icon", "")))
        res += points
    return res


def create(ctx):
    memory = Memory(ctx.folder)
    return {"checks": {"selfcheck": SimpleNamespace(check=lambda p, c: check(p, c, memory))}}
