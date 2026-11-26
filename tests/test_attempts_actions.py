"""Freshness with attempt file, several actions with conditions, persistent notifications (XML)."""
import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from statusdots import windows_notification
from statusdots.actions import Actions, _declared, action_of, actions_of
from statusdots.modules.system import freshness


class TestFreshnessAttempt(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.ok = self.folder / "ok.txt"
        self.ok.write_text("x")
        self.element = {"name": "Sauvegarde", "folder": str(self.folder), "pattern": "ok.txt",
                        "orange_h": 26, "red_h": 50, "attempt": "attempt.json"}

    def tearDown(self):
        self.tmp.cleanup()

    def age(self, hours):
        t = time.time() - hours * 3600
        os.utime(self.ok, (t, t))

    def attempt(self, status, reasons, ago_h=0, lock=False):
        date = (datetime.now(timezone.utc) - timedelta(hours=ago_h)).astimezone().isoformat(timespec="seconds")
        (self.folder / "attempt.json").write_text(json.dumps(
            {"date": date, "status": status, "lock": lock, "reasons": reasons}, ensure_ascii=False), encoding="utf-8")

    def check(self):
        (r,) = freshness.check({"elements": [self.element]}, None)
        return r

    def test_no_attempt_file(self):
        r = self.check()
        self.assertEqual(r.state, "ok")
        self.assertNotIn("Dernière tentative", r.detail)

    def test_attempt_succeeded(self):
        self.attempt("ok", [])
        r = self.check()
        self.assertEqual(r.state, "ok")
        self.assertIn("Dernière tentative", r.detail)
        self.assertIn("réussie", r.detail)

    def test_recent_failure_turns_orange_with_its_reason(self):
        self.age(30)
        self.attempt("failure", ["rotation : dépôt verrouillé (exécution précédente interrompue)", "other"], lock=True)
        r = self.check()
        self.assertEqual(r.state, "warning")
        self.assertTrue(r.value.startswith("échec le "), r.value)
        self.assertIn("dépôt verrouillé", r.value)
        self.assertIn("(+1)", r.value)
        self.assertTrue(r.data["attempt"]["lock"])

    def test_recent_failure_keeps_red(self):
        self.age(60)
        self.attempt("failure", ["sauvegarde : connexion au serveur de fichiers perdue"])
        self.assertEqual(self.check().state, "critical")

    def test_failure_older_than_the_success_ignored(self):
        self.attempt("failure", ["old"], ago_h=5)
        r = self.check()
        self.assertEqual(r.state, "ok")
        self.assertNotIn("échec le", r.value)

    def test_no_recent_attempt(self):
        self.age(40)
        self.attempt("ok", [], ago_h=40)
        r = self.check()
        self.assertEqual(r.state, "warning")
        self.assertIn("la tâche n'a pas tourné", r.detail)

    def test_unreadable_file_ignored(self):
        (self.folder / "attempt.json").write_text("pas du json")
        self.assertEqual(self.check().state, "ok")


class TestActions(unittest.TestCase):
    check = {"actions": {"Restic": [
        {"task": "Sauvegarde", "label": "Lancer"},
        {"task": "Deverrouillage", "label": "Déverrouiller", "when": "dépôt verrouillé"}]},
        "action": None}

    def test_unless_condition_changes_the_label(self):
        c = {"actions": {"R": [{"task": "S", "label": "Lancer", "unless": "verrouillé"},
                               {"task": "S", "label": "Déverrouiller et relancer", "when": "verrouillé"}]}}
        self.assertEqual([a["label"] for a in actions_of(c, "R", {"value": "dépôt VERROUILLÉ"})],
                         ["Déverrouiller et relancer"])
        self.assertEqual([a["label"] for a in actions_of(c, "R", {"value": "il y a 2 h"})], ["Lancer"])

    def test_condition_if(self):
        locked = {"value": "échec le 11/11 : rotation : Dépôt verrouillé", "detail": ""}
        normal = {"value": "il y a 2 h", "detail": "Dernière tentative : réussie"}
        self.assertEqual([a["task"] for a in actions_of(self.check, "Restic", locked)],
                         ["Sauvegarde", "Deverrouillage"])
        self.assertEqual([a["task"] for a in actions_of(self.check, "Restic", normal)], ["Sauvegarde"])
        self.assertEqual(len(actions_of(self.check, "Restic")), 2)     # without result: all of them
        self.assertEqual(action_of(self.check, "Restic", normal)["task"], "Sauvegarde")
        self.assertIsNone(action_of(self.check, "Autre", normal))

    def test_plain_format_always_accepted(self):
        c = {"actions": {"A": {"task": "T"}}, "action": {"task": "U"}}
        self.assertEqual([a["task"] for a in actions_of(c, "A", {})], ["T"])
        self.assertEqual([a["task"] for a in actions_of(c, "B", {})], ["U"])
        self.assertEqual(sorted(a["task"] for a in _declared(c)), ["T", "U"])

    def test_declared_flattens_lists(self):
        self.assertEqual(sorted(a["task"] for a in _declared(self.check)), ["Deverrouillage", "Sauvegarde"])

    def test_task_started_elsewhere_not_started_again(self):
        class Platform:
            def __init__(self, state):
                self.state, self.launched = state, []

            def launch_task(self, name):
                self.launched.append(name)

            def state_task(self, name):
                return {"state": self.state, "result": 0}

        def engine():
            e = type("Engine", (), {})()
            e.checks, e.relay_actions, e.actions_running = [self.check], [], {}
            e.events = type("E", (), {"signal": lambda self, topic: None})()
            e.wake = type("W", (), {"set": lambda self: None})()
            e.rerun = lambda predicate: None
            return e

        busy = Platform("Running")   # started by its schedule: followed, not started a second time
        e = engine()
        self.assertEqual(Actions(e, busy).launch("Sauvegarde"), {"ok": True, "already": True})
        self.assertEqual(busy.launched, [])
        self.assertIn("Sauvegarde", e.actions_running)
        idle = Platform("Ready")
        self.assertEqual(Actions(engine(), idle).launch("Sauvegarde"), {"ok": True})
        self.assertEqual(idle.launched, ["Sauvegarde"])


class TestNotificationXml(unittest.TestCase):
    def test_escaping_and_buttons(self):
        x = windows_notification.xml("✖ WSL <restic>", "échec & \"verrou\"", "Supervision",
                                     [(f"B{i}", f"supervision:action/T{i}") for i in range(5)], "http://127.0.0.1:8300/")
        self.assertIn("&lt;restic&gt;", x)
        self.assertIn("échec &amp;", x)
        self.assertEqual(x.count("supervision:action/"), windows_notification.MAX_BUTTONS)
        self.assertIn('scenario="reminder"', x)
        self.assertIn('arguments="dismiss"', x)

    def test_suspicious_group_refused(self):
        with self.assertRaises(ValueError):
            windows_notification.show("x", "<toast/>", "a'; Remove-Item")
        with self.assertRaises(ValueError):
            windows_notification.remove("x", "a b")

    def test_stable_and_short_tag(self):
        e = windows_notification.tag("freshness/Sauvegarde (restic)")
        self.assertEqual(e, windows_notification.tag("freshness/Sauvegarde (restic)"))
        self.assertEqual(len(e), 16)


if __name__ == "__main__":
    unittest.main()
