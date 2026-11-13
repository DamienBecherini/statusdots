"""Poste Windows : santé des disques physiques, Defender, redémarrage en attente.

Tout est lisible sans droits administrateur. La température et l'usure du SSD
(Get-StorageReliabilityCounter) et l'état BitLocker en demandent : à ajouter
via une tâche planifiée qui dépose un JSON.

Paramètres : signatures_orange_j (3), redemarrage_orange_j (3), sante_disques (true).
"""
from statusdots.model import Result
from statusdots.system import powershell_json

SCRIPT = r"""
$r = [ordered]@{}
$r.disques = @(Get-PhysicalDisk | ForEach-Object { @{ nom = $_.FriendlyName; sante = "$($_.HealthStatus)"; op = "$($_.OperationalStatus)" } })
try { $m = Get-MpComputerStatus -ErrorAction Stop; $r.defender = @{ actif = $m.AntivirusEnabled; temps_reel = $m.RealTimeProtectionEnabled; age = $m.AntivirusSignatureAge } } catch { $r.defender = $null }
$cles = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired',
        'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending'
$r.redemarrage = [bool](@($cles | Where-Object { Test-Path $_ }).Count)
$r.uptime_j = [math]::Round(((Get-Date) - (Get-CimInstance Win32_OperatingSystem).LastBootUpTime).TotalDays, 1)
$r | ConvertTo-Json -Depth 4 -Compress
"""


def check(p, ctx):
    d = powershell_json(SCRIPT, timeout=120)  # Get-MpComputerStatus peut être lent (60 s dépassées le 27/10)
    results = []

    # sante_disques = false quand le contrôle « smart » donne déjà le détail (sinon doublon).
    for drive in d["drives"] if p.get("disks_health", True) else []:
        healthy = drive["health"] == "Healthy" and drive["op"] == "OK"
        state = "ok" if healthy else "warning" if drive["health"] == "Warning" else "critical"
        results.append(Result(f"windows/drive/{drive['name']}", f"Santé {drive['name']}", state,
                                  f"{drive['health']} / {drive['op']}",
                                  "État rapporté par Windows (Get-PhysicalDisk)."))

    df = d.get("defender")
    if df is None:
        results.append(Result("windows/defender", "Microsoft Defender", "unknown", "état illisible"))
    else:
        if not (df["active"] and df["time_real"]):
            state, value = "critical", "protection désactivée"
        else:
            state = "warning" if df["age"] >= p.get("signatures_orange_d", 3) else "ok"
            value = f"actif, signatures de {df['age']} j"
        results.append(Result("windows/defender", "Microsoft Defender", state, value))

    if d["restarting"]:
        state = "warning" if d["uptime_d"] >= p.get("restarting_orange_d", 3) else "ok"
        value = f"redémarrage demandé (allumé depuis {d['uptime_d']} j)"
    else:
        state, value = "ok", f"aucun redémarrage en attente (allumé depuis {d['uptime_d']} j)"
    results.append(Result("windows/restart", "Mises à jour Windows", state, value))
    return results
