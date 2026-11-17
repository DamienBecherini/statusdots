"""POST without Origin header (a program, not a browser): accepted from this machine or with the shared token;
the PC sends this token when it relays a rerun or an action to the server."""
import unittest
from unittest import mock

from statusdots import server
from statusdots.modules.relay import stations

from .tools import CaseTrial, call

TOKEN = "j" * 32


class TestRule(unittest.TestCase):
    def allowed(self, address, authorization=""):
        return server.write_no_origin_allowed(address, authorization, lambda: TOKEN)

    def test_this_machine_without_token(self):
        for a in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
            self.assertTrue(self.allowed(a), a)

    def test_network_without_token_refused(self):
        self.assertFalse(self.allowed("203.0.113.25"))
        self.assertFalse(self.allowed("203.0.113.25", "Bearer "))
        self.assertFalse(self.allowed("203.0.113.25", "Bearer mauvais"))

    def test_network_with_token(self):
        self.assertTrue(self.allowed("203.0.113.25", f"Bearer {TOKEN}"))
        self.assertTrue(self.allowed("203.0.113.25", f"bearer {TOKEN}"))

    def test_service_token_missing(self):
        self.assertFalse(server.write_no_origin_allowed("203.0.113.25", f"Bearer {TOKEN}", lambda: None))

    def test_token_read_only_when_needed(self):
        read = mock.Mock(return_value=TOKEN)
        server.write_no_origin_allowed("127.0.0.1", "", read)
        server.write_no_origin_allowed("203.0.113.25", "", read)
        read.assert_not_called()


class TestServerSeenFromTheNetwork(CaseTrial):
    """The service listens on 127.0.0.1 during the tests: it is made to believe that the request comes from the network."""

    def setUp(self):
        super().setUp()
        self.m = self.engine(self.simple_check())
        self.m.service = {"token": "env:TRIAL_SUPERVISION_TOKEN"}
        self.port = self.serve(self.m)
        p = mock.patch.dict("os.environ", {"TRIAL_SUPERVISION_TOKEN": TOKEN})
        p.start()
        self.addCleanup(p.stop)
        network = mock.patch.object(server, "write_no_origin_allowed",
                                   side_effect=lambda _a, aut, j: real_server("203.0.113.25", aut, j))
        network.start()
        self.addCleanup(network.stop)

    def test_run_again_without_token_refused(self):
        self.assertEqual(call(self.port, "POST", "/api/rerun", {})[0], 403)
        self.assertEqual(call(self.port, "POST", "/api/action", {"task": "x"})[0], 403)

    def test_run_again_with_token_accepted(self):
        code, _ = call(self.port, "POST", "/api/rerun", {}, {"Authorization": f"Bearer {TOKEN}"})
        self.assertEqual(code, 202)

    def test_reading_requires_sign_in(self):
        # [auth] section: without session nor token, a browser of the network no longer reads the state (see test_authentication).
        self.assertEqual(call(self.port, "GET", "/api/state")[0], 401)
        self.assertEqual(call(self.port, "GET", "/api/state", headers={"Authorization": f"Bearer {TOKEN}"})[0], 200)


real_server = server.write_no_origin_allowed


class TestPCSendsToken(unittest.TestCase):
    def test_run_again_and_action_relayed(self):
        remote = {"url": "http://203.0.113.198:8300", "token": "env:TRIAL_SUPERVISION_TOKEN"}
        with mock.patch.dict("os.environ", {"TRIAL_SUPERVISION_TOKEN": TOKEN}), \
                mock.patch.object(stations, "json_api") as api, mock.patch.object(stations.time, "sleep"):
            stations.rerun_servers(mock.Mock(), [remote])
            self.assertEqual(api.call_args.args[1], {"Authorization": f"Bearer {TOKEN}"})
            engine = mock.MagicMock()
            engine.results = {"r": {"source": 0, "data": {"action_server": {"task": "T"}}}}
            engine.checks = [remote]
            stations.relay_action(engine, "T")
            self.assertEqual(api.call_args.args[1], {"Authorization": f"Bearer {TOKEN}"})


if __name__ == "__main__":
    unittest.main()
