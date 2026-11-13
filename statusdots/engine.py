"""Moteur : lance les contrôles à leur rythme, garde les résultats, détecte les changements d'état."""
import json
import logging
import socket
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from .actions import actions_of
from .events import EventBus
from .model import Unavailable, max_age, effective, worst, transitions
from .registry import Registry

log = logging.getLogger(__name__)


def _iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


class Engine:
    def __init__(self, config, folder, registry=None):
        self.service = config.get("service", {})
        # actif = false : contrôle prévu mais pas encore pertinent (ex. BitLocker avant Windows Pro) :
        # ni lancé ni affiché.
        self.checks = [c for c in config["check"] if c.get("active", True)]
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.file_state = self.folder / "state.json"
        self.file_history = self.folder / "history.jsonl"
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.listeners = []           # fonctions (cle, ancien, nouveau, controle) appelées à chaque changement
        self.upcoming = {i: 0.0 for i in range(len(self.checks))}
        self.running = set()
        self.results = {}           # cle → dict ; « source » = indice du contrôle dans la configuration
        self.last_states = {}      # cle → état effectif, pour détecter les changements
        self.actions_running = {}    # tâche planifiée lancée depuis la page → horodatage (actions.py)
        self.on_rerun_complete = []  # fonctions sans argument appelées quand tous les contrôles sont relancés
        self.events = EventBus()            # flux d'événements des pages (flux.py) : signalé après chaque mesure
        self.relay_actions = []      # fonctions(tache) pour une action déclarée ailleurs : réponse, ou None si elle n'est pas la leur
        self._load()
        self.registry = registry or Registry(config, self)

    # --- persistance -------------------------------------------------------

    def _load(self):
        try:
            d = json.loads(self.file_state.read_text(encoding="utf-8"))
            self.results = d.get("results", {})
            self.last_states = d.get("last_states", {})
        except (OSError, ValueError):
            pass
        # Une configuration modifiée peut décaler les indices : on ne garde que ce qui correspond encore.
        self.results = {k: r for k, r in self.results.items()
                          if 0 <= r.get("source", -1) < len(self.checks)
                          and r.get("type") == self.checks[r["source"]]["type"]}

    def save_now(self):
        """Écrit l'état puis cesse d'écrire : appelé juste avant un déplacement des données (le service
        redémarre ensuite sur le nouvel emplacement ; rien ne doit réapparaître dans l'ancien)."""
        with self.lock:
            self._save()
            self.frozen = True

    def _save(self):
        if getattr(self, "frozen", False):
            return
        tmp = self.file_state.with_suffix(".tmp")
        tmp.write_text(json.dumps({"results": self.results, "last_states": self.last_states},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.file_state)

    # --- exécution ---------------------------------------------------------

    def rerun(self, filter=None):
        with self.lock:
            for i in self.upcoming:
                if filter is None or filter(self.checks[i]):
                    self.upcoming[i] = 0.0
        self.wake.set()
        if filter is None:
            for f in self.on_rerun_complete:
                f()

    def loop(self, halt):
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix="check") as pool:
            while not halt.is_set():
                now = time.time()
                with self.lock:
                    due = [i for i, t in self.upcoming.items() if t <= now and i not in self.running]
                    self.running.update(due)
                for i in due:
                    pool.submit(self._execute, i)
                self._detect_changes()
                self.wake.wait(5)
                self.wake.clear()

    def _execute(self, i):
        c = self.checks[i]
        type_ = c["type"]
        start = time.time()
        fresh, note = None, None
        try:
            check, ctx = self.registry.check(type_)
            fresh = check.check(c, ctx)
        except Unavailable as e:
            note = str(e)
        except Exception as e:  # un contrôle cassé ne doit pas arrêter les autres
            log.exception("Contrôle %s (n° %d) en échec", type_, i)
            note = f"le contrôle a échoué : {type(e).__name__}: {e}"
        duration = time.time() - start

        with self.lock:
            previous = {k: r for k, r in self.results.items() if r["source"] == i}
            if fresh is not None:
                for k in previous:
                    del self.results[k]
                for rank, r in enumerate(fresh):
                    self.results[r.key] = {**asdict(r), "source": i, "rank": rank, "type": type_,
                                             "measured": start, "duration": round(duration, 1)}
            elif previous:
                # On garde les dernières valeurs connues ; elles deviendront grises en vieillissant.
                for r in previous.values():
                    r["note"] = note
            else:
                key = f"{type_}/{c.get('name', i)}"
                self.results[key] = {"key": key, "title": c.get("title", c.get("name", type_)),
                                       "state": "unknown", "value": note, "detail": "", "data": {},
                                       "source": i, "type": type_, "measured": start, "duration": round(duration, 1)}
            self.upcoming[i] = time.time() + c.get("interval", 600)
            self.running.discard(i)
            self._save()
        self.wake.set()
        self.events.signal("state")

    # --- lecture -----------------------------------------------------------

    def _relays(self, type_):
        """Ce type de contrôle reprend-il les pastilles d'un autre service ?"""
        try:
            return getattr(self.registry.check(type_)[0], "RELAYS", False)
        except Unavailable:
            return False

    def _effective(self, r, now):
        return effective(r, max_age(self.checks[r["source"]]), now)

    def _url_runbook(self, c):
        runbook, base = c.get("runbook"), self.service.get("runbooks")
        return base + urllib.parse.quote(runbook) if runbook and base else None

    def state(self):
        now = time.time()
        with self.lock:
            results = [self._effective(r, now) for r in self.results.values()]
        order = list(self.service.get("groups", []))
        groups = {}
        for r in sorted(results, key=lambda r: (r["source"], r.get("rank", 0))):
            c = self.checks[r["source"]]
            name = r.get("group") or c.get("group", "Divers")
            if name not in order:
                order.append(name)
            groups.setdefault(name, []).append({
                "key": r["key"], "title": r["title"], "state": r["state"], "value": r["value"],
                "detail": r.get("detail", ""), "note": r.get("note"), "stale": r["stale"],
                # Pastille relayée du serveur : sa propre fiche ou aucune (pas celle du contrôle qui relaie).
                "measured": _iso(r["measured"]), "duration": r.get("duration"),
                "runbook": r.get("runbook") or (None if self._relays(r["type"]) else self._url_runbook(c)),
                "link": r.get("link") or None,
                "row": r.get("row", ""), "column": r.get("column", ""),
                "block": r.get("block") or c.get("block", ""), "icon": r.get("icon") or c.get("icons", {}).get(r["title"]) or c.get("icon", ""),
                "gauges": (r.get("data") or {}).get("gauges"),
                "content": (r.get("data") or {}).get("content"),
                "with_value": bool((r.get("data") or {}).get("with_value")),
                **({"tab": False} if c.get("tab") is False else {}),
                **self.buttons_of(c, r),
            })
        icons = self.service.get("group_icons", {})
        items = [{"name": n, "state": worst(x["state"] for x in groups[n]), "checks": groups[n],
                  "icon": icons.get(n, "")} for n in order if n in groups]
        return {"global": worst(g["state"] for g in items), "host": socket.gethostname(),
                "updated": _iso(now), "groups": items}

    def buttons_of(self, c, r):
        """Boutons d'un résultat : « actions » (toutes celles dont la condition est remplie, dans l'ordre) et
        « action » (la première : relais vers le PC, vue schéma). Pastille relayée du serveur : son bouton, en
        cours chez lui ou relayé d'ici à l'instant."""
        items = [{**a, "running": a["task"] in self.actions_running} for a in actions_of(c, r["title"], r)]
        if not items and (a := (r.get("data") or {}).get("action_server")):
            items = [{**a, "running": bool(a.get("running")) or a["task"] in self.actions_running}]
        return {"action": items[0], "actions": items} if items else {}

    def alert(self, r):
        """Le contrôle de ce résultat prévient-il (notification, e-mail, état envoyé au serveur) ?
        `alerte = false` dans la configuration : pastille seulement."""
        return self.checks[r["source"]].get("alert", True)

    def summary_local(self):
        """État des contrôles propres à ce service (sans les résultats relayés d'un autre), envoyé au
        serveur avec chaque signe de vie : le serveur peut ainsi prévenir quand le PC a un problème.
        Sans les contrôles `alerte = false` (ex. la connexion du PC : coupée, elle se voit sur le PC même)."""
        now = time.time()
        with self.lock:
            own = [self._effective(r, now) for r in self.results.values()
                       if not self._relays(r["type"]) and self.alert(r)]
        # detail : de quoi savoir quoi faire depuis le serveur (ex. quels dépôts git), tronqué pour le signe de vie
        problems = [{"title": r["title"], "state": r["state"], "value": r["value"],
                      "group": r.get("group") or self.checks[r["source"]].get("group", "Divers"),
                      "detail": (r.get("detail") or "")[:1200]}
                     for r in own if r["state"] != "ok"]
        return {"global": worst(r["state"] for r in own), "count": len(own), "problems": problems}

    def history(self, key=None, limit=50):
        try:
            rows = self.file_history.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        events = [json.loads(l) for l in rows if l.strip()]
        if key:
            events = [e for e in events if e["key"] == key]
        return events[-limit:][::-1]

    # --- changements d'état ------------------------------------------------

    def _detect_changes(self):
        now = time.time()
        with self.lock:
            changes = transitions({key: self._effective(r, now) for key, r in self.results.items()}, self.last_states)
            for key, _old, e in changes:
                self.last_states[key] = e["state"]
            if changes:
                self._save()
        if not changes or getattr(self, "frozen", False):
            return
        with self.file_history.open("a", encoding="utf-8") as f:
            for key, old, e in changes:
                f.write(json.dumps({"t": _iso(now), "key": key, "title": e["title"], "from": old,
                                    "to": e["state"], "value": e["value"]}, ensure_ascii=False) + "\n")
        for key, old, e in changes:
            for f in self.listeners:
                try:
                    f(key, old, e)
                except Exception:
                    log.exception("Écouteur en échec")
