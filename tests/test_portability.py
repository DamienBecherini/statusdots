"""Pure domain, secrets by reference, real platform, and no data specific to an installation."""
import os
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from statusdots import tokens
from statusdots.actions import Actions
from statusdots.adapters import platforms
from statusdots.backgrounds import Backgrounds
from statusdots.model import max_age, effective, transitions
from statusdots.ports import MissingCapability, Platform, Secrets
from statusdots.modules.local_service.service import LocalService

from .tools import CaseTrial, free_port

ROOT = Path(__file__).resolve().parent.parent / "statusdots"
PATTERN_PERSONAL = re.compile(r"192\.168\.\d+\.\d|\bD:[\\/ ]")


class Domain(unittest.TestCase):
    def test_max_age(self):
        self.assertEqual(max_age({"max_age": 7}), 7)
        self.assertEqual(max_age({"interval": 10}), 150)
        self.assertEqual(max_age({}), 1920)

    def test_recent_result_unchanged(self):
        e = effective({"state": "ok", "value": "v", "measured": 100}, 50, 120)
        self.assertEqual((e["state"], e["value"], e["stale"]), ("ok", "v", False))

    def test_old_result_stale(self):
        origin = {"state": "critical", "value": "v", "measured": 100}
        e = effective(origin, 50, 151)
        self.assertEqual((e["state"], e["value"], e["stale"]), ("unknown", "v — donnée périmée", True))
        self.assertEqual(origin["state"], "critical")

    def test_transitions(self):
        effectives = {"a": {"state": "ok"}, "b": {"state": "critical"}, "c": {"state": "ok"}}
        self.assertEqual([(c, av) for c, av, _ in transitions(effectives, {"a": "ok", "b": "ok"})], [("b", "ok"), ("c", None)])


class References(CaseTrial):
    def setUp(self):
        super().setUp()
        tokens._cache.clear()
        self.addCleanup(tokens._cache.clear)
        self.sops = mock.patch.object(tokens.subprocess, "run", return_value=mock.Mock(returncode=0, stdout=b"from-sops\n"))
        self.run = self.sops.start()
        self.addCleanup(self.sops.stop)

    def test_module_implements_the_port(self):
        self.assertIsInstance(tokens, Secrets)

    def test_env(self):
        with mock.patch.dict(os.environ, {"S_TRIAL": " value "}):
            self.assertEqual(tokens.read("env:S_TRIAL"), "value")
        self.assertIsNone(tokens.read("env:S_ABSENT"))
        self.run.assert_not_called()

    def test_file(self):
        f = self.folder / "key.txt"
        f.write_text("from-file\n", encoding="utf-8")
        self.assertEqual(tokens.read(f"file:{f}"), "from-file")
        self.assertIsNone(tokens.read(f"file:{self.folder / 'absent'}"))

    def test_sops_through_a_reference(self):
        self.assertEqual(tokens.read("sops:C:/x/y.env#NOM", {"sops": "mon-sops"}), "from-sops")
        args = self.run.call_args.args[0]
        self.assertEqual(args, ["mon-sops", "-d", "--extract", '["NOM"]', "C:/x/y.env"])

    def test_incomplete_sops_reference(self):
        self.assertIsNone(tokens.read("sops:sans-diese"))
        self.run.assert_not_called()

    def test_plain_name_keeps_the_old_lookup_order(self):
        with mock.patch.dict(os.environ, {"S_TRIAL": "env"}):
            self.assertEqual(tokens.read("S_TRIAL", {"secrets": "f"}), "env")
        self.run.assert_not_called()
        self.assertEqual(tokens.read("S_ELSEWHERE", {"secrets": "f"}), "from-sops")
        self.assertIsNone(tokens.read("S_ELSEWHERE_2"))

    def test_unsplash_goes_through_tokens(self):
        backgrounds = Backgrounds({"unsplash": {"key": "env:S_UNSPLASH"}}, mock.Mock())
        with mock.patch.dict(os.environ, {"S_UNSPLASH": "key-trial"}):
            self.assertEqual(backgrounds._unsplash_key(), "key-trial")
        with self.assertRaisesRegex(ValueError, "S_UNSPLASH|introuvable"):
            backgrounds._unsplash_key()


class PlatformFake:
    def __init__(self, listeners=()):
        self.items, self.finished, self.tasks = list(listeners), [], []

    def listeners(self, port):
        return self.items

    def finish_tree(self, pid):
        self.finished.append(pid)

    def launch_task(self, name):
        self.tasks.append(name)

    def state_task(self, name):
        return {"state": "Ready", "result": 0}


class Usage(CaseTrial):
    def test_stop_a_service_started_elsewhere(self):
        pf = PlatformFake([{"pid": 1234, "address": "127.0.0.1", "name": "x"}])
        s = LocalService({"id": "a", "url": f"http://127.0.0.1:{free_port()}/", "command": ["x"], "port": 1}, self.folder, platform=pf)
        self.assertEqual(s.stop()["state"], "stopped")
        self.assertEqual(pf.finished, [1234])

    def test_action_without_capability_refused_cleanly(self):
        class NoTask(PlatformFake):
            def launch_task(self, name):
                raise MissingCapability("Windows seulement")
        m = self.engine(self.simple_check(action={"task": "T", "label": "L"}))
        with self.assertRaisesRegex(ValueError, "Windows seulement"):
            Actions(m, platform=NoTask()).launch("T")
        self.assertEqual(m.actions_running, {})


class PlatformReal(CaseTrial):
    """On the system where the tests run: Windows, or POSIX in the container and WSL."""

    def server(self, code):
        port = free_port()
        p = subprocess.Popen([sys._base_executable, "-c", code.format(port=port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        def end():
            if p.poll() is None:
                p.kill()
            p.wait(timeout=30)
        self.addCleanup(end)
        return p, port

    SERVER = "import http.server as h; h.HTTPServer(('127.0.0.1', {port}), h.BaseHTTPRequestHandler).serve_forever()"

    def wait_listener(self, port, pid):
        limit = time.monotonic() + 20
        while time.monotonic() < limit:
            found = platforms.current().listeners(port)
            if any(int(e["pid"]) == pid for e in found):
                return found
            time.sleep(0.3)
        self.fail("le serveur d'essai n'a pas été trouvé")

    def test_implements_the_port(self):
        self.assertIsInstance(platforms.current(), Platform)

    def test_free_port(self):
        self.assertEqual(platforms.current().listeners(free_port()), [])

    def test_found_and_stopped_with_its_children(self):
        code = ("import subprocess, sys, http.server as h; "
                "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)']); " + self.SERVER)
        p, port = self.server(code)
        found = self.wait_listener(port, p.pid)
        self.assertEqual(found[0]["address"], "127.0.0.1")
        self.assertIn("python", found[0]["name"].lower())
        platforms.current().finish_tree(p.pid)
        p.wait(timeout=30)
        limit = time.monotonic() + 15
        while platforms.current().listeners(port) and time.monotonic() < limit:
            time.sleep(0.3)
        self.assertEqual(platforms.current().listeners(port), [])


class NoPersonalData(unittest.TestCase):
    def test_code_and_pages(self):
        found = []
        for f in ROOT.rglob("*"):
            if f.suffix not in {".py", ".js", ".html", ".css"} or "vendor" in f.parts:
                continue
            for n, row in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                if PATTERN_PERSONAL.search(row):
                    found.append(f"{f.relative_to(ROOT)}:{n}: {row.strip()[:100]}")
        self.assertEqual(found, [])
