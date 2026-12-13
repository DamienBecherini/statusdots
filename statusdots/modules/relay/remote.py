"""PC side: heartbeat sent to the supervision service of the server, and dots of the server taken over here.

On each run: POST <url>/api/heartbeat with the summary of the local checks; the server answers with its own state
(same format as GET /api/state), whose dots are shown here in their groups (Proxmox, Syncthing…). Server
unreachable: a single red dot « Serveur de supervision », the local dots stay.

Between two heartbeats, the state of the server arrives through its event stream (subscription.py): each state
received runs this check again, which takes it over without a request; the heartbeat still leaves every `interval`
seconds. Stream cut: the state comes back with each heartbeat, as before.

Parameters:
  url        http://192.168.1.x:8300
  token      name of the secret shared with the server (default SUPERVISION_TOKEN), see tokens.py
  secrets, sops   encrypted file where to find it, and path of sops
  group      group of the dot « Serveur de supervision »
  events     false: no subscription to the event stream of the server (default: true)
  ca         certificate of the authority that signed the one of the server (HTTPS)
"""
import socket
import time

from statusdots.model import Unavailable, Result
from statusdots.network import json_api

RELAYS = True       # takes over the dots of another service: no runbook, no summary sent to the server


def check(p, ctx):
    station = socket.gethostname()
    key, title = "remote/server", "Serveur de supervision"
    token = ctx.secrets.read(p.get("token", "SUPERVISION_TOKEN"), p)
    if not token:
        raise Unavailable(f"secret {p.get('token', 'SUPERVISION_TOKEN')} introuvable")
    url = p["url"].rstrip("/")
    subscription = getattr(ctx.engine, "subscriptions_server", {}).get(url)
    heartbeats = ctx.engine.__dict__.setdefault("heartbeats_sent", {})
    heartbeat_of = time.time() - heartbeats.get(url, 0) >= p.get("interval", 120) - 5
    if subscription and subscription.fresh() and not heartbeat_of:
        state, origin = subscription.state, "flux du serveur, en direct"
    else:
        try:
            state = json_api(url + "/api/heartbeat", {"Authorization": f"Bearer {token}"},
                            body={"station": station, "summary": ctx.engine.summary_local()}, timeout=20,
                            ca=p.get("ca"))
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
                continue  # what the server knows about this PC: we already have it here, live
            res.append(Result(f"remote/{c['key']}", c["title"], c["state"], c["value"],
                                c.get("detail", "") + (f"\n{c['note']}" if c.get("note") else ""),
                                {"server_measure": c.get("measured"), "gauges": c.get("gauges"),
                                 "content": c.get("content"), "with_value": c.get("with_value"),
                                 # button declared by the server: shown here, click relayed (actions.py)
                                 "action_server": c.get("action"),
                                 # mute set on the server: the dot counts and alerts no more here either
                                 "muted_remote": c.get("muted")},
                                group=g["name"], runbook=c.get("runbook") or "", row=c.get("row", ""),
                                column=c.get("column", ""), block=c.get("block", ""), icon=c.get("icon", ""),
                                link=c.get("link") or ""))
    return res
