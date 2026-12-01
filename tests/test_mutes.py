"""Muted dots (mutes.py): states of the groups, alerts, lifting, API, relay to the server, command line."""
import io
import json
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, timedelta
from unittest import mock

from statusdots import cli
from statusdots.alerts import Alerts
from statusdots.modules.relay import stations
from statusdots.mutes import Mutes

from .tools import CaseTrial, call, result

CONF = {"smtp": "smtp.exemple", "user": "moi@exemple", "recipients": ["toi@exemple"], "timeout_s": 3600}


class Store(CaseTrial):
    def test_kept_in_the_file(self):
        Mutes(self.folder / "mutes.json").set("http/site.fr", "en attente")
        m = Mutes(self.folder / "mutes.json").get("http/site.fr")
        self.assertEqual(m["reason"], "en attente")
        self.assertTrue(m["lift_on_ok"])

    def test_pattern_does_not_lift_on_ok_by_default(self):
        self.assertFalse(Mutes(self.folder / "mutes.json").set("Sites web/*")["lift_on_ok"])

    def test_change_keeps_the_start(self):
        s = Mutes(self.folder / "mutes.json")
        first = s.set("a/b")
        self.assertEqual(s.set("a/b", "autre raison")["since"], first["since"])
        self.assertEqual(len(s.list()), 1)

    def test_match_by_key_or_group_and_title(self):
        s = Mutes(self.folder / "mutes.json")
        s.set("Sites web/*")
        self.assertIsNotNone(s.match("http/x.fr", "Sites web", "x.fr"))
        self.assertIsNone(s.match("http/x.fr", "Serveur", "x.fr"))

    def test_invalid_date_refused(self):
        with self.assertRaises(ValueError):
            Mutes(self.folder / "mutes.json").set("a/b", until="15/12")

    def test_expire_after_the_last_day(self):
        s = Mutes(self.folder / "mutes.json")
        s.set("a/b", until=date.today().isoformat())
        self.assertEqual(s.expire(), [])
        self.assertEqual(len(s.expire(date.today() + timedelta(days=1))), 1)
        self.assertEqual(s.list(), [])


class Engine(CaseTrial):
    def prepare(self, *states):
        self.check.results = [result(s, key=f"http/{i}", title=f"site{i}.fr") for i, s in enumerate(states)]
        self.m = self.engine(self.simple_check())
        self.m._execute(0)
        self.m._detect_changes()

    def test_muted_dot_keeps_its_color_but_does_not_count(self):
        self.prepare("critical", "ok")
        self.m.mute("http/0", "en attente du propriétaire")
        e = self.m.state()
        c = e["groups"][0]["checks"][0]
        self.assertEqual(c["state"], "critical")
        self.assertEqual(c["muted"]["reason"], "en attente du propriétaire")
        self.assertEqual(e["groups"][0]["state"], "ok")
        self.assertEqual(e["global"], "ok")
        self.assertEqual((e["muted"], e["groups"][0]["muted"]), (1, 1))

    def test_group_with_only_muted_dots_is_green(self):
        self.prepare("critical")
        self.m.mute("http/0")
        self.assertEqual(self.m.state()["global"], "ok")

    def test_other_dots_still_count(self):
        self.prepare("critical", "warning")
        self.m.mute("http/0")
        self.assertEqual(self.m.state()["global"], "warning")

    def test_muted_dot_not_sent_to_the_server(self):
        self.prepare("critical", "ok")
        self.m.mute("http/0")
        summary = self.m.summary_local()
        self.assertEqual((summary["global"], summary["problems"]), ("ok", []))

    def test_muted_dot_sends_no_email(self):
        self.check.results = [result("ok", key="http/0")]
        self.m = self.engine(self.simple_check())
        a = Alerts(CONF, self.m)
        self.m.listeners.append(a.listener)
        self.m._execute(0)
        self.m._detect_changes()
        self.m.mute("http/0", lift_on_ok=False)
        self.check.results = [result("critical", key="http/0")]
        self.m._execute(0)
        self.m._detect_changes()
        self.assertEqual(a.waiting, [])

    def test_lifted_when_the_dot_turns_green_again(self):
        self.prepare("critical")
        self.m.mute("http/0")
        self.check.results = [result("ok", key="http/0", title="site0.fr")]
        self.m._execute(0)
        self.m._detect_changes()
        self.assertEqual(self.m.mutes.list(), [])
        self.assertNotIn("muted", self.m.state()["groups"][0]["checks"][0])
        texts = [e["value"] for e in self.m.history("http/0")]
        self.assertIn("sourdine levée : retour au vert", texts)
        self.assertIn("mis en sourdine", texts)

    def test_muted_while_green_stays_until_a_problem_is_over(self):
        self.prepare("ok")
        self.m.mute("http/0")
        self.m._detect_changes()
        self.assertEqual(len(self.m.mutes.list()), 1)

    def test_pattern_by_group(self):
        self.prepare("critical", "warning")
        self.m.mute("Groupe/*")
        self.assertEqual(self.m.state()["muted"], 2)

    def test_unmute(self):
        self.prepare("critical")
        self.m.mute("http/0")
        self.assertIsNotNone(self.m.unmute("http/0"))
        self.assertIsNone(self.m.unmute("http/0"))
        self.assertEqual(self.m.state()["global"], "critical")

    def test_expired_mute_removed_by_the_loop(self):
        self.prepare("critical")
        self.m.mutes.set("http/0", until=(date.today() - timedelta(days=1)).isoformat())
        self.m._detect_changes()
        self.assertEqual(self.m.mutes.list(), [])


