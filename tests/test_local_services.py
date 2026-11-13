"""Local services: states seen by the "Local service" module."""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from statusdots.ports import ServiceManaged
import time

from statusdots.modules.local_service import routes
from statusdots.modules.local_service.service import LocalService, create, states
from statusdots.registry import Request

from .tools import CaseTrial, free_port


class Responds200(BaseHTTPRequestHandler):
    body = b""

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *_):
        pass


CONTRACT = {"state": "ready", "contract": 2, "service": "s", "busy": True, "activity": "lot 3/22", "remaining_work_s": 720,
            "idle": {"timeout_s": 3600, "remaining_s": None}}
# TRANSITION(english-v1): remove in wave 3 (contract version 1, French fields)
CONTRACT_V1 = {"etat": "pret", "contrat": 1, "service": "s", "occupe": True, "activite": "lot 3/22",
               "reste_travail_s": 720, "inactivite": {"delai_s": 3600, "restant_s": None}}


class States(CaseTrial):
    def service_responding(self, body=b""):
        handler = type("Reponse", (Responds200,), {"body": body})
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return self.service(health=f"http://127.0.0.1:{httpd.server_port}/api/health")

    def test_respects_port(self):
        self.assertIsInstance(self.service(), ServiceManaged)

    def test_contract_read(self):
        e = self.service_responding(json.dumps(CONTRACT).encode()).state()
        self.assertEqual((e["state"], e["busy"], e["activity"], e["remaining_work_s"]), ("ready", True, "lot 3/22", 720))
        self.assertEqual(e["idle"]["timeout_s"], 3600)

    def test_loading_seen_as_starting(self):
        e = self.service_responding(json.dumps({**CONTRACT, "state": "loading"}).encode()).state()
        self.assertEqual(e["state"], "starting")

    def test_contract_v1_still_read(self):
        # TRANSITION(english-v1): remove in wave 3
        e = self.service_responding(json.dumps(CONTRACT_V1).encode()).state()
        self.assertEqual((e["state"], e["busy"], e["activity"], e["remaining_work_s"]), ("ready", True, "lot 3/22", 720))
        self.assertEqual(e["idle"], {"timeout_s": 3600, "remaining_s": None})
        e = self.service_responding(json.dumps({**CONTRACT_V1, "etat": "chargement"}).encode()).state()
        self.assertEqual(e["state"], "starting")

    def test_service_no_contract_remaining_ready(self):
        for body in (b'{"ok": true}', b"<html>", b"[1, 2]", b""):
            e = self.service_responding(body).state()
            self.assertEqual((e["state"], e["busy"], e["activity"], e["idle"]), ("ready", None, "", None), body)

    def test_clean_stop_keeps_stopped_and_allows_of_rerun(self):
        s = self.launch_and_wait(0)
        self.assertEqual(s.state()["message"], "")
        self.assertIn(s.start()["state"], ("starting", "stopped"))

    def service(self, command=None, **others):
        url = f"http://127.0.0.1:{free_port()}/"
        p = {"id": "trial", "url": url, "command": command or [sys.executable, "-c", "pass"], **others}
        s = LocalService(p, self.folder)
        self.addCleanup(self.finish, s)
        return s

    @staticmethod
    def finish(s):
        if s.process and s.process.poll() is None:
            s.process.kill()
            s.process.wait(timeout=30)

    def launch_and_wait(self, code):
        s = self.service([sys.executable, "-c", f"print('fin du programme'); raise SystemExit({code})"])
        s.start()
        s.process.wait(timeout=30)
        return s

    def test_stopped_while_than_nothing_a_been_launched(self):
        self.assertEqual(self.service().state()["state"], "stopped")

    def test_ready_when_health_responds(self):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Responds200)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        s = self.service(health=f"http://127.0.0.1:{httpd.server_port}/api/health")
        self.assertEqual(s.state()["state"], "ready")

    def test_startup_while_than_process_responds_not(self):
        s = self.service([sys.executable, "-c", "import time; time.sleep(60)"])
        self.assertEqual(s.start()["state"], "starting")

    def test_halt_on_error_gives_log(self):
        e = self.launch_and_wait(3).state()
        self.assertEqual(e["state"], "error")
        self.assertIn("code 3", e["message"])
        self.assertIn("fin du programme", e["log"])

    def test_clean_stop_is_not_a_error(self):
        self.assertEqual(self.launch_and_wait(0).state()["state"], "stopped")

    def test_program_not_found_refused(self):
        with self.assertRaisesRegex(ValueError, "introuvable"):
            self.service(["program-that-does-not-exist-at-all"]).start()
        with self.assertRaisesRegex(ValueError, "PATH"):
            self.service(["program-that-does-not-exist-at-all"]).start()

    def test_missing_path_not_said_looked_up_in_the_path(self):
        # A folder renamed under a configured path: the message names the path, without « dans le PATH ».
        with self.assertRaises(ValueError) as e:
            self.service([str(self.folder / "renamed" / "python.exe")]).start()
        self.assertIn("introuvable", str(e.exception))
        self.assertNotIn("PATH", str(e.exception))

    def test_double_startup_refused(self):
        s = self.service([sys.executable, "-c", "import time; time.sleep(60)"])
        s.start()
        with self.assertRaisesRegex(ValueError, "déjà"):
            s.start()

    def test_creation_from_configuration(self):
        p = {"id": "a", "url": "http://127.0.0.1:1/", "command": ["x"]}
        self.assertEqual(list(create({"local_service": [p]}, self.folder)), ["a"])
        self.assertEqual(create({}, self.folder), {})

    def test_default_health_address(self):
        s = create({"local_service": [{"id": "a", "url": "http://127.0.0.1:4500/app/", "command": ["x"]}]}, self.folder)
        self.assertEqual(s["a"].p["health"], "http://127.0.0.1:4500/api/health")

    def test_old_table_still_read(self):
        # TRANSITION(english-v1): remove in wave 3 (old [[service_local]] table with French keys)
        old = {"id": "b", "nom": "B", "commande": ["x", "serve"], "dossier": "/tmp", "port": 4501,
               "url": "http://127.0.0.1:4501/"}
        s = create({"service_local": [old]}, self.folder)["b"]
        self.assertEqual(s.p, {"id": "b", "name": "B", "command": ["x", "serve"], "cwd": "/tmp", "port": 4501,
                               "url": "http://127.0.0.1:4501/", "health": "http://127.0.0.1:4501/api/sante"})
        explicit = create({"service_local": [{**old, "sante": "http://127.0.0.1:4501/health"}]}, self.folder)["b"]
        self.assertEqual(explicit.p["health"], "http://127.0.0.1:4501/health")

    def test_old_table_reaches_the_module(self):
        # TRANSITION(english-v1): remove in wave 3
        from statusdots.engine import Engine
        old = {"id": "b", "nom": "B", "commande": ["x"], "url": "http://127.0.0.1:4501/"}
        new = {"id": "c", "name": "C", "command": ["x"], "url": "http://127.0.0.1:4502/"}
        engine = Engine({"check": [], "service_local": [old], "local_service": [new]}, self.folder)
        self.assertIn(("GET", "/api/services"), {(r.method, r.path) for r in engine.registry.routes()})
        services = {r.path: r.function for r in engine.registry.routes() if r.method == "GET"}
        listed = services["/api/services"](Request("GET", "/api/services", {"state": ["0"]}, {}, None))
        self.assertEqual([x["id"] for x in listed], ["c", "b"])


