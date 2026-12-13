"""Heartbeats received by the server, restart of the servers and relay of the actions, PC side."""
import json
import logging
import time

from statusdots import tokens
from statusdots.model import Unavailable
from statusdots.mutes import matches
from statusdots.network import json_api

log = logging.getLogger(__name__)


def _authorization(remote):
    """Header of the token shared with the server (the same as for the heartbeat): the server refuses a POST coming
    from the network without it."""
    token = tokens.read(remote.get("token", "SUPERVISION_TOKEN"), remote)
    return {"Authorization": f"Bearer {token}"} if token else {}


class Stations:
    def __init__(self, engine):
        self.engine = engine
        self.file = engine.folder / "heartbeats.json"
        self.lock = engine.lock
        self.heartbeats = {}            # poste → {"t": horodatage, "resume": …}
        try:
            self.heartbeats = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass

    def receive(self, station, summary):
        with self.lock:
            self.heartbeats[station] = {"t": time.time(), "summary": summary}
            if not getattr(self.engine, "frozen", False):
                tmp = self.file.with_suffix(".tmp")
                tmp.write_text(json.dumps(self.heartbeats, ensure_ascii=False), encoding="utf-8")
                tmp.replace(self.file)
        # The "heartbeat" checks run again so that the received state shows right away.
        self.engine.rerun(lambda c: c["type"] == "heartbeat")


def rerun_servers(engine, remotes):
    """Full rerun on the PC: the server reruns its own as well, then its state is read again once its measurements are done."""
    for c in remotes:
        try:
            json_api(c["url"].rstrip("/") + "/api/rerun", _authorization(c), body={}, timeout=5, ca=c.get("ca"))
        except Unavailable as e:
            log.warning("Relance du serveur %s impossible : %s", c["url"], e)
    for waiting in (15, 45):  # the ssh checks of the server take a few seconds, the sites more
        time.sleep(waiting)
        engine.rerun(lambda c: c["type"] == "remote")


def relay_action(engine, task):
    """Button of a dot relayed from the server: the click is forwarded to it; it only runs its declared actions. None when it is not one."""
    with engine.lock:
        remote = next((engine.checks[r["source"]] for r in engine.results.values()
                        if ((r.get("data") or {}).get("action_server") or {}).get("task") == task), None)
    if remote is None:
        return None
    try:
        json_api(remote["url"].rstrip("/") + "/api/action", _authorization(remote), body={"task": task},
                 timeout=30, ca=remote.get("ca"))
    except Unavailable as e:
        raise ValueError(f"lancement impossible sur le serveur : {e}") from e
    log.info("Action « %s » relayée au serveur", task)
    engine.rerun(lambda c: c["type"] == "remote")
    return {"ok": True, "server": True}


def relay_mute(engine, operation, body):
    """Mute of a dot relayed from the server (key "remote/…", or a pattern that only covers such dots): set or
    removed over there, where its alerts are sent. None when it is not one."""
    pattern = str(body.get("pattern") or "")
    with engine.lock:
        relayed = [(k, r) for k, r in engine.results.items()
                   if engine.checks[r["source"]]["type"] == "remote" and k != "remote/server"]
        # A mute already set on the server (its own pattern, without "remote/"): changed or removed over there.
        owner = next((r for k, r in relayed
                      if ((r.get("data") or {}).get("muted_remote") or {}).get("pattern") == pattern), None)
        if owner is None and operation == "remove" and pattern.startswith("remote/"):
            owner = next((r for k, r in relayed if matches(pattern, k, r.get("group", ""), r["title"])), None)
        elif owner is None and operation == "set":
            covered = [(k, r) for k, r in engine.results.items()
                       if matches(pattern, k, r.get("group") or engine.checks[r["source"]].get("group", ""), r["title"])]
            owner = next((r for k, r in covered), None) if covered and all(x in relayed for x in covered) else None
        remote = engine.checks[owner["source"]] if owner else None
    if remote is None:
        return None
    sent = {**body, "pattern": pattern.removeprefix("remote/")}
    path = "/api/mutes/remove" if operation == "remove" else "/api/mutes"
    try:
        answer = json_api(remote["url"].rstrip("/") + path, _authorization(remote), body=sent, timeout=20,
                          ca=remote.get("ca"))
    except Unavailable as e:
        raise ValueError(f"sourdine impossible à transmettre au serveur : {e}") from e
    log.info("Sourdine (%s) « %s » relayée au serveur", operation, sent["pattern"])
    engine.rerun(lambda c: c["type"] == "remote")
    return {**answer, "remote": True} if isinstance(answer, dict) else answer