class Relay(CaseTrial):
    """PC side: dots relayed from the server, with the mute set over there."""

    def prepare(self, muted=None):
        self.check.results = [result("ok", key="remote/server", title="Serveur de supervision"),
                              result("critical", key="remote/http/0", title="site0.fr", group="Sites web",
                                     data={"muted_remote": muted})]
        self.m = self.engine({"type": "remote", "group": "Serveur", "interval": 10, "url": "http://serveur:8300"})
        self.check_types()
        self.m._execute(0)

    def check_types(self):
        self.m.registry.types["remote"] = self.check

    def test_mute_of_the_server_counts_here(self):
        self.prepare({"pattern": "http/0", "reason": "attente", "since": "2026-12-01T09:00:00+00:00"})
        e = self.m.state()
        self.assertEqual(e["global"], "ok")
        c = next(c for g in e["groups"] for c in g["checks"] if c["key"] == "remote/http/0")
        self.assertTrue(c["muted"]["remote"])
        self.assertEqual(self.m.mutes_list()[0]["pattern"], "http/0")

    def test_mute_forwarded_to_the_server(self):
        self.prepare()
        with mock.patch.object(stations, "json_api", return_value={"pattern": "http/0"}) as api:
            answer = stations.relay_mute(self.m, "set", {"pattern": "remote/http/0", "reason": "x"})
        self.assertTrue(answer["remote"])
        self.assertEqual(api.call_args.args[0], "http://serveur:8300/api/mutes")
        self.assertEqual(api.call_args.kwargs["body"]["pattern"], "http/0")

    def test_unmute_forwarded_with_the_pattern_of_the_server(self):
        self.prepare({"pattern": "http/0"})
        with mock.patch.object(stations, "json_api", return_value={"pattern": "http/0"}) as api:
            stations.relay_mute(self.m, "remove", {"pattern": "http/0"})
        self.assertEqual(api.call_args.args[0], "http://serveur:8300/api/mutes/remove")

    def test_change_of_a_mute_of_the_server_forwarded(self):
        self.prepare({"pattern": "http/0"})
        with mock.patch.object(stations, "json_api", return_value={"pattern": "http/0"}) as api:
            stations.relay_mute(self.m, "set", {"pattern": "http/0", "reason": "nouvelle raison"})
        self.assertEqual(api.call_args.args[0], "http://serveur:8300/api/mutes")
        self.assertEqual(api.call_args.kwargs["body"]["reason"], "nouvelle raison")

    def test_local_dot_not_forwarded(self):
        self.prepare()
        self.assertIsNone(stations.relay_mute(self.m, "set", {"pattern": "remote/server"}))


class Api(CaseTrial):
    def setUp(self):
        super().setUp()
        self.check.results = [result("critical", key="http/cool-planet.earth", title="cool-planet.earth"),
                              result("ok", key="http/amr.earth", title="amr.earth")]
        self.m = self.engine(self.simple_check())
        self.m._execute(0)
        self.port = self.serve(self.m)

    def test_mute_then_unmute(self):
        code, m = call(self.port, "POST", "/api/mutes", {"pattern": "http/cool-planet.earth", "reason": "attente"})
        self.assertEqual((code, m["reason"]), (200, "attente"))
        self.assertEqual(call(self.port, "GET", "/api/mutes")[1][0]["pattern"], "http/cool-planet.earth")
        self.assertEqual(call(self.port, "GET", "/api/state")[1]["global"], "ok")
        self.assertEqual(call(self.port, "POST", "/api/mutes/remove", {"pattern": "http/cool-planet.earth"})[0], 200)
        self.assertEqual(call(self.port, "POST", "/api/mutes/remove", {"pattern": "http/cool-planet.earth"})[0], 404)

    def test_invalid_refused(self):
        self.assertEqual(call(self.port, "POST", "/api/mutes", {"pattern": ""})[0], 400)
        self.assertEqual(call(self.port, "POST", "/api/mutes", {"pattern": "a", "until": "demain"})[0], 400)

    def test_write_from_another_site_refused(self):
        code, _ = call(self.port, "POST", "/api/mutes", {"pattern": "http/amr.earth"},
                       {"Origin": "https://ailleurs.example"})
        self.assertEqual(code, 403)
        self.assertEqual(self.m.mutes.list(), [])

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["--url", f"http://127.0.0.1:{self.port}", *args])
        return code, out.getvalue(), err.getvalue()

    def test_cli_mute_by_part_of_the_name(self):
        code, out, _ = self.run_cli("mute", "cool-planet", "--reason", "en attente du propriétaire")
        self.assertEqual(code, 0)
        self.assertIn("Sourdine posée : Groupe / cool-planet.earth", out)
        self.assertEqual(self.m.mutes.list()[0]["pattern"], "http/cool-planet.earth")
        code, out, _ = self.run_cli("state")
        self.assertIn("en sourdine depuis le", out)
        code, out, _ = self.run_cli("unmute", "cool-planet")
        self.assertEqual(code, 0)
        self.assertEqual(self.m.mutes.list(), [])

    def test_cli_ambiguous_name_does_nothing(self):
        code, _, err = self.run_cli("mute", ".earth")
        self.assertEqual(code, 1)
        self.assertIn("désigne 2 pastilles", err)
        self.assertEqual(self.m.mutes.list(), [])

    def test_cli_json(self):
        self.run_cli("mute", "Groupe/*", "--until", "2099-01-01")
        code, out, _ = self.run_cli("mutes", "--json")
        self.assertEqual(json.loads(out)[0]["until"], "2099-01-01")

    def test_cli_unreachable_service(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["--url", "http://127.0.0.1:1", "mutes"])
        self.assertEqual(code, 1)
        self.assertIn("injoignable", err.getvalue())
