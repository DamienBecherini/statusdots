"""Côté serveur : les postes (PC) donnent-ils signe de vie, et vont-ils bien ?

Chaque poste envoie régulièrement un signe de vie (POST /api/battement, voir distant.py) avec le
résumé de ses propres contrôles. Ici, deux pastilles par poste :
  « signe de vie »  âge du dernier envoi : orange_h, rouge_h (défaut 48 et 120 h ; un PC éteint pendant
                    un week-end ne doit pas alerter, une semaine de silence si)
  « état »          état global du poste à son dernier envoi, avec la liste de ses pastilles qui ne sont
                    pas au vert : le serveur peut ainsi prévenir par e-mail d'une sauvegarde en échec sur le PC
Paramètres : postes = [{nom, orange_h?, rouge_h?}] ; nom = nom d'hôte du PC (socket.gethostname()).
"""
from datetime import datetime, timezone

from statusdots.model import Result, since, by_thresholds



def check(p, _ctx, stations):
    res = []
    for station in p["stations"]:
        name = station["name"]
        b = stations.heartbeats.get(name)
        key = f"heartbeat/{name}"
        if not b:
            res.append(Result(f"{key}/life", f"{name} : signe de vie", "critical", "jamais reçu",
                                "Le service de supervision de ce poste n'a encore rien envoyé (contrôle « distant » "
                                "dans sa configuration)."))
            continue
        date = datetime.fromtimestamp(b["t"], timezone.utc)
        age_h = (datetime.now(timezone.utc) - date).total_seconds() / 3600
        orange, red = station.get("orange_h", 48), station.get("red_h", 120)
        res.append(Result(f"{key}/life", f"{name} : signe de vie", by_thresholds(age_h, orange, red),
                            since(date), f"Dernier signe de vie le {date.astimezone().strftime('%d/%m à %H:%M')}. "
                            f"Seuils {orange} / {red} h (PC éteint ou service arrêté).", {"age_h": age_h}))
        r = b.get("summary") or {}
        problems = r.get("problems", [])
        reds = [x for x in problems if x["state"] == "critical"]
        oranges = [x for x in problems if x["state"] == "warning"]
        if reds or oranges:
            value = ", ".join(filter(None, [f"{len(reds)} rouge{'s' if len(reds) > 1 else ''}" if reds else "",
                                             f"{len(oranges)} orange{'s' if len(oranges) > 1 else ''}" if oranges else ""]))
            value += " : " + ", ".join(x["title"] for x in (reds + oranges)[:3])
        else:
            value = "tout va bien" if r.get("global") == "ok" else f"{len(problems)} pastille(s) grise(s)"
        # Sous chaque problème, le détail de la pastille du PC (quels dépôts, quel disque…), en retrait.
        detail = "\n\n".join(f"[{x['state']}] {x['group']} / {x['title']} : {x['value']}"
                             + ("".join(f"\n    {l}" for l in x["detail"].strip().splitlines()) if x.get("detail") else "")
                             for x in problems)
        res.append(Result(f"{key}/state", f"{name} : état", r.get("global", "unknown"),
                            value if age_h < 1 else f"{value} (il y a {since(date).removeprefix('il y a ')})",
                            detail or f"{r.get('count', 0)} contrôles, tous au vert."))
    return res
