"""PC subscribed to the event stream of the server: state received live, "remote" checks run again, no request between
two heartbeats, back to the heartbeat when the stream is cut."""
import io
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from statusdots.events import read_sse
from statusdots.modules.relay import remote
from statusdots.modules.relay.subscription import Subscription

from .tools import CaseTrial, result


class TestRead(unittest.TestCase):
    def test_read_sse(self):
        received = []
        raw = b'retry: 5000\n\nid: 1\nevent: state\ndata: {"global":"ok"}\n\n: ping\n\nevent: state\ndata: {"a":\ndata: 1}\n\n'
        self.assertEqual(read_sse(io.BytesIO(raw), lambda e, d: received.append((e, d))), 5)
        self.assertEqual(received, [("state", {"global": "ok"}), ("ping", None), ("state", {"a": 1})])


class TestSubscriptionReal(CaseTrial):
    """A real local service plays the server; the subscription must receive its state then its changes."""

    def test_state_received_then_changes(self):
        self.check.results = [result("ok")]
        server = self.engine(self.simple_check())
        server._execute(0)
        port = self.serve(server)
        received = threading.Event()
        a = Subscription(f"http://127.0.0.1:{port}", lambda: "token", received.set)
        a.start()
        self.addCleanup(a.stop)
        self.assertTrue(received.wait(5))
        self.assertTrue(a.fresh())
        self.assertEqual(a.state["global"], "ok")
        received.clear()
        self.check.results = [result("critical")]
        server._execute(0)
        self.assertTrue(received.wait(5))
        self.assertEqual(a.state["global"], "critical")

    def test_server_unreachable(self):
        a = Subscription("http://127.0.0.1:1", lambda: None, lambda: None)
        with mock.patch.object(a.halt, "wait", side_effect=lambda _t: a.halt.set()):
            a._loop()
        self.assertFalse(a.fresh())
        self.assertIn("Error", a.error)


class TestRemote(unittest.TestCase):
    P = {"url": "http://192.0.2.1:8300", "token": "env:TRIAL_TOKEN", "interval": 120}
    STATE = {"host": "server", "global": "ok", "updated": "x",
            "groups": [{"name": "Proxmox", "checks": [{"key": "pve/cpu", "title": "CPU", "state": "ok", "value": "3 %"}]}]}

    def ctx(self, subscription=None):
        engine = SimpleNamespace(summary_local=lambda: {}, subscriptions_server={})
        if subscription:
            engine.subscriptions_server["http://192.0.2.1:8300"] = subscription
        return SimpleNamespace(engine=engine, secrets=SimpleNamespace(read=lambda *_: "token"))

    def test_fresh_stream_no_request_before_heartbeat(self):
        ab = SimpleNamespace(fresh=lambda: True, state=self.STATE, connected=True, error=None)
        ctx = self.ctx(ab)
        with mock.patch.object(remote, "json_api", return_value=self.STATE) as api:
            remote.check(self.P, ctx)          # first run: heartbeat due
            self.assertEqual(api.call_count, 1)
            res = remote.check(self.P, ctx)    # run again by the stream: nothing to send
            self.assertEqual(api.call_count, 1)
            self.assertIn("en direct", res[0].detail)
            self.assertEqual([r.key for r in res], ["remote/server", "remote/pve/cpu"])
            ctx.engine.heartbeats_sent[self.P["url"]] = time.time() - 200
            remote.check(self.P, ctx)          # interval over: heartbeat
            self.assertEqual(api.call_count, 2)

    def test_cut_stream_heartbeat_on_each_pass(self):
        ab = SimpleNamespace(fresh=lambda: False, state=None, connected=False, error="unreachable")
        ctx = self.ctx(ab)
        with mock.patch.object(remote, "json_api", return_value=self.STATE) as api:
            ctx.engine.heartbeats_sent = {self.P["url"]: time.time()}
            res = remote.check(self.P, ctx)
            self.assertEqual(api.call_count, 1)
            self.assertIn("flux du serveur coupé", res[0].detail)


if __name__ == "__main__":
    unittest.main()
