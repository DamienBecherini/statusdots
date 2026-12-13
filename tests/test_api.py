"""API of the web service, in real HTTP: routes, security, PC (new tab page) and server modes.

Reference for the split into modules: these responses must not change.
"""
from unittest import mock

from statusdots import server
from statusdots.modules import connection, relay, local_service, tasks
from statusdots.modules.connection.service import Connection
from statusdots.modules.tasks.service import Tasks
from statusdots.modules.relay.stations import Stations
from statusdots.preferences import Preferences

from .tools import CaseTrial, call, result


class ModePC(CaseTrial):
    def setUp(self):
        super().setUp()
        self.check.results = [result("warning")]
        self.m = self.engine(self.simple_check())
        self.m._execute(0)
        tab = {"background": "none", "images_folder": str(self.folder / "images")}
        self.prefs = Preferences(self.folder / "preferences.json")
        self.routes.extend(local_service.routes({}) + tasks.routes(Tasks(self.folder / "tasks.json")) + connection.routes(Connection()))
        self.port = self.serve(self.m, prefs=self.prefs, tab=tab)

    def get(self, path, **k):
        return call(self.port, "GET", path, **k)

    def post(self, path, body=None, **k):
        return call(self.port, "POST", path, body if body is not None else {}, **k)

    def test_pages_and_files(self):
        for path in ("/", "/index.html", "/tab", "/static/tab.js", "/static/style.css", "/static/vendor/feather.min.js"):
            self.assertEqual(self.get(path)[0], 200, path)

    def test_no_escape_from_the_web_folder(self):
        for path in ("/static/../server.py", "/static/..%2Fserveur.py", "/unknown"):
            self.assertEqual(self.get(path)[0], 404, path)

    def test_state(self):
        code, e = self.get("/api/state")
        self.assertEqual(code, 200)
        self.assertLessEqual({"global", "host", "updated", "groups", "page"}, set(e))
        c = e["groups"][0]["checks"][0]
        self.assertLessEqual({"key", "title", "state", "value", "detail", "note", "stale", "measured", "runbook"}, set(c))

    def test_run_again(self):
        self.m.upcoming[0] = 9e12
        self.assertEqual(self.post("/api/rerun")[0], 202)
        self.assertEqual(self.m.upcoming[0], 0.0)

    def test_history(self):
        self.m._detect_changes()
        code, h = self.get("/api/history?key=essai/un")
        self.assertEqual((code, h[0]["to"]), (200, "warning"))

    def test_undeclared_action_refused(self):
        self.assertEqual(self.post("/api/action", {"task": "format C:"})[0], 400)

    # --- page Nouvel onglet ---------------------------------------------------------------------------

    def test_page_settings(self):
        code, d = self.get("/api/tab")
        self.assertEqual(code, 200)
        self.assertIn("settings", d)
        self.assertIn("background_image", d)

    def test_settings_saved_then_reset(self):
        _, d = self.get("/api/tab")
        r = d["settings"]
        r["css"] = ".x { color: red }"
        self.assertEqual(self.post("/api/tab/settings", r)[0], 200)
        self.assertEqual(self.get("/api/tab")[1]["settings"]["css"], ".x { color: red }")
        self.assertEqual(self.post("/api/tab/reset")[1]["css"], "")

    def test_settings_invalid_refused(self):
        self.assertEqual(self.post("/api/tab/settings", {"modules": "non"})[0], 400)

    def test_tasks(self):
        _, items = self.post("/api/tasks", {"text": "  acheter   du pain "})
        self.assertEqual([t["text"] for t in items], ["acheter du pain"])
        ident = items[0]["id"]
        self.assertTrue(self.post(f"/api/tasks/{ident}", {"done": True})[1][0]["done"])
        self.assertEqual(self.post(f"/api/tasks/{ident}", {"text": ""})[1], [])

    def test_task_deletion(self):
        _, items = self.post("/api/tasks", {"text": "a"})
        self.assertEqual(self.post(f"/api/tasks/{items[0]['id']}/delete")[1], [])

    def test_connection(self):
        with mock.patch.object(Connection, "state", return_value={"state": "ok", "ms": 12}):
            self.assertEqual(self.get("/api/connection")[1], {"state": "ok", "ms": 12})

    def test_images_data_exclusions(self):
        self.assertEqual(self.get("/api/images")[1]["count"], 0)
        self.assertEqual(self.get("/api/data")[1]["data"], str(self.folder))
        self.assertEqual(self.get("/api/exclusions")[1], [])

    def test_image_outside_the_folder_refused(self):
        self.assertEqual(self.get("/api/images/file?name=../preferences.json")[0], 404)

    def test_services(self):
        self.assertEqual(self.get("/api/services")[1], [])
        self.assertEqual(self.post("/api/services/unknown/start")[0], 404)

    # --- protections ---------------------------------------------------------------------------------

    def test_other_host_refused(self):
        self.assertEqual(self.get("/api/state", headers={"Host": "attaquant.exemple"})[0], 403)

    def test_write_from_another_site_refused(self):
        self.assertEqual(self.post("/api/rerun", headers={"Origin": "https://attaquant.exemple"})[0], 403)

    def test_write_from_our_page_accepted(self):
        origin = f"http://127.0.0.1:{self.port}"
        self.assertEqual(self.post("/api/rerun", headers={"Origin": origin})[0], 202)


