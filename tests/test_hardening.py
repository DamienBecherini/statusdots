"""Points found by the security review of December 2026: local requests relayed by a reverse proxy, body lengths,
network paths on Windows, frames, git repositories, sign-in limits, data folder moves, small fixes."""
import os
import re
import socket
import subprocess
import shutil
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from statusdots import authentication, location, network, server
from statusdots.adapters.platforms.posix import Posix
from statusdots.authentication import Authentication, from_this_machine, make_hash
from statusdots.local_images import LocalImages
from statusdots.modules.system import git_reading

from .tools import CaseTrial, call

PASSWORD = "password-d-trial-assez-long"
FINGERPRINT = make_hash(PASSWORD)
WEB = Path(server.__file__).parent / "web"


class TestFromThisMachine(unittest.TestCase):
    def local(self, address="127.0.0.1", port=8300, **headers):
        return from_this_machine(address, {"Host": f"127.0.0.1:{port}", **headers}, port)

    def test_direct_request_of_this_machine(self):
        for address in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
            self.assertTrue(self.local(address), address)
        self.assertTrue(from_this_machine("127.0.0.1", {"Host": "localhost:8300"}, 8300))
        self.assertTrue(from_this_machine("::1", {"Host": "[::1]:8300"}, 8300))
        self.assertTrue(from_this_machine("127.0.0.1", {"Host": "127.0.0.1"}, 80))

    def test_network_address(self):
        self.assertFalse(self.local("203.0.113.25"))

    def test_relayed_by_a_proxy_of_this_machine(self):
        for header in ("X-Forwarded-For", "Forwarded", "X-Forwarded-Host", "X-Real-IP", "Via"):
            self.assertFalse(self.local(**{header: "203.0.113.25"}), header)
        # Caddy, Traefik: the public name in Host
        self.assertFalse(from_this_machine("127.0.0.1", {"Host": "status.example.org"}, 8300))
        self.assertFalse(from_this_machine("127.0.0.1", {}, 8300))
        self.assertFalse(from_this_machine("127.0.0.1", {"Host": "127.0.0.1:9999"}, 8300))


class Served(CaseTrial):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, {"TRIAL_FINGERPRINT": FINGERPRINT})
        p.start()
        self.addCleanup(p.stop)

    def start(self, auth=None, hosts=(), tab=False):
        m = self.engine(self.simple_check())
        options = {"auth": auth or Authentication({"password": "env:TRIAL_FINGERPRINT"}, self.folder),
                   "hosts": list(hosts)}
        if tab:
            options["tab"] = {"background": "none", "images_folder": str(self.folder / "images")}
        self.port = self.serve(m, **options)
        return self.port


class TestProxyOnThisMachine(Served):
    def test_builtin_relayed_request_needs_sign_in(self):
        port = self.start(hosts=["status.example.org"])
        self.assertEqual(call(port, "GET", "/api/state")[0], 200)                      # this machine, directly
        relayed = {"Host": "status.example.org", "X-Forwarded-For": "203.0.113.25"}
        self.assertEqual(call(port, "GET", "/api/state", headers=relayed)[0], 401)
        self.assertEqual(call(port, "GET", "/api/data", headers=relayed)[0], 401)
        code, _ = call(port, "POST", "/api/rerun", {}, {**relayed, "Origin": "https://status.example.org"})
        self.assertEqual(code, 401)
        self.assertEqual(call(port, "GET", "/api/state", headers={"Host": "status.example.org"})[0], 401)

    def test_proxy_mode_proxy_on_this_machine(self):
        auth = Authentication({"mode": "proxy", "proxies": ["127.0.0.1"]})
        port = self.start(auth=auth, hosts=["status.example.org"])
        self.assertEqual(call(port, "GET", "/api/state")[0], 403)                      # Remote-User required
        self.assertEqual(call(port, "GET", "/api/state", headers={"Remote-User": "alice"})[0], 200)

    def test_proxy_mode_proxy_elsewhere(self):
        auth = Authentication({"mode": "proxy", "proxies": ["192.0.2.10"]})
        port = self.start(auth=auth, hosts=["status.example.org"])
        self.assertEqual(call(port, "GET", "/api/state")[0], 200)                      # this machine, directly
        self.assertEqual(call(port, "GET", "/api/state", headers={"Host": "status.example.org"})[0], 403)


def raw(port, data, wait=5):
    """Raw request; returns what the service answers before closing (b"" when it says nothing within `wait` s)."""
    with socket.create_connection(("127.0.0.1", port), timeout=wait) as s:
        s.sendall(data)
        received = b""
        try:
            while chunk := s.recv(65536):
                received += chunk
        except (TimeoutError, ConnectionError):
            pass
        return received


