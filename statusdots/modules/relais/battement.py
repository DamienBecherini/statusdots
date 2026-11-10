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

from statusdots.modele import Resultat, depuis, selon_seuils



def controler(p, _ctx, postes):
    res = []
    for poste in p["postes"]:
        nom = poste["nom"]
        b = postes.battements.get(nom)
        cle = f"battement/{nom}"
        if not b:
            res.append(Resultat(f"{cle}/vie", f"{nom} : signe de vie", "critique", "jamais reçu",
                                "Le service de supervision de ce poste n'a encore rien envoyé (contrôle « distant » "
                                "dans sa configuration)."))
            continue
        date = datetime.fromtimestamp(b["t"], timezone.utc)
        age_h = (datetime.now(timezone.utc) - date).total_seconds() / 3600
        orange, rouge = poste.get("orange_h", 48), poste.get("rouge_h", 120)
        res.append(Resultat(f"{cle}/vie", f"{nom} : signe de vie", selon_seuils(age_h, orange, rouge),
                            depuis(date), f"Dernier signe de vie le {date.astimezone().strftime('%d/%m à %H:%M')}. "
                            f"Seuils {orange} / {rouge} h (PC éteint ou service arrêté).", {"age_h": age_h}))
        r = b.get("resume") or {}
        problemes = r.get("problemes", [])
        rouges = [x for x in problemes if x["etat"] == "critique"]
        oranges = [x for x in problemes if x["etat"] == "attention"]
        if rouges or oranges:
            valeur = ", ".join(filter(None, [f"{len(rouges)} rouge{'s' if len(rouges) > 1 else ''}" if rouges else "",
                                             f"{len(oranges)} orange{'s' if len(oranges) > 1 else ''}" if oranges else ""]))
            valeur += " : " + ", ".join(x["titre"] for x in (rouges + oranges)[:3])
        else:
            valeur = "tout va bien" if r.get("global") == "ok" else f"{len(problemes)} pastille(s) grise(s)"
        # Sous chaque problème, le détail de la pastille du PC (quels dépôts, quel disque…), en retrait.
        detail = "\n\n".join(f"[{x['etat']}] {x['groupe']} / {x['titre']} : {x['valeur']}"
                             + ("".join(f"\n    {l}" for l in x["detail"].strip().splitlines()) if x.get("detail") else "")
                             for x in problemes)
        res.append(Resultat(f"{cle}/etat", f"{nom} : état", r.get("global", "inconnu"),
                            valeur if age_h < 1 else f"{valeur} (il y a {depuis(date).removeprefix('il y a ')})",
                            detail or f"{r.get('nombre', 0)} contrôles, tous au vert."))
    return res
