"""Côté PC : signe de vie envoyé au service de supervision du serveur, et pastilles du serveur reprises ici.

À chaque passage : POST <url>/api/battement avec le résumé des contrôles locaux ; le serveur répond
par son propre état (même format que GET /api/etat), dont les pastilles s'affichent ici dans leurs
groupes (Proxmox, Syncthing…). Serveur injoignable : une seule pastille rouge « Serveur de supervision »,
les pastilles locales restent.

Entre deux signes de vie, l'état du serveur arrive par son flux d'événements (abonnement.py) : chaque état reçu
relance ce contrôle, qui le reprend sans requête ; le signe de vie part toujours toutes les `intervalle` secondes.
Flux coupé : l'état revient avec chaque signe de vie, comme avant.

Paramètres :
  url        http://192.168.1.x:8300
  jeton      nom du secret partagé avec le serveur (défaut SUPERVISION_JETON), voir jetons.py
  secrets, sops   fichier chiffré où le trouver, et chemin de sops
  groupe     groupe de la pastille « Serveur de supervision »
  flux       false : pas d'abonnement au flux du serveur (défaut : true)
  ca         certificat de l'autorité qui a signé celui du serveur (HTTPS)
"""
import socket
import time

from statusdots.model import Unavailable, Result
from statusdots.network import json_api

RELAYS = True       # reprend les pastilles d'un autre service : ni fiche, ni résumé envoyé au serveur


def check(p, ctx):
    station = socket.gethostname()
    key, title = "remote/server", "Serveur de supervision"
    token = ctx.secrets.read(p.get("token", "SUPERVISION_JETON"), p)
    if not token:
        raise Unavailable(f"secret {p.get('token', 'SUPERVISION_JETON')} introuvable")
    url = p["url"].rstrip("/")
    subscription = getattr(ctx.engine, "subscriptions_server", {}).get(url)
    heartbeats = ctx.engine.__dict__.setdefault("heartbeats_sent", {})
    heartbeat_of = time.time() - heartbeats.get(url, 0) >= p.get("interval", 120) - 5
    if subscription and subscription.fresh() and not heartbeat_of:
        state, origin = subscription.state, "flux du serveur, en direct"
    else:
        try:
            state = json_api(url + "/api/heartbeat", {"Authorization": f"Bearer {token}"},
                            body={"station": station, "summary": ctx.engine.summary_local()}, timeout=20)
        except Unavailable as e:
            return [Result(key, title, "critical", "jeton refusé" if "HTTP 401" in str(e) else "injoignable",
                             f"{e}\nLes pastilles du serveur (Proxmox, Syncthing…) ne sont plus affichées ici.")]
        heartbeats[url] = time.time()
        origin = "flux du serveur en direct" if subscription and subscription.connected else \
            "signe de vie" + (f" ; flux du serveur coupé : {subscription.error}" if subscription and subscription.error else "")
    res = [Result(key, title, "ok", f"joignable ({state.get('host', '?')})",
                    f"{p['url']} : état global {state.get('global')}, mis à jour le {state.get('updated')} ({origin}).")]
    for g in state.get("groups", []):
        for c in g["checks"]:
            if c["key"].startswith(f"heartbeat/{station}/"):
                continue  # ce que le serveur sait de ce PC : on l'a déjà ici, en direct
            res.append(Result(f"remote/{c['key']}", c["title"], c["state"], c["value"],
                                c.get("detail", "") + (f"\n{c['note']}" if c.get("note") else ""),
                                {"server_measure": c.get("measured"), "gauges": c.get("gauges"),
                                 "content": c.get("content"), "with_value": c.get("with_value"),
                                 # bouton déclaré par le serveur : affiché ici, clic relayé (actions.py)
                                 "action_server": c.get("action")},
                                group=g["name"], runbook=c.get("runbook") or "", row=c.get("row", ""),
                                column=c.get("column", ""), block=c.get("block", ""), icon=c.get("icon", ""),
                                link=c.get("link") or ""))
    return res