class Speed(CaseTrial):
    """A stopped service must not keep the page waiting (Windows takes ~2 s to refuse a local connection)."""

    def service(self, ident, url):
        return LocalService({"id": ident, "url": url, "command": [sys.executable, "-c", "pass"]}, self.folder)

    def test_service_stopped_seen_fast(self):
        t = time.perf_counter()
        self.assertEqual(self.service("a", f"http://127.0.0.1:{free_port()}/").state()["state"], "stopped")
        self.assertLess(time.perf_counter() - t, 1)

    def test_states_in_parallel_in_order(self):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Responds200)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        items = [self.service("stopped1", f"http://127.0.0.1:{free_port()}/"),
                 self.service("ready", f"http://127.0.0.1:{httpd.server_port}/"),
                 self.service("stopped2", f"http://127.0.0.1:{free_port()}/")]
        t = time.perf_counter()
        self.assertEqual([(e["id"], e["state"]) for e in states(items)],
                         [("stopped1", "stopped"), ("ready", "ready"), ("stopped2", "stopped")])
        self.assertLess(time.perf_counter() - t, 1.5)

    def test_routes_items_only_and_a_service(self):
        services = {"a": self.service("a", f"http://127.0.0.1:{free_port()}/")}
        r = {(x.method, x.path): x.function for x in routes(services)}
        req = lambda path, params=None: Request("GET", path, params or {}, {}, None)
        self.assertEqual(r[("GET", "/api/services")](req("/api/services", {"state": ["0"]})),
                         [{"id": "a", "name": "a", "url": services["a"].p["url"]}])
        self.assertEqual(r[("GET", "/api/services/")](req("/api/services/a"))["state"], "stopped")
        self.assertEqual(r[("GET", "/api/services/")](req("/api/services/unknown"))[0], 404)
