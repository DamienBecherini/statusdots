"""E-mail alerts: when they are sent, and what leaves (the SMTP sending itself is replaced)."""
from unittest import mock

from statusdots.alerts import Alerts

from .tools import CaseTrial, result

CONF = {"smtp": "smtp.exemple", "user": "moi@exemple", "recipients": ["toi@exemple"], "timeout_s": 3600}


class Trigger(CaseTrial):
    def prepare(self, **options):
        self.m = self.engine(self.simple_check(**options))
        self.a = Alerts(CONF, self.m)
        self.m.listeners.append(self.a.listener)
        self.addCleanup(lambda: self.a.timer and self.a.timer.cancel())

    def measure(self, state):
        self.check.results = [result(state, group="Groupe")]
        self.m._execute(0)
        self.m._detect_changes()

    def send(self):
        if self.a.timer:
            self.a.timer.cancel()
        with mock.patch.object(self.a, "_smtp") as smtp:
            self.a.send()
        return smtp

    def test_first_measure_sends_nothing(self):
        self.prepare()
        self.measure("critical")
        self.assertEqual(self.a.waiting, [])

    def test_turning_red_sends_an_email(self):
        self.prepare()
        self.measure("ok")
        self.measure("critical")
        topic, text = self.send().call_args.args
        self.assertTrue(topic.startswith("[Supervision] 🔴 Groupe : Un"))
        self.assertIn("État global : critical.", text)

    def test_orange_sends_nothing_by_default(self):
        self.prepare()
        self.measure("ok")
        self.measure("warning")
        self.assertEqual(self.a.waiting, [])

    def test_check_alert_setting_overrides_states(self):
        self.prepare(alert_on=["warning", "critical"])
        self.measure("ok")
        self.measure("warning")
        self.assertEqual(len(self.a.waiting), 1)

    def test_check_without_alert_sends_nothing(self):
        self.prepare(alert=False)
        self.measure("ok")
        self.measure("critical")
        self.assertEqual(self.a.waiting, [])

    def test_outage_over_before_sending_fits_in_one_email(self):
        self.prepare()
        self.measure("ok")
        self.measure("critical")
        self.measure("ok")
        topic, _ = self.send().call_args.args
        self.assertIn("rétabli", topic)

    def test_recovery_email_disabled_by_the_check(self):
        self.prepare(recovery=False)
        self.measure("ok")
        self.measure("critical")
        self.send()
        self.measure("ok")
        self.assertEqual(self.a.waiting, [])

    def sites(self, state, value, count=3):
        self.check.results = [result(state, key=f"s/{i}", title=f"site{i}", value=value, group="Sites",
                                            detail=f"site{i}.fr : la box répond à sa place") for i in range(count)]
        self.m._execute(0)
        self.m._detect_changes()

    def test_shared_outage_of_several_sites_in_one_email(self):
        self.prepare()
        self.sites("ok", "répond")
        self.sites("critical", "bloqué par la box")
        topic, text = self.send().call_args.args
        self.assertIn("Sites : 3 éléments — bloqué par la box", topic)
        self.assertNotIn("(+", topic)
        self.assertEqual(text.count("🔴"), 1)
        self.assertIn("site0, site1, site2", text)
        self.assertEqual(text.count("la box répond à sa place"), 1)

    def test_shared_recovery_in_one_email(self):
        self.prepare()
        self.sites("ok", "répond")
        self.sites("critical", "outage")
        self.send()
        self.check.results = [result("ok", key=f"s/{i}", title=f"site{i}", value=f"répond en {i} ms", group="Sites") for i in range(3)]
        self.m._execute(0)
        self.m._detect_changes()
        _, text = self.send().call_args.args
        self.assertIn("Sites : 3 éléments rétablis", text)
        self.assertEqual(text.count("🟢"), 1)

    def test_shared_outage_over_in_one_email(self):
        self.prepare()
        self.sites("ok", "répond")
        self.sites("critical", "bloqué par la box")
        self.sites("ok", "répond")
        _, text = self.send().call_args.args
        self.assertEqual(text.count("🔴→🟢"), 1)
        self.assertIn("bloqué par la box du", text)
        self.assertIn("3 éléments rétablis", text)

    def test_different_values_keep_their_own_line(self):
        self.prepare()
        self.sites("ok", "répond", 2)
        self.check.results = [result("critical", key="s/0", title="site0", value="HTTP 500", group="Sites"),
                                   result("critical", key="s/1", title="site1", value="HTTP 404", group="Sites")]
        self.m._execute(0)
        self.m._detect_changes()
        topic, text = self.send().call_args.args
        self.assertIn("(+1)", topic)
        self.assertEqual(text.count("🔴"), 2)

    def test_failed_send_keeps_the_alert_on_disk(self):
        self.prepare()
        self.measure("ok")
        self.measure("critical")
        self.a.timer.cancel()
        with mock.patch.object(self.a, "_smtp", side_effect=OSError("coupé")):
            self.a.send()
        self.assertEqual(len(self.a.waiting), 1)
        self.assertTrue((self.folder / "alerts-waiting.json").exists())
        self.assertEqual(len(Alerts(CONF, self.m).waiting), 1)
