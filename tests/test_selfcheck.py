"""The "selfcheck" check: report of a machine read over SSH, silence, Internet cut here, unreadable report."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from statusdots.model import Unavailable
from statusdots.modules import selfcheck

SENTINEL = "https://temoin.exemple/"
REPORT = {"format": 1, "host": "box-essai", "date": "2026-12-08T00:10:00+01:00", "state": "alert", "points": [
    {"check": "10-machine", "name": "disque /", "state": "ok", "detail": "13 % occupés"},
    {"check": "20-exports", "name": "export de dolibarr", "state": "alert", "detail": "dernier réussi il y a 40 heure(s)"},
]}


def ssh(code=0, out="", err=""):
    """Fake `subprocess.run`: what the ssh command answers."""
    return lambda *_a, **_k: SimpleNamespace(returncode=code, stdout=out.encode(), stderr=err.encode())


def fetch(cut):
    def f(_url, *_a, **_k):
        if cut:
            raise Unavailable("pas de réponse")
        return 200, b"", 0.1
    return f


def later(minutes):
    """The clock of the check, moved forward."""
    instant = time.time() + minutes * 60
    return mock.patch.object(selfcheck.time, "time", lambda: instant)


class Selfcheck(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.folder = Path(self.temporary.name)
        self.check = self.create()

    def create(self):
        return selfcheck.create(SimpleNamespace(folder=self.folder))["checks"]["selfcheck"].check

    def run_check(self, answer, cut=False, **element):
        params = {"elements": [{"name": "Client A", "host": "box-a", **element}], "internet": [SENTINEL]}
        with mock.patch.object(selfcheck.subprocess, "run", answer), mock.patch.object(selfcheck, "fetch", fetch(cut)):
            return {r.key: r for r in self.check(params, None)}

    def silence(self, minutes, answer=ssh(255, err="timed out"), **element):
        """A report read `minutes` ago, then no answer."""
        self.run_check(ssh(1, json.dumps(REPORT)))
        with later(minutes):
            return self.run_check(answer, **element)["selfcheck/Client A/link"]

    def test_report_read_gives_the_link_and_one_dot_per_point(self):
        res = self.run_check(ssh(1, json.dumps(REPORT)))  # the machine answers 1 when it has an alert
        self.assertEqual(res["selfcheck/Client A/link"].state, "ok")
        self.assertEqual(res["selfcheck/Client A/10-machine/disque /"].state, "ok")
        export = res["selfcheck/Client A/20-exports/export de dolibarr"]
        self.assertEqual((export.state, export.value, export.group), ("critical", "dernier réussi il y a 40 heure(s)", "Client A"))

    def test_block_of_a_dot_is_its_check_without_the_number(self):
        res = self.run_check(ssh(1, json.dumps(REPORT)))
        self.assertEqual(res["selfcheck/Client A/10-machine/disque /"].block, "Machine")
        self.assertEqual(res["selfcheck/Client A/20-exports/export de dolibarr"].block, "Exports")
        self.assertEqual(res["selfcheck/Client A/link"].block, "")  # the link stays at the head of the group
        self.assertEqual([selfcheck._block(c) for c in ("50-sauvegarde-hors-site", "dolibarr", "07_db", "", "12")],
                         ["Sauvegarde hors site", "Dolibarr", "Db", "Autres", "Autres"])

    def test_alert_state_and_group_of_the_element(self):
        res = self.run_check(ssh(1, json.dumps(REPORT)), alert_state="warning", group="Clients")
        export = res["selfcheck/Client A/20-exports/export de dolibarr"]
        self.assertEqual((export.state, export.group), ("warning", "Clients"))

    def test_unknown_state_of_a_point_is_grey(self):
        report = {**REPORT, "points": [{"check": "x", "name": "y", "state": "vert", "detail": ""}]}
        self.assertEqual(self.run_check(ssh(0, json.dumps(report)))["selfcheck/Client A/x/y"].state, "unknown")

    def test_two_points_of_the_same_name_are_both_kept(self):
        point = {"check": "x", "name": "y", "state": "ok", "detail": ""}
        res = self.run_check(ssh(0, json.dumps({**REPORT, "points": [point, point]})))
        self.assertEqual(len(res), 3)

    def test_never_read_is_red(self):
        res = self.run_check(ssh(255, err="Connection timed out"))
        self.assertEqual(list(res), ["selfcheck/Client A/link"])
        self.assertEqual((res["selfcheck/Client A/link"].state, res["selfcheck/Client A/link"].value),
                         ("critical", "injoignable, jamais lu"))

    def test_silence_is_grey_then_orange_then_red(self):
        self.assertEqual(self.silence(5).state, "unknown")
        self.assertEqual(self.silence(30).state, "warning")
        self.assertEqual(self.silence(90).state, "critical")

    def test_thresholds_of_the_element(self):
        self.assertEqual(self.silence(90, orange_min=120, red_min=240).state, "unknown")

    def test_points_are_not_shown_without_a_report(self):
        self.run_check(ssh(0, json.dumps(REPORT)))
        self.assertEqual(list(self.run_check(ssh(255))), ["selfcheck/Client A/link"])

    def test_internet_cut_here_is_grey_whatever_the_silence(self):
        self.run_check(ssh(0, json.dumps(REPORT)))
        with later(100):
            link = self.run_check(ssh(255), cut=True)["selfcheck/Client A/link"]
        self.assertEqual((link.state, link.value), ("unknown", "non vérifiable : Internet coupé"))

    def test_unreadable_report_is_not_excused_by_an_internet_cut(self):
        link = self.silence(90, answer=ssh(0, "sudo: a password is required"))
        self.assertEqual((link.state, link.value[:14]), ("critical", "état illisible"))
        with later(100):
            link = self.run_check(ssh(0, "{}"), cut=True)["selfcheck/Client A/link"]
        self.assertEqual(link.state, "critical")

    def test_other_format_is_unreadable(self):
        link = self.run_check(ssh(0, json.dumps({**REPORT, "format": 2})))["selfcheck/Client A/link"]
        self.assertEqual(link.value, "état illisible, jamais lu")

    def test_last_reading_kept_across_a_restart(self):
        self.run_check(ssh(0, json.dumps(REPORT)))
        self.check = self.create()
        self.assertEqual(self.run_check(ssh(255))["selfcheck/Client A/link"].state, "unknown")


if __name__ == "__main__":
    unittest.main()
