"""HTTP(S) requests of the network checks.

The services of the homelab (Proxmox, Syncthing) have self-signed certificates. Rather than turning off every
check, the certificate can be pinned: `fingerprint` = SHA-256 of the expected certificate (hexadecimal, colons
optional; given by `openssl x509 -noout -fingerprint -sha256`). Without fingerprint, the certificate is not
checked (trusted local network).

Router (box) answering instead of the site (parental control, access hours: the box intercepts the connection of
the blocked device): `Blocked`, so that the dot says « bloqué par la box » instead of « répond » or
« injoignable ». Each box has its own signs: [network] section of the configuration,
box = ["name found in its certificate", "IP address"]. An IP address is recognized in the certificate or as the
address answering the connection. Empty list (default): no detection.
A box watched by a local name must be watched by its IP address, or have this name in the list.
"""
import hashlib
import http.client
import ipaddress
import json
import socket
import ssl
import time
import urllib.parse

from .model import Unavailable

_box = ()  # names and IP addresses of the [network] box section
MESSAGE_BOX = "la box répond à sa place (contrôle parental ou horaires d'accès à Internet de cet appareil ?)"


def configure_box(marks):
    """To call at startup with the [network] box list."""
    global _box
    _box = tuple(s for s in (str(m).strip().lower() for m in marks or ()) if s)


def mentions_box(text):
    """Does the text (error message of another tool, host name) mention a sign of the box?"""
    t = text.lower()
    return any(m in t for m in _box)


class Blocked(Unavailable):
    """The box answers instead of the requested site."""


def _ip(text):
    try:
        return ipaddress.ip_address(text)
    except ValueError:
        return None


def _is_the_box(host, pair, last=None):
    """The box answers (address `pair`, certificate `der`) while a site of the Internet is requested, not the box itself."""
    target = _ip(host)
    if not _box or (target and target.is_private) or mentions_box(host):
        return False
    last = last or b""
    last_bottom = last.lower()
    for m in _box:
        ip = _ip(m)
        if ip is None:
            if m.encode() in last_bottom:
                return True
        elif _ip(pair) == ip or m.encode() in last_bottom or bytes([0x87, len(ip.packed)]) + ip.packed in last:
            return True  # answering address, text of the certificate, or iPAddress field of the certificate
    return False


def _verify_box(host, port, timeout):
    """After a refused certificate: is it the one of the box? (connection without verification, only to read it)"""
    if not _box:
        return False
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    try:
        with ctx.wrap_socket(socket.create_connection((host, port), timeout=timeout), server_hostname=host) as s:
            return _is_the_box(host, s.getpeername()[0], s.getpeercert(binary_form=True))
    except OSError:
        return False


def fetch(url, headers=None, body=None, fingerprint=None, timeout=15, method=None, details=None, ca=None):
    """(code, bytes of the body, duration in s). Raises Unavailable when the service does not answer.
    ca: certificate of the authority that signed the one of the service (HTTPS with a local authority).
    info: dict filled with "expires" (epoch of the end of the HTTPS certificate, when it was checked) and
    "headers" (headers of the response, lowercase names)."""
    u = urllib.parse.urlsplit(url)
    if u.scheme == "https":
        ctx = ssl.create_default_context(cafile=ca)
        if fingerprint is not None or u.hostname.replace(".", "").isdigit():
            # IP address or pinned certificate: no check by the authorities (self-signed).
            ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
        conn = http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=timeout, context=ctx)
    else:
        conn = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=timeout)
    path = u.path or "/"
    if u.query:
        path += "?" + u.query
    start = time.time()
    try:
        try:
            conn.connect()
        except ssl.SSLCertVerificationError as e:
            if _verify_box(u.hostname, u.port or 443, timeout):
                raise Blocked(f"{u.hostname} : {MESSAGE_BOX}") from e
            raise
        if _box and _is_the_box(u.hostname, conn.sock.getpeername()[0],
                                conn.sock.getpeercert(binary_form=True) if u.scheme == "https" else None):
            raise Blocked(f"{u.hostname} : {MESSAGE_BOX}")
        if fingerprint is not None:
            received = hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest()
            if received != fingerprint.replace(":", "").lower():
                raise Unavailable(f"{u.hostname} : certificat inattendu (empreinte {received[:16]}…)")
        if details is not None and u.scheme == "https" and ctx.verify_mode != ssl.CERT_NONE:
            details["expire"] = ssl.cert_time_to_seconds(conn.sock.getpeercert()["notAfter"])
        data = json.dumps(body).encode() if body is not None else None
        h = {"User-Agent": "supervision", **(headers or {})}
        if data is not None:
            h["Content-Type"] = "application/json"
        conn.request(method or ("POST" if data is not None else "GET"), path, data, h)
        r = conn.getresponse()
        if details is not None:
            details["headers"] = {k.lower(): v for k, v in r.getheaders()}
        return r.status, r.read(), time.time() - start
    except (OSError, http.client.HTTPException) as e:
        raise Unavailable(f"{u.hostname} injoignable : {e}") from e
    finally:
        conn.close()


def json_api(url, headers=None, body=None, fingerprint=None, timeout=15, ca=None):
    """JSON response of an API; HTTP code other than 2xx → Unavailable."""
    code, content, _ = fetch(url, headers, body, fingerprint, timeout, ca=ca)
    if not 200 <= code < 300:
        raise Unavailable(f"{url} : HTTP {code} {content[:200].decode('utf-8', 'replace')}")
    return json.loads(content)
