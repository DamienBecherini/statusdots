"""Veeam Agent for Windows: age of the last successful backup, result of the last one.

Source: « Veeam Agent » event log (190 = end of job, with "finished with Success / Warning / Failed"). Readable
without administrator rights.

Parameters: orange_d (8), red_d (15) — the job is weekly.
"""
from datetime import datetime

from statusdots.model import Result, since, local_time, now, by_thresholds
from statusdots.system import powershell_json

SCRIPT = r"""
$ev = Get-WinEvent -FilterHashtable @{LogName = 'Veeam Agent'; Id = 190} -MaxEvents 60 -ErrorAction SilentlyContinue
@($ev | ForEach-Object { @{ t = $_.TimeCreated.ToUniversalTime().ToString('o'); m = ($_.Message -split "`n")[0].Trim() } }) | ConvertTo-Json -Compress
"""


def _issue(message):
    for word in ("Success", "Warning", "Failed"):
        if f"finished with {word}" in message:
            return word
    return "?"


def check(p, ctx):
    orange_d, red_d = p.get("orange_d", 8), p.get("red_d", 15)
    events = powershell_json(SCRIPT) or []
    if isinstance(events, dict):
        events = [events]
    events = [(datetime.fromisoformat(e["t"]), e["m"]) for e in events]  # from the most recent to the oldest
    if not events:
        return [Result("veeam/image", "Image système (Veeam)", "critical",
                         "aucune sauvegarde dans le journal")]

    last_t, last_m = events[0]
    issue = _issue(last_m)
    succeeded = next((t for t, m in events if _issue(m) in ("Success", "Warning")), None)
    detail = [f"Dernière tâche : {local_time(last_t)} — {last_m}"]

    if succeeded is None:
        state, value = "critical", "aucune sauvegarde réussie récente"
    else:
        age_d = (now() - succeeded).total_seconds() / 86400
        state = by_thresholds(age_d, orange_d, red_d)
        value = f"réussie {since(succeeded)} ({local_time(succeeded)})"
        detail.append(f"Dernière réussite : {local_time(succeeded)} ; seuils {orange_d} j / {red_d} j.")
    if issue == "Failed":
        state, value = "critical", f"échec {since(last_t)}"
    elif issue == "Warning" and state == "ok":
        state = "warning"
        value += ", avec avertissement"
    detail.append("Journal complet : C:\\ProgramData\\Veeam\\Endpoint\\")

    return [Result("veeam/image", "Image système (Veeam)", state, value, "\n".join(detail),
                     {"last_success": succeeded.isoformat() if succeeded else None, "issue": issue})]
