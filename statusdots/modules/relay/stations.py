"""Signes de vie reçus par le serveur, relance des serveurs et relais des actions, côté PC."""
import json
import logging
import time

from statusdots import tokens
from statusdots.model import Unavailable
from statusdots.network import json_api

log = logging.getLogger(__name__)


def _authorization(remote):
    """En-tête du jeton partagé avec le serveur (le même que le signe de vie) : le serveur refuse un POST
    venu du réseau sans lui."""
    token = tokens.read(remote.get("token", "SUPERVISION_JETON"), remote)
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
        # Les contrôles « battement » sont relancés pour que l'état reçu s'affiche tout de suite.
        self.engine.rerun(lambda c: c["type"] == "heartbeat")


def rerun_servers(engine, remotes):
    """Relance complète sur le PC : le serveur relance aussi les siens, puis on relit son état une fois ses mesures faites."""
    for c in remotes:
        try:
            json_api(c["url"].rstrip("/") + "/api/rerun", _authorization(c), body={}, timeout=5)
        except Unavailable as e:
            log.warning("Relance du serveur %s impossible : %s", c["url"], e)
    for waiting in (15, 45):  # les contrôles ssh du serveur prennent quelques secondes, les sites plus
        time.sleep(waiting)
        engine.rerun(lambda c: c["type"] == "remote")


def relay_action(engine, task):
    """Bouton d'une pastille relayée du serveur : le clic lui est transmis ; il ne lance que ses actions déclarées. None si ce n'en est pas un."""
    with engine.lock:
        remote = next((engine.checks[r["source"]] for r in engine.results.values()
                        if ((r.get("data") or {}).get("action_server") or {}).get("task") == task), None)
    if remote is None:
        return None
    try:
        json_api(remote["url"].rstrip("/") + "/api/action", _authorization(remote), body={"task": task},
                 timeout=30)
    except Unavailable as e:
        raise ValueError(f"lancement impossible sur le serveur : {e}") from e
    log.info("Action « %s » relayée au serveur", task)
    engine.rerun(lambda c: c["type"] == "remote")
    return {"ok": True, "server": True}
