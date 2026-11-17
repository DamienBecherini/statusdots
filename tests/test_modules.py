"""Module loader: discovery without import, activation, broken modules, external modules, real modules."""
import sys
import textwrap
import time
from pathlib import Path

from statusdots import registry
from statusdots.model import Unavailable
from statusdots.engine import Engine
from statusdots.ports import Check

from .tools import CaseTrial, call, result

ROOT = Path(__file__).resolve().parent.parent


def wait(engine, condition):
    import threading
    halt = threading.Event()
    t = threading.Thread(target=engine.loop, args=(halt,), daemon=True)
    t.start()
    limit = time.monotonic() + 15
    try:
        while time.monotonic() < limit:
            e = engine.state()
            if condition(e):
                return e
            time.sleep(0.05)
        raise AssertionError(f"état attendu non atteint : {e}")
    finally:
        halt.set()
        engine.wake.set()
        t.join(timeout=15)


class External(CaseTrial):
    def setUp(self):
        super().setUp()
        self.root = self.folder / "modules"

    def write(self, ident, code, toml=""):
        d = self.root / ident
        d.mkdir(parents=True)
        (d / "module.toml").write_text(toml or f'id = "{ident}"\nname = "{ident}"\napi = 1\nchecks = ["{ident}"]\n', encoding="utf-8")
        (d / "__init__.py").write_text(textwrap.dedent(code), encoding="utf-8")

    def config(self, *types, **others):
        return {"modules": {"paths": [str(self.root)]},
                "check": [{"type": t, "name": t, "title": t, "group": "G", "interval": 60} for t in types], **others}

    GOOD = """
        from types import SimpleNamespace
        from statusdots.model import Result
        def check(p, ctx):
            return [Result(f"{ctx.id}/1", "T", "ok", str(ctx.config.get("v", "sans")))]
        def create(ctx):
            return {"checks": {ctx.id: SimpleNamespace(check=check)}}
    """

    def value_of(self, engine):
        e = wait(engine, lambda e: e["groups"])
        return e["groups"][0]["checks"][0]

    def test_external_module_with_its_section(self):
        self.write("mod_a", self.GOOD)
        c = self.value_of(Engine(self.config("mod_a", mod_a={"v": "section"}), self.folder))
        self.assertEqual((c["state"], c["value"]), ("ok", "section"))

    def test_broken_module_gives_a_grey_dot_and_spares_the_others(self):
        self.write("mod_broken", "raise RuntimeError('boom')\n")
        self.write("mod_good", self.GOOD)
        m = Engine(self.config("mod_broken", "mod_good"), self.folder)
        e = wait(m, lambda e: sum(len(g["checks"]) for g in e["groups"]) == 2)
        by_title = {c["title"]: c for g in e["groups"] for c in g["checks"]}
        self.assertEqual(by_title["T"]["state"], "ok")
        self.assertEqual(by_title["mod_broken"]["state"], "unknown")
        self.assertIn("boom", by_title["mod_broken"]["value"])

    def test_unused_module_never_imported(self):
        self.write("mod_unused", "raise RuntimeError('boom')\n")
        self.write("mod_good", self.GOOD)
        r = Engine(self.config("mod_good"), self.folder).registry
        self.assertNotIn("mod_unused", r.errors)
        self.assertNotIn("statusdots_module_mod_unused", sys.modules)

    def test_section_alone_activates_the_module(self):
        self.write("mod_section", self.GOOD)
        r = Engine(self.config(mod_section={}), self.folder).registry
        self.assertIn("mod_section", r.checks)

    def test_other_api_refused(self):
        self.write("mod_api", self.GOOD, 'id = "mod_api"\napi = 99\nchecks = ["mod_api"]\n')
        with self.assertRaisesRegex(Unavailable, "API 99"):
            Engine(self.config("mod_api"), self.folder).registry.check("mod_api")

    def test_other_system_refused_without_import(self):
        other = "linux" if registry.platform_name() != "linux" else "windows"
        self.write("mod_sys", "raise RuntimeError('importé à tort')\n", f'id = "mod_sys"\napi = 1\nchecks = ["mod_sys"]\nplatforms = ["{other}"]\n')
        with self.assertRaisesRegex(Unavailable, "seulement"):
            Engine(self.config("mod_sys"), self.folder).registry.check("mod_sys")

    def test_type_unknown(self):
        with self.assertRaisesRegex(Unavailable, "inconnu"):
            Engine(self.config("missing_not"), self.folder).registry.check("missing_not")

    def test_unreadable_toml_ignored(self):
        d = self.root / "wrong"
        d.mkdir(parents=True)
        (d / "module.toml").write_text("ceci n'est pas du toml", encoding="utf-8")
        self.assertNotIn("wrong", registry.discover([self.root]))

    def test_duplicate_keeps_the_first(self):
        self.write("system", self.GOOD)
        self.assertTrue(registry.discover([self.root])["system"].internal)

    def test_missing_folder_tolerated(self):
        self.assertIn("system", registry.discover([self.folder / "absent"]))


    WITH_ROUTES = """
        from statusdots.registry import Route
        import builtins
        builtins.log_trial = []
        def create(ctx):
            def read(req):
                return {"path": req.path, "q": req.params.get("q", [""])[0]}
            def write(req):
                return 201, req.body()
            def broken(req):
                raise ValueError("refusé")
            return {"routes": [Route("GET", "/api/m", read), Route("POST", "/api/m/", write, prefix=True),
                               Route("GET", "/api/broken", broken), Route("GET", "/api/open", read, public=True)],
                    "start": lambda: builtins.log_trial.append("start"),
                    "stop": lambda restarting: builtins.log_trial.append(("stop", restarting))}
    """

    def test_routes_of_a_module(self):
        self.write("mod_r", self.WITH_ROUTES)
        port = self.serve(Engine(self.config(mod_r={}), self.folder))
        self.assertEqual(call(port, "GET", "/api/m?q=x"), (200, {"path": "/api/m", "q": "x"}))
        self.assertEqual(call(port, "POST", "/api/m/a", {"v": 1}), (201, {"v": 1}))
        code, body = call(port, "GET", "/api/broken")
        self.assertEqual((code, body["error"]), (400, "refusé"))

    def test_only_a_public_route_skips_the_host_check(self):
        self.write("mod_r", self.WITH_ROUTES)
        port = self.serve(Engine(self.config(mod_r={}), self.folder))
        other = {"Host": "attaquant.exemple"}
        self.assertEqual(call(port, "GET", "/api/m", headers=other)[0], 403)
        self.assertEqual(call(port, "GET", "/api/open", headers=other)[0], 200)
        self.assertEqual(call(port, "POST", "/api/m/a", {}, {"Origin": "https://attaquant.exemple"})[0], 403)

    def test_start_and_stop(self):
        import builtins
        self.write("mod_r", self.WITH_ROUTES)
        r = Engine(self.config(mod_r={}), self.folder).registry
        self.assertEqual(builtins.log_trial, [])
        r.start()
        r.stop(True)
        self.assertEqual(builtins.log_trial, ["start", ("stop", True)])

    def test_failing_stop_does_not_block_the_others(self):
        code = """
            from statusdots.registry import Route
            def create(ctx):
                def stop(_r):
                    raise RuntimeError("boom")
                return {"stop": stop}
        """
        self.write("mod_a1", code)
        self.write("mod_b1", self.WITH_ROUTES)
        import builtins
        Engine(self.config(mod_a1={}, mod_b1={}), self.folder).registry.stop(False)
        self.assertEqual(builtins.log_trial, [("stop", False)])


