"""Checks that a local service follows the common contract (docs/local-service.md).

    python -m statusdots.check_service http://127.0.0.1:4420/api/health [--wait 3]

Exit code 0 when everything complies, 1 otherwise. A contract 1 service (French fields, deprecated) is still
checked, with a reminder to move to contract 2.
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request

from . import health_contract
from .health_contract import CONTRACT, STATES


def read(url):
    with urllib.request.urlopen(url, timeout=5) as r:
        if r.status != 200:
            raise ValueError(f"code HTTP {r.status}")
        d = json.loads(r.read(65536))
    if not isinstance(d, dict):
        raise ValueError("objet JSON attendu")
    return d


def is_count(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0


def verify_format(d):
    """List of (compliant, message) for a health response."""
    v1 = health_contract.is_v1(d)
    d = health_contract.normalize(d)
    if v1:
        # TRANSITION(english-v1): remove in wave 3
        r = [(d.get("contract") == 1, "« contrat » vaut 1 (contrat 1, déprécié : passer au contrat 2)")]
    else:
        r = [(d.get("contract") == CONTRACT, f"« contract » vaut {CONTRACT}")]
    r += [(d.get("state") in STATES, f"« state » parmi {', '.join(STATES)}"),
          (isinstance(d.get("service"), str) and bool(d.get("service")), "« service » est un nom"),
          (isinstance(d.get("busy"), bool), "« busy » est un booléen"),
          (isinstance(d.get("activity", ""), str), "« activity » est un texte, s'il est présent"),
          (d.get("remaining_work_s") is None or is_count(d["remaining_work_s"]),
           "« remaining_work_s » est un nombre ou null, s'il est présent")]
    i = d.get("idle")
    r.append((isinstance(i, dict) and is_count(i.get("timeout_s")), "« idle.timeout_s » est un nombre (0 : jamais)"))
    if isinstance(i, dict):
        remaining = i.get("remaining_s")
        r.append((remaining is None or is_count(remaining), "« idle.remaining_s » est un nombre ou null"))
        if d.get("busy") or i.get("timeout_s") == 0:
            r.append((remaining is None, "pas de décompte pendant un travail ni sans arrêt automatique"))
    return r


def verify_countdown(before, after, waiting):
    """The health check must not restart the idle delay: the remaining time went down between two readings."""
    before, after = health_contract.normalize(before), health_contract.normalize(after)
    a, b = before["idle"]["remaining_s"], after["idle"]["remaining_s"]
    return b <= a - waiting / 2, f"le contrôle de santé ne relance pas le délai ({a:.0f} s puis {b:.0f} s)"


def main():
    p = argparse.ArgumentParser(prog="python -m statusdots.check_service")
    p.add_argument("url", help="adresse de santé du service")
    p.add_argument("--wait", dest="waiting", type=float, default=3,
                   help="secondes entre les deux lectures du décompte")
    a = p.parse_args()
    try:
        raw = read(a.url)
    except (OSError, ValueError) as e:
        print(f"NON  la santé ne répond pas en JSON : {e}")
        return 1
    results = verify_format(raw)
    d = health_contract.normalize(raw)
    i = d.get("idle")
    if all(ok for ok, _ in results) and not d["busy"] and is_count(i.get("remaining_s")):
        time.sleep(a.waiting)
        after = health_contract.normalize(read(a.url))
        if not after["busy"] and is_count(after["idle"].get("remaining_s")):
            results.append(verify_countdown(d, after, a.waiting))
    for ok, message in results:
        print(f"{'oui' if ok else 'NON'}  {message}")
    return 0 if all(ok for ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())
