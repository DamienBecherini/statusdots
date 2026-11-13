"""Types partagés : états, résultat d'un contrôle, exceptions."""
from dataclasses import dataclass, field
from datetime import datetime, timezone

# Du meilleur au pire. « inconnu » est pire que « ok » : silence ≠ succès.
STATES = ("ok", "unknown", "warning", "critical")


def worst(states):
    states = list(states)
    if not states:
        return "unknown"
    return max(states, key=STATES.index)


@dataclass
class Result:
    key: str            # identifiant stable, ex. "duplicati/Keepass_2fast"
    title: str          # libellé court affiché sur la pastille
    state: str           # une valeur de ETATS
    value: str         # résumé d'une ligne, ex. « réussie il y a 6 h »
    detail: str = ""    # texte long (message d'erreur, liste…)
    data: dict = field(default_factory=dict)  # valeurs brutes, pour l'API
    group: str = ""    # groupe d'affichage, s'il diffère de celui du contrôle (résultats relayés d'un autre service)
    runbook: str = ""     # lien vers la fiche de procédure, s'il diffère de celui du contrôle
    row: str = ""     # tableau : résultats de même « ligne » d'un groupe affichés sur une seule rangée,
    column: str = ""   # chacun dans sa colonne (ex. invité « 100 fichiers » : « État », « Sauvegarde »)
    block: str = ""      # sous-titre dans le groupe (ex. « Dossiers partagés »)
    icon: str = ""     # icône devant le nom (dossier, appareil, corbeille, disque, stockage, ct, vm…)
    link: str = ""      # adresse ouverte dans un nouvel onglet par l'icône « lien externe » (ex. le site testé)


def max_age(check):
    """Âge en secondes au-delà duquel le résultat d'un contrôle est périmé : `age_max`, sinon trois intervalles et 2 min."""
    return check.get("max_age", 3 * check.get("interval", 600) + 120)


def effective(result, age_limit, instant):
    """Résultat tel qu'affiché : une donnée trop vieille passe en « inconnu »."""
    e = dict(result)
    e["stale"] = instant - result["measured"] > age_limit
    if e["stale"]:
        e["state"] = "unknown"
        e["value"] = f"{result['value']} — donnée périmée"
    return e


def transitions(effectives, last_states):
    """[(cle, ancien état, résultat effectif)] pour les résultats dont l'état diffère du dernier connu."""
    return [(key, last_states.get(key), e) for key, e in effectives.items() if last_states.get(key) != e["state"]]


def gauge(name, pct, total=None, thresholds=None, text=None, neutral=False):
    """Barre de remplissage affichée par le tableau de bord, à mettre dans donnees["jauges"] (liste).
    pct : 0-100 ; total : octets (affiché « 18 % de 2 Go ») ; seuils [orange, rouge] en % pour la
    couleur ; texte : remplace le libellé ; neutre : barre grise (ex. place attribuée, sans alerte)."""
    return {"name": name, "pct": round(pct, 1), "total": total, "thresholds": thresholds, "text": text, "neutral": neutral}


class Unavailable(Exception):
    """La source n'est pas consultable maintenant (ex. WSL arrêté).

    Le moteur garde alors les résultats précédents, qui deviendront gris
    s'ils dépassent leur âge maximal.
    """


def now():
    return datetime.now(timezone.utc)


def since(dt, ref=None):
    """« il y a 3 h », « il y a 2 j » : âge lisible d'une date UTC."""
    s = ((ref or now()) - dt).total_seconds()
    if s < 90:
        return "à l'instant"
    if s < 5400:
        return f"il y a {round(s / 60)} min"
    if s < 172800:
        return f"il y a {round(s / 3600)} h"
    return f"il y a {round(s / 86400)} j"


def local_time(dt):
    return dt.astimezone().strftime("%d/%m %H:%M")


def by_thresholds(value, orange, red):
    """État d'une valeur croissante (âge, taux de remplissage…)."""
    if red is not None and value >= red:
        return "critical"
    if orange is not None and value >= orange:
        return "warning"
    return "ok"
