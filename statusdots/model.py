"""Shared types: states, result of a check, exceptions."""
from dataclasses import dataclass, field
from datetime import datetime, timezone

# From best to worst. "unknown" is worse than "ok": silence ≠ success.
STATES = ("ok", "unknown", "warning", "critical")


def worst(states):
    states = list(states)
    if not states:
        return "unknown"
    return max(states, key=STATES.index)


@dataclass
class Result:
    key: str            # identifiant stable, ex. "duplicati/Keepass_2fast"
    title: str          # short label shown on the dot
    state: str           # a value of STATES
    value: str         # one-line summary, for example « réussie il y a 6 h »
    detail: str = ""    # texte long (message d'erreur, liste…)
    data: dict = field(default_factory=dict)  # raw values, for the API
    group: str = ""    # display group, when it differs from the one of the check (results relayed from another service)
    runbook: str = ""     # link to the procedure note (runbook), when it differs from the one of the check
    row: str = ""     # table: results of the same "row" of a group shown on a single line,
    column: str = ""   # each one in its column (for example guest « 100 fichiers »: « État », « Sauvegarde »)
    block: str = ""      # subtitle in the group (for example « Dossiers partagés »)
    icon: str = ""     # icon before the name (folder, device, trash, drive, storage, ct, vm…)
    link: str = ""      # address opened in a new tab by the "external link" icon (for example the tested site)


def max_age(check):
    """Age in seconds beyond which the result of a check is stale: `max_age`, otherwise three intervals and 2 min."""
    return check.get("max_age", 3 * check.get("interval", 600) + 120)


def effective(result, age_limit, instant):
    """Result as shown: data that is too old turns "unknown"."""
    e = dict(result)
    e["stale"] = instant - result["measured"] > age_limit
    if e["stale"]:
        e["state"] = "unknown"
        e["value"] = f"{result['value']} — donnée périmée"
    return e


def transitions(effectives, last_states):
    """[(key, old state, effective result)] for the results whose state differs from the last known one."""
    return [(key, last_states.get(key), e) for key, e in effectives.items() if last_states.get(key) != e["state"]]


def gauge(name, pct, total=None, thresholds=None, text=None, neutral=False):
    """Fill bar shown by the dashboard, to put in data["gauges"] (list).
    pct: 0-100; total: bytes (shown « 18 % de 2 Go »); thresholds [orange, red] in % for the color;
    text: replaces the label; neutral: grey bar (for example space allocated, no alert)."""
    return {"name": name, "pct": round(pct, 1), "total": total, "thresholds": thresholds, "text": text, "neutral": neutral}


class Unavailable(Exception):
    """The source cannot be read now (for example WSL stopped).

    The engine then keeps the previous results, which will turn grey
    when they exceed their maximum age.
    """


def now():
    return datetime.now(timezone.utc)


def since(dt, ref=None):
    """« il y a 3 h », « il y a 2 j »: readable age of a UTC date."""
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
    """State of an increasing value (age, fill rate…)."""
    if red is not None and value >= red:
        return "critical"
    if orange is not None and value >= orange:
        return "warning"
    return "ok"