class Relay(CaseTrial):
    def test_remote_enables_run_again_and_action_relay(self):
        config = {"check": [{"type": "remote", "url": "http://127.0.0.1:1", "interval": 60}]}
        m = Engine(config, self.folder)
        self.assertEqual((len(m.on_rerun_complete), len(m.relay_actions)), (1, 1))
        self.assertTrue(m._relays("remote"))
        self.assertIsNone(m.relay_actions[0]("tâche inconnue"))

    def test_server_without_remote_has_no_run_again(self):
        m = Engine({"check": [{"type": "heartbeat", "stations": [], "interval": 60}]}, self.folder)
        self.assertEqual((m.on_rerun_complete, m.relay_actions), ([], []))
        self.assertFalse(m._relays("heartbeat"))

    def test_summary_without_relayed_results(self):
        m = self.engine(self.simple_check(type="other"), self.simple_check())
        m.registry.types["other"].RELAYS = True
        self.other_check.results = [result("critical", key="relayed")]
        self.check.results = [result("ok", key="local")]
        m._execute(0)
        m._execute(1)
        self.assertEqual(m.summary_local()["count"], 1)


class PageModules(CaseTrial):
    def serve_page(self):
        m = Engine({"tab": {}, "check": []}, self.folder)
        return m, self.serve(m, tab={"background": "none", "images_folder": str(self.folder / "images")})

    def test_page_modules_active_with_the_page(self):
        _, port = self.serve_page()
        ids = {p["id"] for p in call(port, "GET", "/api/tab/pages")[1]}
        self.assertEqual(ids, {"clock", "weather", "links", "tasks", "connection"})

    def test_files_served(self):
        _, port = self.serve_page()
        for path in ("/modules/clock/page.js", "/modules/tasks/page.js", "/modules/tasks/page.css"):
            self.assertEqual(call(port, "GET", path)[0], 200, path)

    def test_other_files_refused(self):
        _, port = self.serve_page()
        for path in ("/modules/clock/__init__.py", "/modules/clock/module.toml", "/modules/clock/../registry.py",
                       "/modules/local_ai/page.js", "/modules/unknown/page.js"):
            self.assertEqual(call(port, "GET", path)[0], 404, path)

    def test_no_page_no_page_module(self):
        r = Engine({"check": []}, self.folder).registry
        self.assertEqual((r.pages(), r.routes()), ([], []))

    def test_each_page_declares_its_type(self):
        for ident, type_ in (("clock", "clock"), ("weather", "weather"), ("links", "links"), ("tasks", "tasks"),
                             ("connection", "connection"), ("local_service", "service")):
            text = (ROOT / "statusdots" / "modules" / ident / "page.js").read_text(encoding="utf-8")
            self.assertIn(f'type: "{type_}"', text)
            self.assertIn("render(el", text)


