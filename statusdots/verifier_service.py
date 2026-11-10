"""Vérifie qu'un service local suit le contrat commun (docs/service-local.md).

    python -m statusdots.verifier_service http://127.0.0.1:4420/api/sante [--attente 3]

Code de sortie 0 si tout est conforme, 1 sinon.
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request

ETATS = ("pret", "chargement")


def lire(url):
    with urllib.request.urlopen(url, timeout=5) as r:
        if r.status != 200:
            raise ValueError(f"code HTTP {r.status}")
        d = json.loads(r.read(65536))
    if not isinstance(d, dict):
        raise ValueError("objet JSON attendu")
    return d


def est_nombre(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0


def verifier_forme(d):
    """Liste de (conforme, message) pour une réponse de santé."""
    r = [(d.get("contrat") == 1, "« contrat » vaut 1"),
         (d.get("etat") in ETATS, f"« etat » parmi {', '.join(ETATS)}"),
         (isinstance(d.get("service"), str) and bool(d.get("service")), "« service » est un nom"),
         (isinstance(d.get("occupe"), bool), "« occupe » est un booléen"),
         (isinstance(d.get("activite", ""), str), "« activite » est un texte, s'il est présent"),
         (d.get("reste_travail_s") is None or est_nombre(d["reste_travail_s"]), "« reste_travail_s » est un nombre ou null, s'il est présent")]
    i = d.get("inactivite")
    r.append((isinstance(i, dict) and est_nombre(i.get("delai_s")), "« inactivite.delai_s » est un nombre (0 : jamais)"))
    if isinstance(i, dict):
        restant = i.get("restant_s")
        r.append((restant is None or est_nombre(restant), "« inactivite.restant_s » est un nombre ou null"))
        if d.get("occupe") or i.get("delai_s") == 0:
            r.append((restant is None, "pas de décompte pendant un travail ni sans arrêt automatique"))
    return r


def verifier_decompte(avant, apres, attente):
    """Le contrôle de santé ne doit pas relancer le délai : le temps restant a diminué entre deux lectures."""
    a, b = avant["inactivite"]["restant_s"], apres["inactivite"]["restant_s"]
    return b <= a - attente / 2, f"le contrôle de santé ne relance pas le délai ({a:.0f} s puis {b:.0f} s)"


def main():
    p = argparse.ArgumentParser(prog="python -m statusdots.verifier_service")
    p.add_argument("url", help="adresse de santé du service")
    p.add_argument("--attente", type=float, default=3, help="secondes entre les deux lectures du décompte")
    a = p.parse_args()
    try:
        d = lire(a.url)
    except (OSError, ValueError) as e:
        print(f"NON  la santé ne répond pas en JSON : {e}")
        return 1
    resultats = verifier_forme(d)
    i = d.get("inactivite")
    if all(ok for ok, _ in resultats) and not d["occupe"] and est_nombre(i.get("restant_s")):
        time.sleep(a.attente)
        apres = lire(a.url)
        if not apres["occupe"] and est_nombre(apres["inactivite"].get("restant_s")):
            resultats.append(verifier_decompte(d, apres, a.attente))
    for ok, message in resultats:
        print(f"{'oui' if ok else 'NON'}  {message}")
    return 0 if all(ok for ok, _ in resultats) else 1


if __name__ == "__main__":
    sys.exit(main())
