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
from .mutes import Mutes, matches
from .registry import Registry

log = logging.getLogger(__name__)


def _iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def _counted(checks):
    """State of a group: its worst dot, muted ones left out (all muted: green)."""
    counted = [x["state"] for x in checks if not x.get("muted")]
    return worst(counted) if counted else "ok"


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
        self.relay_mutes = []        # functions(operation, body) for a dot of another service (mutes): answer, or None
        self.mutes = Mutes(self.folder / "mutes.json")
        self.history_lock = threading.Lock()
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
            muted = self.mute_of(r)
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
                **({"muted": muted} if muted else {}),
                **self.buttons_of(c, r),
            })
        icons = self.service.get("group_icons", {})
        # A muted dot keeps its color but counts neither in its group nor in the global state.
        items = [{"name": n, "state": _counted(groups[n]), "checks": groups[n], "icon": icons.get(n, ""),
                  "muted": sum(1 for x in groups[n] if x.get("muted"))} for n in order if n in groups]
        return {"global": worst(g["state"] for g in items), "host": socket.gethostname(),
                "updated": _iso(now), "groups": items, "muted": sum(g["muted"] for g in items)}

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
        `alert = false` in the configuration, or a muted dot: dot only."""
        return self.checks[r["source"]].get("alert", True) and not self.mute_of(r)

    # --- mutes (mutes.py) ----------------------------------------------------

    def _group_of(self, r):
        return r.get("group") or self.checks[r["source"]].get("group", "Divers")

    def mute_of(self, r):
        """Mute covering this result: set here, or on the server for a dot relayed from it ("remote": true)."""
        remote = (r.get("data") or {}).get("muted_remote")
        if remote:
            return {**remote, "remote": True}
        return self.mutes.match(r["key"], self._group_of(r), r["title"])

    def _covered(self, pattern):
        """Results covered by a pattern: [(key, title, state)]."""
        with self.lock:
            return [(k, r["title"], r["state"]) for k, r in self.results.items()
                    if matches(pattern, k, self._group_of(r), r["title"])]

    def _log_mute(self, pattern, text):
        """One line of history per dot covered, so that its detail tells when it was muted or unmuted."""
        rows = [{"t": _iso(time.time()), "key": k, "title": title, "from": state, "to": state, "value": text,
                 "mute": True} for k, title, state in self._covered(pattern)]
        if not rows or getattr(self, "frozen", False):
            return
        with self.history_lock, self.file_history.open("a", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def _relayed(self, operation, body):
        for f in self.relay_mutes:
            answer = f(operation, body)
            if answer is not None:
                return answer
        return None

    def mute(self, pattern, reason="", until=None, lift_on_ok=None):
        """Mutes a dot (its key) or several (pattern). A dot relayed from the server: muted over there."""
        body = {"pattern": pattern, "reason": reason, "until": until, "lift_on_ok": lift_on_ok}
        answer = self._relayed("set", body)
        if answer is not None:
            return answer
        entry = self.mutes.set(pattern, reason, until, lift_on_ok)
        self._log_mute(entry["pattern"], "mis en sourdine" + (f" : {entry['reason']}" if entry["reason"] else ""))
        self.events.signal("state")
        return entry

    def unmute(self, pattern):
        """Removes a mute (its pattern). Returns the entry removed, or None when there was none."""
        if self.mutes.get(pattern) is None:
            answer = self._relayed("remove", {"pattern": pattern})
            if answer is not None:
                return answer
        entry = self.mutes.remove(pattern)
        if entry:
            self._log_mute(pattern, "sourdine retirée")
            self.events.signal("state")
        return entry

    def mutes_list(self):
        """Mutes set here, then those of the server seen on its relayed dots ("remote": true)."""
        items = self.mutes.list()
        seen = {m["pattern"] for m in items}
        with self.lock:
            remote = [(r.get("data") or {}).get("muted_remote") for r in self.results.values()]
        for m in remote:
            if m and m.get("pattern") not in seen:
                seen.add(m.get("pattern"))
                items.append({**m, "remote": True})
        return items

    def _lift_mutes(self, changes):
        """Mutes whose last day is over, and those lifted by a dot that turned green again."""
        lifted = False
        for m in self.mutes.expire():
            self._log_mute(m["pattern"], "fin de la sourdine (date atteinte)")
            lifted = True
        for key, old, e in changes:
            if e["state"] != "ok" or old in (None, "ok"):
                continue
            m = self.mutes.match(key, self._group_of(e), e["title"])
            if m and m.get("lift_on_ok") and self.mutes.remove(m["pattern"]):
                self._log_mute(m["pattern"], "sourdine levée : retour au vert")
                lifted = True
        if lifted:
            self.events.signal("state")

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
        if getattr(self, "frozen", False):
            return
        if not changes:
            if self.mutes.items:
                self._lift_mutes([])
            return
        with self.history_lock, self.file_history.open("a", encoding="utf-8") as f:
            for key, old, e in changes:
                f.write(json.dumps({"t": _iso(now), "key": key, "title": e["title"], "from": old,
                                    "to": e["state"], "value": e["value"]}, ensure_ascii=False) + "\n")
        for key, old, e in changes:
            for f in self.listeners:
                try:
                    f(key, old, e)
                except Exception:
                    log.exception("Écouteur en échec")
        self._lift_mutes(changes)   # after the listeners: a muted dot that turns green sends no "back to normal"
