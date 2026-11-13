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

from statusdots.model import Unavailable, Result, since, now, by_thresholds
from statusdots.network import json_api


def _date(text):
    """Date de Syncthing (fractions de seconde en nanosecondes, que Python 3.11 refuse)."""
    return datetime.fromisoformat(re.sub(r"(\.\d{6})\d+", r"\1", text.replace("Z", "+00:00")))


def check(p, ctx):
    api_key = ctx.secrets.read(p.get("api_key", "SYNCTHING_CLE_API"), p)
    if not api_key:
        raise Unavailable(f"secret {p.get('api_key', 'SYNCTHING_CLE_API')} introuvable")
    base = p["url"].rstrip("/")

    def api(path):
        return json_api(base + path, {"X-API-Key": api_key}, fingerprint=p.get("fingerprint"))

    me = api("/rest/system/status")["myID"]
    config = api("/rest/config")
    stats_folders = api("/rest/stats/folder")
    res = []
    for d in config["folders"]:
        name, ident = d.get("label") or d["id"], d["id"]
        key = f"syncthing/folder/{ident}"
        if d.get("paused"):
            res.append(Result(key, f"Dossier {name}", "warning", "en pause", d.get("path", "")))
            continue
        s = api(f"/rest/db/status?folder={ident}")
        errors = s.get("errors", 0) + s.get("pullErrors", 0)
        missing = s.get("needTotalItems", 0)
        state_st = s.get("state", "?")
        last = (stats_folders.get(ident) or {}).get("lastScan")
        detail = (f"{d.get('path')} : état « {state_st} », {s.get('localFiles', 0)} fichiers, "
                  f"{missing} éléments à recevoir, {errors} erreurs"
                  + (f" ; dernière analyse {since(_date(last))}" if last else "") + ".")
        if errors or state_st in ("error", "unknown"):
            try:
                items = api(f"/rest/folder/errors?folder={ident}").get("errors") or []
                detail += "\n" + "\n".join(f"{e['path']} : {e['error']}" for e in items[:20])
            except Unavailable:
                pass
            res.append(Result(key, f"Dossier {name}", "critical", f"{errors} erreurs ({state_st})", detail))
        elif missing:
            res.append(Result(key, f"Dossier {name}", "warning", f"{missing} éléments en attente ({state_st})", detail))
        else:
            res.append(Result(key, f"Dossier {name}", "ok", "synchronisé" if state_st == "idle" else state_st, detail))

    orange, red = p.get("device_d", [2, 7])
    ignored = set(p.get("ignored_devices", []))
    connections = api("/rest/system/connections").get("connections", {})
    stats_app = api("/rest/stats/device")
    for a in config["devices"]:
        if a["deviceID"] == me or a.get("name") in ignored:
            continue
        name, key = a.get("name") or a["deviceID"][:7], f"syncthing/device/{a['deviceID'][:7]}"
        if a.get("paused"):
            res.append(Result(key, f"Appareil {name}", "warning", "en pause"))
            continue
        if connections.get(a["deviceID"], {}).get("connected"):
            res.append(Result(key, f"Appareil {name}", "ok", "connecté"))
            continue
        seen = (stats_app.get(a["deviceID"]) or {}).get("lastSeen")
        date = _date(seen) if seen else None
        if not date or date.year < 2000:  # Syncthing renvoie 1970 pour « jamais »
            res.append(Result(key, f"Appareil {name}", "critical", "jamais connecté"))
            continue
        age_d = (now() - date).total_seconds() / 86400
        res.append(Result(key, f"Appareil {name}", by_thresholds(age_d, orange, red), f"vu {since(date)}",
                            f"Déconnecté. Seuils {orange} / {red} jours.", {"age_d": age_d}))
    for r in res:  # affichage : un bloc par sorte, une icône à la place du mot répété
        for prefix, block, icon in (("Dossier ", "Dossiers partagés", "folder"), ("Appareil ", "Appareils", "device")):
            if r.title.startswith(prefix):
                r.title, r.block, r.icon = r.title.removeprefix(prefix), block, icon
    return res
