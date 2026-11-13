"""Flux d'événements (SSE) : envoi seulement quand le contenu change, ping, sujets, et vrai HTTP (état poussé
après une mesure, réglages d'un onglet poussés aux autres)."""
import http.client
import json
import threading
import time
import unittest

from statusdots.events import EventBus, broadcast

from .tools import CaseTrial, call, result


class Collector:
    def __init__(self):
        self.texts = []
        self.cond = threading.Condition()

    def __call__(self, text):
        with self.cond:
            self.texts.append(text)
            self.cond.notify_all()

    def wait(self, n, delay=3):
        with self.cond:
            self.cond.wait_for(lambda: len(self.texts) >= n, delay)
            return list(self.texts)


class TestBroadcast(unittest.TestCase):
    def setUp(self):
        self.content = {"a": 1, "updated": 0}
        self.events = EventBus()
        self.events.topic("state", lambda: dict(self.content), ignore=("updated",))
        self.events.topic("other", lambda: {"x": 1})
        self.halt = threading.Event()
        self.received = Collector()
        threading.Thread(target=broadcast, args=(self.events, ["state", "other"], self.received, self.halt, 0.3),
                         daemon=True).start()
        self.addCleanup(self.halt.set)

    def test_state_complete_then_changes_only(self):
        t = self.received.wait(2)
        self.assertEqual(t[0], "retry: 5000\n\n")
        self.assertIn("id: 1\nevent: state\ndata: {\"a\":1,\"updated\":0}", t[1])
        self.assertIn("event: other", t[1])
        self.content["updated"] = 99              # champ ignoré : pas un changement
        self.events.signal("state")
        self.content["a"] = 2
        time.sleep(0.05)
        self.events.signal("state")
        t = self.received.wait(3)
        sends = [x for x in t[2:] if x.startswith("id:")]
        self.assertTrue(sends and "event: state" in sends[0] and '"a":2' in sends[0])
        self.assertNotIn("event: other", "".join(sends))

    def test_ping_after_silence(self):
        t = self.received.wait(3)
        self.assertEqual(t[2], ": ping\n\n")

    def test_change_no_signal_left_at_wake(self):
        self.received.wait(2)
        self.content["a"] = 5                 # ex. pastille devenue grise en vieillissant
        t = self.received.wait(4, 2)
        self.assertTrue(any('"a":5' in x for x in t))


class TestLimit(unittest.TestCase):
    def test_subscribers_limits(self):
        f = EventBus()
        for _ in range(20):
            self.assertTrue(f.enter())
        self.assertFalse(f.enter())
        f.exit()
        self.assertTrue(f.enter())


def read_messages(response, n, delay=5):
    """Lit n messages SSE nommés (en ignorant pings et retry) ; -> [(evenement, donnees)]."""
    end, messages, ev = time.time() + delay, [], {}
    while len(messages) < n and time.time() < end:
        row = response.fp.readline().decode("utf-8").rstrip("\n")
        if row.startswith("event: "):
            ev["e"] = row[7:]
        elif row.startswith("data: "):
            ev["d"] = json.loads(row[6:])
        elif row == "" and ev:
            messages.append((ev["e"], ev["d"]))
            ev = {}
    return messages


class TestHttp(CaseTrial):
    def setUp(self):
        super().setUp()
        self.check.results = [result("ok")]
        self.m = self.engine(self.simple_check())
        self.m._execute(0)
        self.port = self.serve(self.m, tab={"background": "none", "images_folder": str(self.folder / "images")})

    def open(self, topics):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", f"/api/events?topics={topics}")
        r = c.getresponse()
        self.addCleanup(c.close)
        return r

    def test_state_pushed_after_a_measure(self):
        r = self.open("state")
        self.assertEqual((r.status, r.getheader("Content-Type")), (200, "text/event-stream; charset=utf-8"))
        ((e, d),) = read_messages(r, 1)
        self.assertEqual((e, d["global"]), ("state", "ok"))
        self.check.results = [result("critical")]
        self.m._execute(0)                   # signale « etat »
        ((e, d),) = read_messages(r, 1)
        self.assertEqual((e, d["global"]), ("state", "critical"))

    def test_settings_a_tab_pushed_to_others(self):
        r = self.open("tab")
        ((_, d),) = read_messages(r, 1)
        d["settings"]["css"] = ".x { color: red }"
        self.assertEqual(call(self.port, "POST", "/api/tab/settings", d["settings"])[0], 200)
        ((e, d),) = read_messages(r, 1)
        self.assertEqual((e, d["settings"]["css"]), ("tab", ".x { color: red }"))

    def test_topic_unknown(self):
        self.assertEqual(call(self.port, "GET", "/api/events?topics=unknown")[0], 400)

    def test_subscriber_left_frees_its_spot(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", "/api/events?topics=state")
        read_messages(c.getresponse(), 1)
        self.assertEqual(self.m.events.subscribers, 1)
        c.close()
        # Les écritures suivantes échouent (la première peut encore passer dans le tampon) : la boucle se termine.
        end = time.time() + 5
        states = ["warning", "critical"]
        while self.m.events.subscribers and time.time() < end:
            self.check.results = [result(states[0])]
            states.reverse()
            self.m._execute(0)
            time.sleep(0.1)
        self.assertEqual(self.m.events.subscribers, 0)


class TestServerNoTab(CaseTrial):
    def test_flow_of_state_on_service_of_server(self):
        m = self.engine(self.simple_check())
        port = self.serve(m)
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("GET", "/api/events")
        r = c.getresponse()
        ((e, _),) = read_messages(r, 1)
        c.close()
        self.assertEqual(e, "state")
        self.assertEqual(call(port, "GET", "/api/events?topics=tab")[0], 400)


if __name__ == "__main__":
    unittest.main()
