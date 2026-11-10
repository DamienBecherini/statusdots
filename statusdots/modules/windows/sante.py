"""Poste Windows : santé des disques physiques, Defender, redémarrage en attente.

Tout est lisible sans droits administrateur. La température et l'usure du SSD
(Get-StorageReliabilityCounter) et l'état BitLocker en demandent : à ajouter
via une tâche planifiée qui dépose un JSON.

Paramètres : signatures_orange_j (3), redemarrage_orange_j (3), sante_disques (true).
"""
from statusdots.modele import Resultat
from statusdots.systeme import powershell_json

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


def controler(p, ctx):
    d = powershell_json(SCRIPT, timeout=120)  # Get-MpComputerStatus peut être lent (60 s dépassées le 27/10)
    resultats = []

    # sante_disques = false quand le contrôle « smart » donne déjà le détail (sinon doublon).
    for disque in d["disques"] if p.get("sante_disques", True) else []:
        sain = disque["sante"] == "Healthy" and disque["op"] == "OK"
        etat = "ok" if sain else "attention" if disque["sante"] == "Warning" else "critique"
        resultats.append(Resultat(f"windows/disque/{disque['nom']}", f"Santé {disque['nom']}", etat,
                                  f"{disque['sante']} / {disque['op']}",
                                  "État rapporté par Windows (Get-PhysicalDisk)."))

    df = d.get("defender")
    if df is None:
        resultats.append(Resultat("windows/defender", "Microsoft Defender", "inconnu", "état illisible"))
    else:
        if not (df["actif"] and df["temps_reel"]):
            etat, valeur = "critique", "protection désactivée"
        else:
            etat = "attention" if df["age"] >= p.get("signatures_orange_j", 3) else "ok"
            valeur = f"actif, signatures de {df['age']} j"
        resultats.append(Resultat("windows/defender", "Microsoft Defender", etat, valeur))

    if d["redemarrage"]:
        etat = "attention" if d["uptime_j"] >= p.get("redemarrage_orange_j", 3) else "ok"
        valeur = f"redémarrage demandé (allumé depuis {d['uptime_j']} j)"
    else:
        etat, valeur = "ok", f"aucun redémarrage en attente (allumé depuis {d['uptime_j']} j)"
    resultats.append(Resultat("windows/redemarrage", "Mises à jour Windows", etat, valeur))
    return resultats
