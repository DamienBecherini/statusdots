"""Engine: states, staleness, unavailable sources, changes, persistence, summary sent to the server."""
import json

from statusdots.model import Unavailable, worst, by_thresholds
from statusdots.modules.relay.stations import Stations

from .tools import CaseTrial, result


class Rules(CaseTrial):
    def test_worst_state_wins(self):
        self.assertEqual(worst(["ok", "unknown"]), "unknown")
        self.assertEqual(worst(["warning", "critical", "ok"]), "critical")
        self.assertEqual(worst([]), "unknown")

    def test_thresholds(self):
        self.assertEqual(by_thresholds(1, 2, 3), "ok")
        self.assertEqual(by_thresholds(2, 2, 3), "warning")
        self.assertEqual(by_thresholds(3, 2, 3), "critical")
        self.assertEqual(by_thresholds(99, None, None), "ok")


class Execution(CaseTrial):
    def test_result_placed_in_its_group(self):
        self.check.results = [result("warning")]
        m = self.engine(self.simple_check())
        m._execute(0)
        e = m.state()
        self.assertEqual(e["global"], "warning")
        self.assertEqual([g["name"] for g in e["groups"]], ["Groupe"])
        self.assertEqual(e["groups"][0]["checks"][0]["key"], "essai/un")

    def test_group_order_from_the_configuration(self):
        self.check.results = [result()]
        self.other_check.results = [result(key="autre/un")]
        m = self.engine(self.simple_check(group="B"), {"type": "other", "group": "A", "interval": 10},
                        service={"groups": ["A", "B"]})
        m._execute(0)
        m._execute(1)
        self.assertEqual([g["name"] for g in m.state()["groups"]], ["A", "B"])

    def test_inactive_check_neither_run_nor_shown(self):
        m = self.engine(self.simple_check(active=False))
        self.assertEqual(m.checks, [])

    def test_dataset_too_old_turns_unknown(self):
        self.check.results = [result("ok")]
        m = self.engine(self.simple_check())  # default maximum age: 3 × 10 + 120 s
        m._execute(0)
        m.results["essai/un"]["measured"] -= 151
        c = m.state()["groups"][0]["checks"][0]
        self.assertEqual(c["state"], "unknown")
        self.assertTrue(c["stale"])
        self.assertIn("périmée", c["value"])

    def test_max_age_from_the_configuration(self):
        self.check.results = [result("ok")]
        m = self.engine(self.simple_check(max_age=1000))
        m._execute(0)
        m.results["essai/un"]["measured"] -= 500
        self.assertEqual(m.state()["groups"][0]["checks"][0]["state"], "ok")

    def test_source_unavailable_keeps_last_values(self):
        self.check.results = [result("ok", value="before")]
        m = self.engine(self.simple_check())
        m._execute(0)
        self.check.error = Unavailable("source coupée")
        m._execute(0)
        c = m.state()["groups"][0]["checks"][0]
        self.assertEqual((c["state"], c["value"], c["note"]), ("ok", "before", "source coupée"))

    def test_first_measure_unavailable_gives_unknown(self):
        self.check.error = Unavailable("source coupée")
        m = self.engine(self.simple_check())
        m._execute(0)
        self.assertEqual(m.state()["global"], "unknown")

    def test_broken_check_does_not_stop_the_engine(self):
        self.check.error = RuntimeError("bug")
        m = self.engine(self.simple_check())
        m._execute(0)
        c = m.state()["groups"][0]["checks"][0]
        self.assertEqual(c["state"], "unknown")
        self.assertIn("bug", c["value"])
        self.assertNotIn(0, m.running)


class Changes(CaseTrial):
    def setUp(self):
        super().setUp()
        self.m = self.engine(self.simple_check())
        self.received = []
        self.m.listeners.append(lambda key, old, e: self.received.append((key, old, e["state"])))

    def measure(self, state):
        self.check.results = [result(state)]
        self.m._execute(0)
        self.m._detect_changes()

    def test_listener_called_once_per_change(self):
        self.measure("ok")
        self.measure("ok")
        self.measure("critical")
        self.measure("critical")
        self.assertEqual(self.received, [("essai/un", None, "ok"), ("essai/un", "ok", "critical")])

    def test_history_from_newest_to_oldest(self):
        self.measure("ok")
        self.measure("critical")
        h = self.m.history("essai/un")
        self.assertEqual([(x["from"], x["to"]) for x in h], [("ok", "critical"), (None, "ok")])
        self.assertEqual(self.m.history("autre/cle"), [])

    def test_broken_listener_does_not_block_the_next(self):
        def broken(*_):
            raise RuntimeError("bug")
        self.m.listeners.insert(0, broken)
        self.measure("ok")
        self.assertEqual(len(self.received), 1)


class Persistence(CaseTrial):
    def test_results_read_again_at_start(self):
        self.check.results = [result("warning")]
        c = self.simple_check()
        self.engine(c)._execute(0)
        self.assertEqual(self.engine(c).state()["global"], "warning")

    def test_configuration_changed_discards_previous_results(self):
        self.check.results = [result("warning")]
        self.engine(self.simple_check())._execute(0)
        m = self.engine({"type": "other", "group": "A", "interval": 10})
        self.assertEqual(m.results, {})


class Relay(CaseTrial):
    def test_summary_without_silent_checks(self):
        self.check.results = [result("critical", detail="x" * 2000)]
        self.other_check.results = [result("critical", key="autre/un")]
        m = self.engine(self.simple_check(), {"type": "other", "group": "A", "interval": 10, "alert": False})
        m._execute(0)
        m._execute(1)
        r = m.summary_local()
        self.assertEqual((r["global"], r["count"]), ("critical", 1))
        self.assertEqual(r["problems"][0]["title"], "Un")
        self.assertEqual(len(r["problems"][0]["detail"]), 1200)

    def test_heartbeat_saved_and_check_run_again(self):
        m = self.engine(self.simple_check(type="other"))
        m.upcoming[0] = 9e12
        m.checks[0]["type"] = "heartbeat"
        stations = Stations(m)
        stations.receive("station", {"global": "ok"})
        self.assertEqual(stations.heartbeats["station"]["summary"], {"global": "ok"})
        self.assertEqual(Stations(m).heartbeats["station"]["summary"], {"global": "ok"})
        self.assertEqual(m.upcoming[0], 0.0)
        reread = json.loads((self.folder / "heartbeats.json").read_text(encoding="utf-8"))
        self.assertIn("station", reread)
