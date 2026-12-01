"""Muted dots: a dot keeps its real color, but no longer counts in the state of its group nor in the global state,
and sends no alert (e-mail, Windows notification, summary sent to the server). For a known problem left as it is
on purpose (a client's site waiting for its owner, a machine switched off for a while).

Set from the detail of a dot (dashboard), the API (/api/mutes) or the command line (python -m statusdots mute).
Storage: mutes.json in the data folder, a list of entries:
  pattern     key of a result ("http/example.com"), or a pattern with "*" (fnmatch), compared with the key and
              with "group/title" ("Sites web/*"); case does not matter
  reason      free text shown with the dot (« en attente du propriétaire »)
  since       when it was set (UTC, ISO 8601)
  until       last day of the mute ("YYYY-MM-DD", included), or null: removed the next day
  lift_on_ok  removed when a dot it covers turns green again (default: true for a single key, false for a pattern,
              which covers dots that are already green)
"""
import fnmatch
import json
import threading
from datetime import date, datetime, timezone


def is_pattern(pattern):
    return any(ch in pattern for ch in "*?[")


def matches(pattern, key, group, title):
    p = pattern.lower()
    return fnmatch.fnmatchcase(key.lower(), p) or fnmatch.fnmatchcase(f"{group}/{title}".lower(), p)


def _until(value):
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise ValueError(f"date de fin invalide : {value!r} (attendu AAAA-MM-JJ)") from None


class Mutes:
    def __init__(self, file):
        self.file = file
        self.lock = threading.Lock()
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = []
        self.items = [m for m in data if isinstance(m, dict) and isinstance(m.get("pattern"), str)] \
            if isinstance(data, list) else []

    def _write(self):
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.items, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.file)

    def list(self):
        with self.lock:
            return [dict(m) for m in self.items]

    def get(self, pattern):
        with self.lock:
            return next((dict(m) for m in self.items if m["pattern"] == pattern), None)

    def set(self, pattern, reason="", until=None, lift_on_ok=None):
        """Adds a mute, or changes it (same pattern: its start is kept). Returns the entry."""
        pattern = str(pattern or "").strip()
        if not pattern or len(pattern) > 300:
            raise ValueError("motif de sourdine vide ou trop long")
        until = _until(until)
        if lift_on_ok is None:
            lift_on_ok = not is_pattern(pattern)
        with self.lock:
            old = next((m for m in self.items if m["pattern"] == pattern), None)
            entry = {"pattern": pattern, "reason": str(reason or "").strip()[:300],
                     "since": old["since"] if old else datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     "until": until, "lift_on_ok": bool(lift_on_ok)}
            self.items = [m for m in self.items if m["pattern"] != pattern] + [entry]
            self._write()
            return dict(entry)

    def remove(self, pattern):
        """The removed entry, or None when there was none."""
        with self.lock:
            old = next((m for m in self.items if m["pattern"] == pattern), None)
            if old:
                self.items = [m for m in self.items if m is not old]
                self._write()
            return old

    def match(self, key, group, title):
        """The mute covering this dot (the first one set), or None."""
        with self.lock:
            return next((dict(m) for m in self.items if matches(m["pattern"], key, group, title)), None)

    def expire(self, today=None):
        """Removes the mutes whose last day is over; returns them."""
        today = (today or date.today()).isoformat()
        with self.lock:
            over = [m for m in self.items if m.get("until") and m["until"] < today]
            if over:
                self.items = [m for m in self.items if m not in over]
                self._write()
            return over