class SingleInstance(CaseTrial):
    def test_port_held_by_a_running_instance_refused(self):
        m = self.engine()
        port = self.serve(m)
        with self.assertRaises(OSError):
            server.create(m, port).server_close()

    def test_port_taken_back_after_a_stop(self):
        m = self.engine()
        first = server.create(m, 0)
        port = first.server_address[1]
        first.server_close()
        server.create(m, port).server_close()


class AIMissing(CaseTrial):
    def test_missing_ai_says_so(self):
        m = self.engine()
        port = self.serve(m, prefs=Preferences(self.folder / "p.json"),
                           tab={"background": "none", "images_folder": str(self.folder / "images")})
        self.assertEqual(call(port, "GET", "/api/ai")[0], 404)   # the translator fails right away


class ModeServer(CaseTrial):
    def setUp(self):
        super().setUp()
        self.check.results = [result("ok")]
        self.m = self.engine(self.simple_check())
        self.m._execute(0)
        self.stations = Stations(self.m)
        self.routes.extend(relay.routes(self.m, self.stations, "the-token"))
        self.port = self.serve(self.m, hosts=("supervision",))

    def test_only_server_routes_exist(self):
        self.assertEqual(call(self.port, "GET", "/api/state")[0], 200)
        self.assertEqual(call(self.port, "GET", "/")[0], 200)
        for path in ("/tab", "/api/tab", "/api/tasks", "/api/ai", "/api/services"):
            self.assertEqual(call(self.port, "GET", path)[0], 404, path)
        self.assertEqual(call(self.port, "POST", "/api/tasks", {"text": "a"})[0], 404)

    def test_host_declared_accepted(self):
        # A declared name passes the Host check (an undeclared one: 403). Under that name, a request is no longer
        # taken for one of this machine, since a reverse proxy running on it sends exactly that: sign-in required.
        self.assertEqual(call(self.port, "GET", "/api/state", headers={"Host": f"supervision:{self.port}"})[0], 401)
        self.assertEqual(call(self.port, "GET", "/api/state", headers={"Host": f"other:{self.port}"})[0], 403)

    def test_heartbeat_requires_token(self):
        body = {"station": "pc", "summary": {"global": "ok"}}
        self.assertEqual(call(self.port, "POST", "/api/heartbeat", body)[0], 401)
        self.assertEqual(call(self.port, "POST", "/api/heartbeat", body,
                                 {"Authorization": "Bearer faux"})[0], 401)

    def test_heartbeat_accepted_returns_state(self):
        code, e = call(self.port, "POST", "/api/heartbeat", {"station": "pc", "summary": {"global": "ok"}},
                          {"Authorization": "Bearer the-token"})
        self.assertEqual(code, 200)
        self.assertIn("groups", e)
        self.assertIn("pc", self.stations.heartbeats)

    def test_heartbeat_ignores_the_host_header(self):
        code, _ = call(self.port, "POST", "/api/heartbeat", {"station": "pc"},
                          {"Authorization": "Bearer the-token", "Host": "10.0.0.1:8300"})
        self.assertEqual(code, 200)
