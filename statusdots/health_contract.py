"""Health contract of local services (docs/local-service.md): version 2, with version 1 still read.

Version 2 is the current one (`GET /api/health`, English fields). Version 1 (`GET /api/sante`, French fields) is
deprecated: a version 1 response is translated into version 2 by `normalize`, so that services can move to version 2
one by one.
"""

CONTRACT = 2
STATES = ("ready", "loading")
HEALTH_PATH = "/api/health"

# TRANSITION(english-v1): remove in wave 3 (contract version 1, French fields)
V1_HEALTH_PATH = "/api/sante"
_V1_STATES = {"pret": "ready", "chargement": "loading"}
_V1_FIELDS = {"contrat": "contract", "service": "service", "version": "version", "occupe": "busy",
              "activite": "activity", "reste_travail_s": "remaining_work_s"}


def is_v1(d):
    """True for a version 1 response (French fields)."""
    # TRANSITION(english-v1): remove in wave 3
    return isinstance(d, dict) and "state" not in d and ("etat" in d or "contrat" in d)


def normalize(d):
    """Health response in the version 2 format. A version 1 response is translated (absent fields stay absent);
    anything else is returned unchanged."""
    if not is_v1(d):
        return d
    # TRANSITION(english-v1): remove in wave 3
    out = {}
    if "etat" in d:
        out["state"] = _V1_STATES.get(d["etat"], d["etat"])
    for old, new in _V1_FIELDS.items():
        if old in d:
            out[new] = d[old]
    idle = d.get("inactivite")
    if isinstance(idle, dict):
        out["idle"] = {new: idle[old] for old, new in (("delai_s", "timeout_s"), ("restant_s", "remaining_s"))
                       if old in idle}
    elif "inactivite" in d:
        out["idle"] = idle
    return out