class TestBodyLength(Served):
    def test_negative_or_unreadable_length(self):
        port = self.start()
        for length in (b"-1", b"abc"):
            answer = raw(port, b"POST /api/rerun HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nContent-Length: %s\r\n\r\n"
                         % (port, length) + b"x" * 1000)
            self.assertTrue(answer.startswith(b"HTTP/1.0 400"), answer[:60])

    def test_too_large_refused_without_reading(self):
        port = self.start()
        start = time.monotonic()
        answer = raw(port, b"POST /api/rerun HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nContent-Length: 50000000\r\n\r\n" % port)
        self.assertTrue(answer.startswith(b"HTTP/1.0 413"), answer[:60])
        self.assertLess(time.monotonic() - start, 3)          # the service did not wait for the 50 MB

    def test_silent_client_cut_off(self):
        with mock.patch.object(server, "READ_TIMEOUT", 1):
            port = self.start()
        start = time.monotonic()
        with socket.create_connection(("127.0.0.1", port), timeout=10) as s:
            s.sendall(b"GET / HTTP/1.1\r\n")                  # headers never finished
            self.assertEqual(s.recv(100), b"")                # closed by the service
        self.assertLess(time.monotonic() - start, 5)


class TestNetworkPaths(Served):
    """On Windows, resolving "//host/share/…" opens an SMB connection: such names are refused before any disk access."""

    NAMES = ("//192.0.2.1/share/x.js", "\\\\192.0.2.1\\share\\x.js", "C:/Windows/win.ini", "../server.py",
             "a/../app.js", "", "/app.js")

    def test_web_files(self):
        self.assertIsNotNone(server._web_file("app.js"))
        self.assertIsNotNone(server._web_file("vendor/feather.min.js"))
        with mock.patch.object(Path, "resolve", side_effect=AssertionError("disk touched")), \
                mock.patch.object(Path, "is_file", side_effect=AssertionError("disk touched")):
            for name in self.NAMES:
                self.assertIsNone(server._web_file(name), name)

    def test_local_images(self):
        images = self.folder / "images"
        images.mkdir()
        (images / "a.jpg").write_bytes(b"x")
        local = LocalImages(str(images))
        self.assertEqual(local.path("a.jpg").name, "a.jpg")
        with mock.patch.object(Path, "resolve", side_effect=AssertionError("disk touched")):
            for name in ("//192.0.2.2/share/x.jpg", "\\\\192.0.2.2\\share\\x.jpg", "C:x.jpg", "../a.jpg", "..", ""):
                self.assertIsNone(local.path(name), name)

    def test_served_answers_404_at_once(self):
        port = self.start(tab=True)
        start = time.monotonic()
        self.assertEqual(call(port, "GET", "/static///192.0.2.1/share/x.js")[0], 404)
        self.assertEqual(call(port, "GET", "/api/images/file?name=//192.0.2.2/share/x.jpg")[0], 404)
        self.assertLess(time.monotonic() - start, 3)
        self.assertEqual(call(port, "GET", "/static/app.js")[0], 200)


class TestFrames(Served):
    def headers(self, port, path):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("GET", path)
        r = c.getresponse()
        r.read()
        c.close()
        return r.headers

    def test_pages_not_framed_by_other_sites(self):
        port = self.start(tab=True)
        for path in ("/", "/api/state", "/static/app.js"):
            h = self.headers(port, path)
            self.assertEqual(h["Content-Security-Policy"], "frame-ancestors 'self'", path)
            self.assertEqual(h["X-Frame-Options"], "SAMEORIGIN", path)
            self.assertEqual(h["X-Content-Type-Options"], "nosniff", path)
        h = self.headers(port, "/tab")              # shown in a frame by the Firefox extension
        self.assertEqual(h["Content-Security-Policy"], "frame-ancestors 'self' moz-extension:")
        self.assertIsNone(h["X-Frame-Options"])
        self.assertTrue(self.headers(port, "/static/app.js")["Content-Type"].startswith("text/javascript"))


@unittest.skipUnless(shutil.which("git"), "git absent")
class TestGitRepository(unittest.TestCase):
    def test_fsmonitor_of_a_repository_not_run(self):
        with self.subTest(), __import__("tempfile").TemporaryDirectory() as d:
            repo, marker = Path(d) / "repo", Path(d) / "run.txt"
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            with open(repo / ".git" / "config", "a", encoding="utf-8") as f:
                f.write(f"[core]\n\tfsmonitor = \"echo run > '{marker.as_posix()}'; false\"\n")
            d_ = git_reading.sample(str(repo))
            self.assertFalse(marker.exists())
            self.assertEqual(d_["name"], "repo")


