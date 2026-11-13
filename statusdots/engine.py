"""Engine: runs the checks at their own pace, keeps the results, detects the changes of state."""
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
        # active = false: check planned but not relevant yet (for example BitLocker before Windows Pro):
        # neither run nor shown.
        self.checks = [c for c in config["check"] if c.get("active", True)]
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.file_state = self.folder / "state.json"
        self.file_history = self.folder / "history.jsonl"
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.listeners = []           # functions (key, old, new, check) called on each change
        self.upcoming = {i: 0.0 for i in range(len(self.checks))}
        self.running = set()
        self.results = {}           # key → dict; "source" = index of the check in the configuration
        self.last_states = {}      # key → effective state, to detect the changes
        self.actions_running = {}    # scheduled task started from the page → timestamp (actions.py)
        self.on_rerun_complete = []  # functions without argument called when all the checks run again
        self.events = EventBus()            # event stream of the pages (events.py): signalled after each measurement
        self.relay_actions = []      # functions(task) for an action declared elsewhere: answer, or None when it is not theirs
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
        # A changed configuration can shift the indices: only what still matches is kept.
        self.results = {k: r for k, r in self.results.items()
                          if 0 <= r.get("source", -1) < len(self.checks)
                          and r.get("type") == self.checks[r["source"]]["type"]}

    def save_now(self):
        """Writes the state then stops writing: called just before the data is moved (the service then restarts on
        the new location; nothing must appear again in the old one)."""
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

    # --- running ------------------------------------------------------------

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
        except Exception as e:  # a broken check must not stop the others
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
                # The last known values are kept; they will turn grey as they age.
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
        """Does this check type take over the dots of another service?"""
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
                # Dot relayed from the server: its own runbook or none (not the one of the relaying check).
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
        """Buttons of a result: "actions" (all those whose condition is met, in order) and "action" (the first one:
        relay to the PC, schema view). Dot relayed from the server: its button, running over there or relayed
        from here a moment ago."""
        items = [{**a, "running": a["task"] in self.actions_running} for a in actions_of(c, r["title"], r)]
        if not items and (a := (r.get("data") or {}).get("action_server")):
            items = [{**a, "running": bool(a.get("running")) or a["task"] in self.actions_running}]
        return {"action": items[0], "actions": items} if items else {}

    def alert(self, r):
        """Does the check of this result notify (notification, e-mail, state sent to the server)?
        `alert = false` in the configuration: dot only."""
        return self.checks[r["source"]].get("alert", True)

    def summary_local(self):
        """State of the checks of this service (without the results relayed from another one), sent to the server
        with each heartbeat: the server can thus notify when the PC has a problem.
        Without the checks with `alert = false` (for example the connection of the PC: when it is down, it shows
        on the PC itself)."""
        now = time.time()
        with self.lock:
            own = [self._effective(r, now) for r in self.results.values()
                       if not self._relays(r["type"]) and self.alert(r)]
        # detail: enough to know what to do from the server (for example which git repositories), cut for the heartbeat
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

    # --- changes of state ------------------------------------------------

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
