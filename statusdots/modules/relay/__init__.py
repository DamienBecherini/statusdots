"""Relay between machines: remote and heartbeat checks, heartbeat received by the server."""
import hmac
import threading
from types import SimpleNamespace

from statusdots.registry import Route

from . import heartbeat, remote
from .subscription import Subscription
from .stations import Stations, rerun_servers, relay_action, relay_mute


def routes(engine, stations, token):
    def receive(req):
        # Public route (the machine reaches the server by its IP address): the token is enough, it is never in a web page.
        provided = req.headers.get("Authorization", "").removeprefix("Bearer ")
        if not token or not hmac.compare_digest(provided.encode(), token.encode()):
            return 401, {"error": "jeton absent ou incorrect"}
        c = req.body(maximum=200_000)
        stations.receive(str(c["station"])[:100], c.get("summary") or {})
        return engine.state()
    return [Route("POST", "/api/heartbeat", receive, public=True)]


def create(ctx):
    engine, svc = ctx.engine, ctx.engine.service
    stations = Stations(engine)
    token = None
    if any(c["type"] == "heartbeat" for c in engine.checks):
        token = ctx.secrets.read(svc.get("token", "SUPERVISION_TOKEN"), svc)
    remotes = [c for c in engine.checks if c["type"] == "remote"]
    if remotes:
        engine.on_rerun_complete.append(
            lambda: threading.Thread(target=rerun_servers, args=(engine, remotes), daemon=True).start())
        engine.relay_actions.append(lambda task: relay_action(engine, task))
        engine.relay_mutes.append(lambda operation, body: relay_mute(engine, operation, body))
    # Event stream of each server (subscription.py): its state arrives live between two heartbeats.
    engine.subscriptions_server = {}
    for c in remotes:
        url = c["url"].rstrip("/")
        if c.get("events", True) and url not in engine.subscriptions_server:
            engine.subscriptions_server[url] = Subscription(
                url, lambda c=c: ctx.secrets.read(c.get("token", "SUPERVISION_TOKEN"), c),
                lambda url=url: engine.rerun(lambda x: x["type"] == "remote" and x["url"].rstrip("/") == url),
                ca=c.get("ca"))
    subscriptions = list(engine.subscriptions_server.values())
    return {"checks": {"remote": remote,
                          "heartbeat": SimpleNamespace(check=lambda p, c: heartbeat.check(p, c, stations))},
            "routes": routes(engine, stations, token),
            "start": lambda: [a.start() for a in subscriptions],
            "stop": lambda restarting: [a.stop() for a in subscriptions]}
