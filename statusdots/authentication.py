"""Identification of the browsers. [auth] section of the configuration, setting `mode`:

  builtin (default) sign-in of statusdots itself: one account, password checked against its scrypt hash
                    (python -m statusdots --hash-password), then a signed session cookie.
  proxy             behind a proxy that identifies (Caddy, nginx, Traefik + Authelia, Authentik…): the user is read
                    from a header (Remote-User), accepted only when it comes from a declared proxy address;
                    otherwise the request is refused.
  none              no identification (warning at startup when the service listens on the network).

Always accepted, whatever the mode: the programs of this machine itself that talk to the service directly
(see from_this_machine; not the requests relayed by a reverse proxy running on it), and the programs that present the
shared token ("Authorization: Bearer", see server.write_no_origin_allowed).

  [auth]
  mode = "builtin"
  user = "admin"                              # builtin: account name
  password = "file:/etc/statusdots/pwd"       # builtin: reference to the HASH (never the password)
  duration_session = 168                      # builtin: hours (7 days)
  secure_cookie = false                       # builtin: true when the service is only reached over HTTPS
  header = "Remote-User"                      # proxy
  proxies = ["192.0.2.10"]                    # proxy: addresses or networks (CIDR) of the trusted proxies
"""
import hashlib
import hmac
import http.cookies
import ipaddress
import logging
import os
import re
import secrets
import threading
import time
from pathlib import Path

from . import tokens

MODES = ("builtin", "proxy", "none")
COOKIE = "statusdots_session"
NAME_VALID = re.compile(r"^[A-Za-z0-9._@-]{1,64}$")
ATTEMPTS_MAX, WIN, BLOCKING = 5, 600, 900      # 5 failures in 10 min: address blocked for 15 min
# Headers that a reverse proxy adds to the requests it relays (Caddy, Traefik and Apache add some by default).
RELAY_HEADERS = ("Forwarded", "X-Forwarded-For", "X-Forwarded-Host", "X-Forwarded-Proto", "X-Real-IP", "Via")
LOCAL_NAMES = ("127.0.0.1", "localhost", "[::1]")
SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1}
MEMORY_MAX = 64 * 1024 * 1024
log = logging.getLogger(__name__)


def make_hash(password):
    """scrypt hash "scrypt$n$r$p$salt$hash" (hex) to put in the secret named by password."""
    selection = secrets.token_bytes(16)
    e = hashlib.scrypt(password.encode("utf-8"), salt=selection, maxmem=MEMORY_MAX, dklen=32, **SCRYPT)
    return f"scrypt${SCRYPT['n']}${SCRYPT['r']}${SCRYPT['p']}${selection.hex()}${e.hex()}"


def verify(password, fingerprint):
    try:
        name, n, r, p, selection, expected = fingerprint.split("$")
        if name != "scrypt":
            return False
        expected = bytes.fromhex(expected)
        computed = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(selection), n=int(n), r=int(r),
                                 p=int(p), maxmem=MEMORY_MAX, dklen=len(expected))
    except (ValueError, TypeError, AttributeError):
        return False
    return hmac.compare_digest(computed, expected)


def is_local(address):
    return address in ("127.0.0.1", "::1") or address.startswith("::ffff:127.")


def from_this_machine(address, headers, port):
    """Request of a program of this machine talking to the service directly: local address, Host 127.0.0.1,
    localhost or [::1], and none of the headers a reverse proxy adds. A request relayed by a proxy that runs on this
    machine also comes from 127.0.0.1: counted as local, anyone who reaches the proxy would skip the sign-in."""
    if not is_local(address) or any(headers.get(h) for h in RELAY_HEADERS):
        return False
    host = (headers.get("Host") or "").lower()
    return host in {f"{n}:{port}" for n in LOCAL_NAMES} or (port == 80 and host in LOCAL_NAMES)


def next_safe(following):
    """Page to return to after signing in: a path of this service only (no redirection to another site)."""
    if isinstance(following, str) and following.startswith("/") and not following.startswith("//") and "\\" not in following:
        return following
    return "/"