class TestSignIn(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {"TRIAL_FINGERPRINT": FINGERPRINT})
        p.start()
        self.addCleanup(p.stop)

    def test_name_with_dots(self):
        a = Authentication({"user": "jean.dupont", "password": "env:TRIAL_FINGERPRINT"})
        code, _, cookie = a.connect("203.0.113.5", "jean.dupont", PASSWORD)
        self.assertEqual(code, 200)
        self.assertEqual(a.identifier("203.0.113.5", {"Cookie": cookie.split(";")[0]}), "jean.dupont")

    def test_blocked_fifteen_minutes(self):
        a = Authentication({"password": "env:TRIAL_FINGERPRINT"})
        clock = [1_000_000.0]
        with mock.patch.object(authentication.time, "time", side_effect=lambda: clock[0]):
            for _ in range(5):
                self.assertEqual(a.connect("203.0.113.5", "admin", "wrong")[0], 401)
            for minutes in (1, 9, 11, 14.9):
                clock[0] = 1_000_000.0 + minutes * 60
                self.assertEqual(a.connect("203.0.113.5", "admin", PASSWORD)[0], 429, minutes)
            clock[0] = 1_000_000.0 + 15 * 60 + 1
            self.assertEqual(a.connect("203.0.113.5", "admin", PASSWORD)[0], 200)
            self.assertEqual(a.connect("203.0.113.6", "admin", PASSWORD)[0], 200)   # another address never blocked

    def test_simultaneous_attempts(self):
        a = Authentication({"password": "env:TRIAL_FINGERPRINT"})
        codes, barrier = [], threading.Barrier(12)

        def attempt(i):
            barrier.wait()
            codes.append(a.connect("203.0.113.5", "admin", f"wrong{i}")[0])
        threads = [threading.Thread(target=attempt, args=(i,)) for i in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(codes), [401] * 5 + [429] * 7)

    def test_success_clears_the_failures(self):
        a = Authentication({"password": "env:TRIAL_FINGERPRINT"})
        for _ in range(4):
            a.connect("203.0.113.5", "admin", "wrong")
        self.assertEqual(a.connect("203.0.113.5", "admin", PASSWORD)[0], 200)
        for _ in range(4):
            self.assertEqual(a.connect("203.0.113.5", "admin", "wrong")[0], 401)


class TestDataMove(CaseTrial):
    def test_every_file_of_the_service_and_of_the_modules(self):
        source, target = self.folder / "a", self.folder / "b"
        source.mkdir()
        names = ["state.json", "tab.json", "mutes.json", "selfcheck.json", "alerts-waiting.json", "heartbeats.json",
                 "agenda-alarms.json"]
        for n in names:
            (source / n).write_text("[]", encoding="utf-8")
        fixed = self.folder / "fixed"                        # never the location.json of a service in use
        with mock.patch.object(location, "FIXED", fixed), mock.patch.object(location, "FILE", fixed / "location.json"):
            location.move_data(source, target, "move", ["agenda-alarms.json", "../escape.json", ""])
            self.assertEqual(location.read()["data"], str(target))
        self.assertEqual(sorted(p.name for p in source.iterdir()), [])
        self.assertTrue(all((target / n).exists() for n in names))
        self.assertFalse((self.folder / "escape.json").exists())

    def test_modules_declare_their_files(self):
        from statusdots.registry import Registry, discover
        folder = self.folder / "modules" / "notes"
        folder.mkdir(parents=True)
        (folder / "module.toml").write_text('id = "notes"\napi = 1\ndata_files = ["notes.json"]\n', encoding="utf-8")
        (folder / "__init__.py").write_text("def create(ctx):\n    return {}\n", encoding="utf-8")
        self.assertEqual(discover([str(folder.parent)])["notes"].data_files, ("notes.json",))
        engine = mock.Mock(checks=[], folder=self.folder)
        registry = Registry({"notes": {}, "modules": {"paths": [str(folder.parent)]}}, engine)
        self.assertIn("notes.json", registry.data_files())


class TestSmallFixes(unittest.TestCase):
    def test_linux_trash_with_gio(self):
        with mock.patch("statusdots.adapters.platforms.posix.shutil.which", lambda n: f"/usr/bin/{n}" if n == "gio" else None), \
                mock.patch("statusdots.adapters.platforms.posix.subprocess.run") as run:
            run.return_value.returncode = 0
            Posix().trash(["/tmp/x.jpg"])
            self.assertEqual(run.call_args.args[0], ["gio", "trash", "/tmp/x.jpg"])

    def test_authority_of_the_server_used(self):
        with mock.patch.object(network.ssl, "create_default_context", side_effect=RuntimeError("stop")) as context:
            with self.assertRaises(RuntimeError):
                network.json_api("https://status.example.org/api/heartbeat", ca="C:/ca.pem")
            context.assert_called_with(cafile="C:/ca.pem")

    def test_markers_of_the_schema_exist(self):
        for f in WEB.glob("*.js"):
            text = f.read_text(encoding="utf-8")
            for ident in re.findall(r"url\(#([\w-]+)\)", text):
                self.assertRegex(text, rf'id="{ident}"', f"{f.name} : #{ident}")

    def test_no_state_name_shown_in_english(self):
        self.assertNotRegex((WEB / "tab.js").read_text(encoding="utf-8"), r'n\(\["unknown"\]\), "unknown"')


if __name__ == "__main__":
    unittest.main()
