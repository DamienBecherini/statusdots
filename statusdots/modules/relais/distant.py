"""Côté PC : signe de vie envoyé au service de supervision du serveur, et pastilles du serveur reprises ici.

À chaque passage : POST <url>/api/battement avec le résumé des contrôles locaux ; le serveur répond
par son propre état (même format que GET /api/etat), dont les pastilles s'affichent ici dans leurs
groupes (Proxmox, Syncthing…). Serveur injoignable : une seule pastille rouge « Serveur de supervision »,
les pastilles locales restent.

Paramètres :
  url        http://192.168.1.x:8300
  jeton      nom du secret partagé avec le serveur (défaut SUPERVISION_JETON), voir jetons.py
  secrets, sops   fichier chiffré où le trouver, et chemin de sops
  groupe     groupe de la pastille « Serveur de supervision »
"""
import socket

from statusdots.modele import Indisponible, Resultat
from statusdots.reseau import json_api

RELAIE = True       # reprend les pastilles d'un autre service : ni fiche, ni résumé envoyé au serveur


def controler(p, ctx):
    poste = socket.gethostname()
    cle, titre = "distant/serveur", "Serveur de supervision"
    jeton = ctx.secrets.lire(p.get("jeton", "SUPERVISION_JETON"), p)
    if not jeton:
        raise Indisponible(f"secret {p.get('jeton', 'SUPERVISION_JETON')} introuvable")
    try:
        etat = json_api(p["url"].rstrip("/") + "/api/battement", {"Authorization": f"Bearer {jeton}"},
                        corps={"poste": poste, "resume": ctx.moteur.resume_local()}, timeout=20)
    except Indisponible as e:
        return [Resultat(cle, titre, "critique", "jeton refusé" if "HTTP 401" in str(e) else "injoignable",
                         f"{e}\nLes pastilles du serveur (Proxmox, Syncthing…) ne sont plus affichées ici.")]
    res = [Resultat(cle, titre, "ok", f"joignable ({etat.get('hote', '?')})",
                    f"{p['url']} : état global {etat.get('global')}, mis à jour le {etat.get('maj')}.")]
    for g in etat.get("groupes", []):
        for c in g["controles"]:
            if c["cle"].startswith(f"battement/{poste}/"):
                continue  # ce que le serveur sait de ce PC : on l'a déjà ici, en direct
            res.append(Resultat(f"distant/{c['cle']}", c["titre"], c["etat"], c["valeur"],
                                c.get("detail", "") + (f"\n{c['note']}" if c.get("note") else ""),
                                {"mesure_serveur": c.get("mesure"), "jauges": c.get("jauges"),
                                 "contenu": c.get("contenu"), "avec_valeur": c.get("avec_valeur"),
                                 # bouton déclaré par le serveur : affiché ici, clic relayé (actions.py)
                                 "action_serveur": c.get("action")},
                                groupe=g["nom"], fiche=c.get("fiche") or "", ligne=c.get("ligne", ""),
                                colonne=c.get("colonne", ""), bloc=c.get("bloc", ""), icone=c.get("icone", ""),
                                lien=c.get("lien") or ""))
    return res