class Authentication:
    def __init__(self, settings=None, folder=None, params_secrets=None):
        r = dict(settings or {})
        self.mode = r.get("mode", "builtin")
        if self.mode not in MODES:
            raise ValueError(f"[auth] mode : {self.mode!r} (possibles : {', '.join(MODES)})")
        self.user = r.get("user", "admin")
        if not NAME_VALID.match(self.user):
            raise ValueError("[auth] user : lettres, chiffres, . _ @ - seulement")
        self.password_ref = r.get("password")
        self.duration = int(float(r.get("duration_session", 168)) * 3600)
        self.secure = bool(r.get("secure_cookie", False))
        self.header = r.get("header", "Remote-User")
        self.proxies = [ipaddress.ip_network(m, strict=False) for m in r.get("proxies", [])]
        if self.mode == "proxy" and not self.proxies:
            raise ValueError("[auth] mode proxy : liste « proxies » vide (adresses des mandataires de confiance)")
        self._secrets = params_secrets or {}
        self._folder = Path(folder) if folder else None
        self._key = None
        self._failures, self._blocked, self._lock = {}, {}, threading.Lock()

    # --- startup ---------------------------------------------------------------------------------------------
    def warnings(self, listen):
        """Messages to log at startup (risky or incomplete configuration)."""
        network = not is_local(listen) and listen != "localhost"
        if self.mode == "none" and network:
            return [f"[auth] mode « none » et écoute sur {listen} : tout appareil du réseau peut consulter et agir"]
        if self.mode == "builtin" and network and not self.password_ref:
            return ["[auth] password absent : les navigateurs du réseau sont refusés "
                    "(python -m statusdots --hash-password)"]
        return []

    # --- identification of a request ------------------------------------------------------------------------
    def identifier(self, address, headers):
        """User recognized for this request (browser), or None."""
        if self.mode == "none":
            return "anonymous"
        if self.mode == "proxy":
            if not self.from_proxy(address):
                return None
            value = (headers.get(self.header) or "").strip()
            return value if value and NAME_VALID.match(value) else None
        return self._session(headers.get("Cookie", ""))

    def from_proxy(self, address):
        """Does the request come from one of the declared proxies (`proxies`)?"""
        try:
            ip = ipaddress.ip_address(address.removeprefix("::ffff:") if address.startswith("::ffff:") else address)
        except ValueError:
            return False
        return any(ip in network for network in self.proxies)

    # --- builtin mode: password and sessions -----------------------------------------------------------------
    def _fingerprint(self):
        if not self.password_ref:
            return None
        value = tokens.read(self.password_ref, self._secrets)
        if value and not value.startswith("scrypt$"):
            log.error("[auth] password doit désigner une empreinte scrypt (--hash-password), "
                      "pas un mot de passe en clair : connexion impossible")
            return None
        return value

    def _session_key(self):
        """Signing key of the cookies, created once in the data folder (restricted rights)."""
        if self._key is None:
            if self._folder is None:
                self._key = secrets.token_bytes(32)
            else:
                f = self._folder / "session.cle"
                try:
                    self._key = bytes.fromhex(f.read_text(encoding="ascii").strip())
                except (OSError, ValueError):
                    self._key = secrets.token_bytes(32)
                    f.write_text(self._key.hex(), encoding="ascii")
                    try:
                        os.chmod(f, 0o600)
                    except OSError:
                        pass
        return self._key

    def _signature(self, user, expire, fingerprint):
        # The hash is part of the signature: changing the password closes all sessions.
        return hmac.new(self._session_key(), f"{user}.{expire}.{fingerprint}".encode(), hashlib.sha256).hexdigest()

    def _session(self, cookies):
        try:
            jar = http.cookies.SimpleCookie(cookies)
        except http.cookies.CookieError:
            return None
        if COOKIE not in jar:
            return None
        parts = jar[COOKIE].value.rsplit(".", 2)     # the name may contain dots: read from the right
        if len(parts) != 3:
            return None
        user, expire, signature = parts
        fingerprint = self._fingerprint()
        if not (fingerprint and user == self.user and expire.isdigit() and int(expire) > time.time()):
            return None
        return user if hmac.compare_digest(signature, self._signature(user, expire, fingerprint)) else None

    def _cookie(self, value, max_age):
        attributes = f"{COOKIE}={value}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}"
        return attributes + ("; Secure" if self.secure else "")

    def connect(self, address, user, password):
        """(HTTP code, message, Set-Cookie header or None). Repeated failures: address blocked for a while."""
        now = time.time()
        too_many = 429, "Trop d'essais : réessayez dans quelques minutes.", None
        fingerprint = self._fingerprint()
        if fingerprint is None:
            return 503, "Aucun mot de passe configuré ([auth] password).", None
        with self._lock:
            self._forget_old(now)
            if now < self._blocked.get(address, 0):
                return too_many
            failures = self._failures.setdefault(address, [])
            if len(failures) >= ATTEMPTS_MAX:      # attempts still being checked at the same time
                return too_many
            failures.append(now)                   # counted before the check, removed if it succeeds
        good_name = hmac.compare_digest(str(user).encode(), self.user.encode())
        good_password = verify(str(password), fingerprint)    # computed even when the name is wrong (same duration)
        if not (good_name and good_password):
            with self._lock:
                if len(self._failures.get(address, [])) >= ATTEMPTS_MAX:
                    self._blocked[address] = time.time() + BLOCKING
            log.warning("Connexion refusée depuis %s", address)
            return 401, "Nom ou mot de passe incorrect.", None
        with self._lock:
            self._failures.pop(address, None)
            self._blocked.pop(address, None)
        expire = str(int(now) + self.duration)
        value = f"{self.user}.{expire}.{self._signature(self.user, expire, fingerprint)}"
        log.info("Connexion de %s depuis %s", self.user, address)
        return 200, "ok", self._cookie(value, self.duration)

    def _forget_old(self, now):
        """Failures older than WIN and finished blockings are forgotten (call with the lock held)."""
        for address in list(self._failures):
            self._failures[address] = [t for t in self._failures[address] if now - t < WIN]
            if not self._failures[address]:
                del self._failures[address]
        for address in [a for a, until in self._blocked.items() if until <= now]:
            del self._blocked[address]

    def disconnect(self):
        return self._cookie("", 0)
