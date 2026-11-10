"""Syncthing par son API REST : état de chaque dossier, dernière connexion de chaque appareil.

Paramètres :
  url          https://adresse-du-nas:8384
  cle_api      nom du secret contenant la clé d'API (défaut SYNCTHING_CLE_API ; Syncthing : Actions →
               Configuration → Général), voir jetons.py
  empreinte    SHA-256 du certificat de l'interface (facultatif, voir reseau.py)
  appareil_j   [orange, rouge] : jours sans connexion d'un appareil (défaut [2, 7])
  appareils_ignores  noms d'appareils à ne pas suivre (ex. un téléphone rarement allumé)
"""
import re
from datetime import datetime

from statusdots.modele import Indisponible, Resultat, depuis, maintenant, selon_seuils
from statusdots.reseau import json_api


def _date(texte):
    """Date de Syncthing (fractions de seconde en nanosecondes, que Python 3.11 refuse)."""
    return datetime.fromisoformat(re.sub(r"(\.\d{6})\d+", r"\1", texte.replace("Z", "+00:00")))


def controler(p, ctx):
    cle_api = ctx.secrets.lire(p.get("cle_api", "SYNCTHING_CLE_API"), p)
    if not cle_api:
        raise Indisponible(f"secret {p.get('cle_api', 'SYNCTHING_CLE_API')} introuvable")
    base = p["url"].rstrip("/")

    def api(chemin):
        return json_api(base + chemin, {"X-API-Key": cle_api}, empreinte=p.get("empreinte"))

    moi = api("/rest/system/status")["myID"]
    config = api("/rest/config")
    stats_dossiers = api("/rest/stats/folder")
    res = []
    for d in config["folders"]:
        nom, ident = d.get("label") or d["id"], d["id"]
        cle = f"syncthing/dossier/{ident}"
        if d.get("paused"):
            res.append(Resultat(cle, f"Dossier {nom}", "attention", "en pause", d.get("path", "")))
            continue
        s = api(f"/rest/db/status?folder={ident}")
        erreurs = s.get("errors", 0) + s.get("pullErrors", 0)
        manque = s.get("needTotalItems", 0)
        etat_st = s.get("state", "?")
        dernier = (stats_dossiers.get(ident) or {}).get("lastScan")
        detail = (f"{d.get('path')} : état « {etat_st} », {s.get('localFiles', 0)} fichiers, "
                  f"{manque} éléments à recevoir, {erreurs} erreurs"
                  + (f" ; dernière analyse {depuis(_date(dernier))}" if dernier else "") + ".")
        if erreurs or etat_st in ("error", "unknown"):
            try:
                liste = api(f"/rest/folder/errors?folder={ident}").get("errors") or []
                detail += "\n" + "\n".join(f"{e['path']} : {e['error']}" for e in liste[:20])
            except Indisponible:
                pass
            res.append(Resultat(cle, f"Dossier {nom}", "critique", f"{erreurs} erreurs ({etat_st})", detail))
        elif manque:
            res.append(Resultat(cle, f"Dossier {nom}", "attention", f"{manque} éléments en attente ({etat_st})", detail))
        else:
            res.append(Resultat(cle, f"Dossier {nom}", "ok", "synchronisé" if etat_st == "idle" else etat_st, detail))

    orange, rouge = p.get("appareil_j", [2, 7])
    ignores = set(p.get("appareils_ignores", []))
    connexions = api("/rest/system/connections").get("connections", {})
    stats_app = api("/rest/stats/device")
    for a in config["devices"]:
        if a["deviceID"] == moi or a.get("name") in ignores:
            continue
        nom, cle = a.get("name") or a["deviceID"][:7], f"syncthing/appareil/{a['deviceID'][:7]}"
        if a.get("paused"):
            res.append(Resultat(cle, f"Appareil {nom}", "attention", "en pause"))
            continue
        if connexions.get(a["deviceID"], {}).get("connected"):
            res.append(Resultat(cle, f"Appareil {nom}", "ok", "connecté"))
            continue
        vu = (stats_app.get(a["deviceID"]) or {}).get("lastSeen")
        date = _date(vu) if vu else None
        if not date or date.year < 2000:  # Syncthing renvoie 1970 pour « jamais »
            res.append(Resultat(cle, f"Appareil {nom}", "critique", "jamais connecté"))
            continue
        age_j = (maintenant() - date).total_seconds() / 86400
        res.append(Resultat(cle, f"Appareil {nom}", selon_seuils(age_j, orange, rouge), f"vu {depuis(date)}",
                            f"Déconnecté. Seuils {orange} / {rouge} jours.", {"age_j": age_j}))
    for r in res:  # affichage : un bloc par sorte, une icône à la place du mot répété
        for prefixe, bloc, icone in (("Dossier ", "Dossiers partagés", "dossier"), ("Appareil ", "Appareils", "appareil")):
            if r.titre.startswith(prefixe):
                r.titre, r.bloc, r.icone = r.titre.removeprefix(prefixe), bloc, icone
    return res
