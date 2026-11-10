"""Veeam Agent for Windows : âge de la dernière sauvegarde réussie, résultat de la dernière.

Source : journal d'événements « Veeam Agent » (190 = fin de tâche, avec
« finished with Success / Warning / Failed »). Lisible sans droits administrateur.

Paramètres : orange_j (8), rouge_j (15) — la tâche est hebdomadaire.
"""
from datetime import datetime

from statusdots.modele import Resultat, depuis, heure_locale, maintenant, selon_seuils
from statusdots.systeme import powershell_json

SCRIPT = r"""
$ev = Get-WinEvent -FilterHashtable @{LogName = 'Veeam Agent'; Id = 190} -MaxEvents 60 -ErrorAction SilentlyContinue
@($ev | ForEach-Object { @{ t = $_.TimeCreated.ToUniversalTime().ToString('o'); m = ($_.Message -split "`n")[0].Trim() } }) | ConvertTo-Json -Compress
"""


def _issue(message):
    for mot in ("Success", "Warning", "Failed"):
        if f"finished with {mot}" in message:
            return mot
    return "?"


def controler(p, ctx):
    orange_j, rouge_j = p.get("orange_j", 8), p.get("rouge_j", 15)
    evts = powershell_json(SCRIPT) or []
    if isinstance(evts, dict):
        evts = [evts]
    evts = [(datetime.fromisoformat(e["t"]), e["m"]) for e in evts]  # du plus récent au plus ancien
    if not evts:
        return [Resultat("veeam/image", "Image système (Veeam)", "critique",
                         "aucune sauvegarde dans le journal")]

    dernier_t, dernier_m = evts[0]
    issue = _issue(dernier_m)
    reussie = next((t for t, m in evts if _issue(m) in ("Success", "Warning")), None)
    detail = [f"Dernière tâche : {heure_locale(dernier_t)} — {dernier_m}"]

    if reussie is None:
        etat, valeur = "critique", "aucune sauvegarde réussie récente"
    else:
        age_j = (maintenant() - reussie).total_seconds() / 86400
        etat = selon_seuils(age_j, orange_j, rouge_j)
        valeur = f"réussie {depuis(reussie)} ({heure_locale(reussie)})"
        detail.append(f"Dernière réussite : {heure_locale(reussie)} ; seuils {orange_j} j / {rouge_j} j.")
    if issue == "Failed":
        etat, valeur = "critique", f"échec {depuis(dernier_t)}"
    elif issue == "Warning" and etat == "ok":
        etat = "attention"
        valeur += ", avec avertissement"
    detail.append("Journal complet : C:\\ProgramData\\Veeam\\Endpoint\\")

    return [Resultat("veeam/image", "Image système (Veeam)", etat, valeur, "\n".join(detail),
                     {"derniere_reussite": reussie.isoformat() if reussie else None, "issue": issue})]
