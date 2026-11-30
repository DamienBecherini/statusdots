"""Identification of the browsers ([auth] section): builtin, proxy and none modes; hash, sessions, limits."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from statusdots import authentication, server
from statusdots.authentication import Authentication, make_hash, next_safe, verify

from .tools import CaseTrial, call

PASSWORD = "password-d-trial-assez-long"
FINGERPRINT = make_hash(PASSWORD)
TOKEN = "j" * 32


def auth_builtin(folder=None, **others):
    return Authentication({"mode": "builtin", "user": "alice", "password": "env:TRIAL_FINGERPRINT",
                             **others}, folder)


class WithFingerprint(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {"TRIAL_FINGERPRINT": FINGERPRINT, "TRIAL_SUPERVISION_TOKEN": TOKEN})
        p.start()
        self.addCleanup(p.stop)


class TestFingerprint(unittest.TestCase):
    def test_round_trip(self):
        self.assertTrue(FINGERPRINT.startswith("scrypt$"))
        self.assertTrue(verify(PASSWORD, FINGERPRINT))
        self.assertFalse(verify(PASSWORD + "x", FINGERPRINT))

    def test_different_hashes_for_the_same_password(self):
        self.assertNotEqual(make_hash(PASSWORD), FINGERPRINT)          # random salt

    def test_malformed_hash(self):
        for e in ("", "scrypt$1$2", "bcrypt$a$b$c$d$e", PASSWORD, None):
            self.assertFalse(verify(PASSWORD, e), e)


class TestSettings(unittest.TestCase):
    def test_mode_unknown(self):
        with self.assertRaises(ValueError):
            Authentication({"mode": "opened"})

    def test_proxy_mode_without_proxies(self):
        with self.assertRaises(ValueError):
            Authentication({"mode": "proxy"})

    def test_warnings(self):
        self.assertTrue(Authentication({"mode": "none"}).warnings("0.0.0.0"))
        self.assertFalse(Authentication({"mode": "none"}).warnings("127.0.0.1"))
        self.assertTrue(Authentication().warnings("0.0.0.0"))              # builtin without password
        self.assertFalse(auth_builtin().warnings("0.0.0.0"))

    def test_next_safe(self):
        self.assertEqual(next_safe("/tab?x=1"), "/tab?x=1")
        for wrong in ("//exemple.org/", "https://exemple.org/", "/\\exemple.org", "", None, "tab"):
            self.assertEqual(next_safe(wrong), "/", wrong)


class TestProxy(unittest.TestCase):
    def setUp(self):
        self.a = Authentication({"mode": "proxy", "proxies": ["192.0.2.10", "198.51.100.0/24"]})

    def test_from_a_proxy(self):
        self.assertEqual(self.a.identifier("192.0.2.10", {"Remote-User": "alice"}), "alice")
        self.assertEqual(self.a.identifier("198.51.100.7", {"Remote-User": "alice"}), "alice")
        self.assertEqual(self.a.identifier("::ffff:192.0.2.10", {"Remote-User": "alice"}), "alice")

    def test_missing_or_invalid_header(self):
        self.assertIsNone(self.a.identifier("192.0.2.10", {}))
        self.assertIsNone(self.a.identifier("192.0.2.10", {"Remote-User": "   "}))
        self.assertIsNone(self.a.identifier("192.0.2.10", {"Remote-User": "a b<script>"}))

    def test_header_ignored_outside_the_proxy(self):
        # A device that bypasses the proxy cannot declare itself.
        self.assertIsNone(self.a.identifier("203.0.113.5", {"Remote-User": "alice"}))
        self.assertIsNone(self.a.identifier("not-a-address", {"Remote-User": "alice"}))

    def test_other_header_name(self):
        a = Authentication({"mode": "proxy", "proxies": ["192.0.2.10"], "header": "X-Forwarded-User"})
        self.assertEqual(a.identifier("192.0.2.10", {"X-Forwarded-User": "alice"}), "alice")
        self.assertIsNone(a.identifier("192.0.2.10", {"Remote-User": "alice"}))


class TestBuiltin(WithFingerprint):
    def setUp(self):
        super().setUp()
        temporary = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.a = auth_builtin(self.folder)

    @staticmethod
    def cookie(set_cookie):
        return set_cookie.split(";", 1)[0]

    def test_connection_then_session(self):
        code, _, sc = self.a.connect("203.0.113.5", "alice", PASSWORD)
        self.assertEqual(code, 200)
        for attribute in ("HttpOnly", "SameSite=Strict", "Path=/"):
            self.assertIn(attribute, sc)
        self.assertNotIn("Secure", sc)
        self.assertEqual(self.a.identifier("203.0.113.5", {"Cookie": self.cookie(sc)}), "alice")

    def test_secure_cookie(self):
        _, _, sc = auth_builtin(self.folder, secure_cookie=True).connect("203.0.113.5", "alice", PASSWORD)
        self.assertIn("; Secure", sc)

    def test_wrong_credentials(self):
        self.assertEqual(self.a.connect("203.0.113.5", "alice", "fake")[0], 401)
        self.assertEqual(self.a.connect("203.0.113.5", "other", PASSWORD)[0], 401)

    def test_forged_or_missing_cookie(self):
        _, _, sc = self.a.connect("203.0.113.5", "alice", PASSWORD)
        value = self.cookie(sc)
        self.assertIsNone(self.a.identifier("x", {}))
        self.assertIsNone(self.a.identifier("x", {"Cookie": value[:-1] + ("0" if value[-1] != "0" else "1")}))
        self.assertIsNone(self.a.identifier("x", {"Cookie": "statusdots_session=alice.9999999999.abc"}))
        self.assertIsNone(self.a.identifier("x", {"Cookie": "n'importe quoi ; ;="}))

    def test_session_expired(self):
        a = auth_builtin(self.folder, duration_session=1)
        _, _, sc = a.connect("203.0.113.5", "alice", PASSWORD)
        with mock.patch.object(authentication.time, "time", return_value=time.time() + 7200):
            self.assertIsNone(a.identifier("x", {"Cookie": self.cookie(sc)}))

    def test_change_password_closes_sessions(self):
        _, _, sc = self.a.connect("203.0.113.5", "alice", PASSWORD)
        with mock.patch.dict(os.environ, {"TRIAL_FINGERPRINT": make_hash("a-other-password")}):
            self.assertIsNone(self.a.identifier("x", {"Cookie": self.cookie(sc)}))

    def test_key_kept_between_two_starts(self):
        _, _, sc = self.a.connect("203.0.113.5", "alice", PASSWORD)
        rerun = auth_builtin(self.folder)
        self.assertEqual(rerun.identifier("x", {"Cookie": self.cookie(sc)}), "alice")
        if os.name != "nt":
            self.assertEqual((self.folder / "session.cle").stat().st_mode & 0o777, 0o600)

    def test_too_many_attempts(self):
        for _ in range(authentication.ATTEMPTS_MAX):
            self.assertEqual(self.a.connect("203.0.113.5", "alice", "fake")[0], 401)
        self.assertEqual(self.a.connect("203.0.113.5", "alice", PASSWORD)[0], 429)   # even the right one: blocked
        self.assertEqual(self.a.connect("203.0.113.6", "alice", PASSWORD)[0], 200)   # another address: no
        later = time.time() + authentication.BLOCKING + 1
        with mock.patch.object(authentication.time, "time", return_value=later):
            self.assertEqual(self.a.connect("203.0.113.5", "alice", PASSWORD)[0], 200)

    def test_plaintext_password_refused(self):
        with mock.patch.dict(os.environ, {"TRIAL_FINGERPRINT": PASSWORD}):
            self.assertEqual(self.a.connect("203.0.113.5", "alice", PASSWORD)[0], 503)

    def test_no_password_configured(self):
        self.assertEqual(Authentication().connect("203.0.113.5", "admin", "x")[0], 503)


class ServerSeenFromTheNetwork(CaseTrial, WithFingerprint):
    """Real web service; the requests pretend to come from the network (neither this machine nor token by default)."""

    def setUp(self):
        CaseTrial.setUp(self)
        WithFingerprint.setUp(self)
        real = server.write_no_origin_allowed
        p = mock.patch.object(server, "write_no_origin_allowed",
                              side_effect=lambda _a, aut, j: real("203.0.113.25", aut, j))
        p.start()
        self.addCleanup(p.stop)

    def serve_with(self, auth, **options):
        m = self.engine(self.simple_check())
        m.service = {"token": "env:TRIAL_SUPERVISION_TOKEN"}
        self.port = self.serve(m, auth=auth, **options)
        self.origin = {"Origin": f"http://127.0.0.1:{self.port}"}
        return self.port


class TestServerBuiltin(ServerSeenFromTheNetwork):
    def setUp(self):
        super().setUp()
        self.serve_with(auth_builtin(self.folder))

    def connect(self, password=PASSWORD, following="/tab"):
        return call(self.port, "POST", "/auth/login",
                       {"user": "alice", "password": password, "next": following}, self.origin)

    def test_page_redirects_to_connection(self):
        code, _ = call(self.port, "GET", "/")
        self.assertEqual(code, 303)

    def test_api_responds_401(self):
        code, body = call(self.port, "GET", "/api/state")
        self.assertEqual((code, body["login"]), (401, "/auth/login"))
        self.assertEqual(call(self.port, "POST", "/api/rerun", {}, self.origin)[0], 401)

    def test_sign_in_page_open_to_all(self):
        code, body = call(self.port, "GET", "/auth/login?next=%2F")
        self.assertEqual(code, 200)
        self.assertIn(b"/auth/login", body)

    def test_connection_complete(self):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        import json
        c.request("POST", "/auth/login", json.dumps({"user": "alice", "password": PASSWORD,
                                                          "next": "//ailleurs.example/"}).encode(),
                  {**self.origin, "Content-Type": "application/json"})
        r = c.getresponse()
        body = json.loads(r.read())
        cookie = r.getheader("Set-Cookie").split(";", 1)[0]
        c.close()
        self.assertEqual((r.status, body["next"]), (200, "/"))              # no redirection to another site
        self.assertEqual(call(self.port, "GET", "/api/state", headers={"Cookie": cookie})[0], 200)
        self.assertEqual(call(self.port, "GET", "/", headers={"Cookie": cookie})[0], 200)
        code, _ = call(self.port, "POST", "/auth/logout", {}, {**self.origin, "Cookie": cookie})
        self.assertEqual(code, 200)

    def test_wrong_password(self):
        self.assertEqual(self.connect("fake")[0], 401)

    def test_sign_in_from_another_site_refused(self):
        code, _ = call(self.port, "POST", "/auth/login", {"user": "alice", "password": PASSWORD},
                          {"Origin": "https://malveillant.example"})
        self.assertEqual(code, 403)

    def test_token_always_accepted(self):
        self.assertEqual(call(self.port, "GET", "/api/state",
                                 headers={"Authorization": f"Bearer {TOKEN}"})[0], 200)


class TestServerProxy(ServerSeenFromTheNetwork):
    def setUp(self):
        super().setUp()
        # The tests come from 127.0.0.1: so it is the "proxy" here.
        self.serve_with(Authentication({"mode": "proxy", "proxies": ["127.0.0.1"]}),
                         hosts=["supervision.example"])

    def test_user_forwarded_by_proxy(self):
        headers = {"Remote-User": "alice", "Host": "supervision.example"}   # Host without port, as through Caddy
        self.assertEqual(call(self.port, "GET", "/api/state", headers=headers)[0], 200)
        code, _ = call(self.port, "POST", "/api/rerun", {},
                          {**headers, "Origin": "https://supervision.example"})
        self.assertEqual(code, 202)

    def test_no_user_refused(self):
        self.assertEqual(call(self.port, "GET", "/api/state")[0], 403)
        self.assertEqual(call(self.port, "GET", "/")[0], 403)

    def test_no_sign_in_page(self):
        self.assertEqual(call(self.port, "GET", "/auth/login", headers={"Remote-User": "alice"})[0], 404)

    def test_installable_on_a_phone(self):
        """The manifest and its icons, public, without the user (a browser fetches the manifest without the session);
        the page and the rest still need it, and another host name still gets nothing."""
        host = {"Host": "supervision.example"}
        code, manifest = call(self.port, "GET", "/static/manifest.webmanifest", headers=host)
        self.assertEqual((code, manifest["display"], manifest["start_url"]), (200, "standalone", "/"))
        for icon in manifest["icons"]:
            code, data = call(self.port, "GET", icon["src"], headers=host)
            side = int(icon["sizes"].split("x")[0])
            self.assertEqual((code, data[:8], int.from_bytes(data[16:20], "big")), (200, b"\x89PNG\r\n\x1a\n", side))
        self.assertEqual(call(self.port, "GET", "/static/app.js", headers=host)[0], 403)
        self.assertEqual(call(self.port, "GET", "/static/manifest.webmanifest", headers={"Host": "other.example"})[0], 403)
        code, page = call(self.port, "GET", "/", headers={**host, "Remote-User": "alice"})
        self.assertIn(b'<link rel="manifest" href="/static/manifest.webmanifest">', page)


class TestServerNone(ServerSeenFromTheNetwork):
    def test_everything_is_open(self):
        self.serve_with(Authentication({"mode": "none"}))
        self.assertEqual(call(self.port, "GET", "/api/state")[0], 200)

    def test_host_unknown_always_refused(self):
        self.serve_with(Authentication({"mode": "none"}))
        self.assertEqual(call(self.port, "GET", "/api/state", headers={"Host": "rebinding.example"})[0], 403)


class TestThisMachine(CaseTrial):
    def test_this_machine_without_sign_in(self):
        # No network simulation: 127.0.0.1 is this machine (icon, local tools) and stays accepted.
        port = self.serve(self.engine(self.simple_check()))
        self.assertEqual(call(port, "GET", "/api/state")[0], 200)


if __name__ == "__main__":
    unittest.main()
