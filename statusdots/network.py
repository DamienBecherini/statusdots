"""Requêtes HTTP(S) des contrôles réseau.

Les services du homelab (Proxmox, Syncthing) ont des certificats auto-signés. Plutôt que de couper
toute vérification, on peut épingler le certificat : `empreinte` = SHA-256 du certificat attendu
(hexadécimal, deux-points facultatifs ; donné par `openssl x509 -noout -fingerprint -sha256`).
Sans empreinte, le certificat n'est pas vérifié (réseau local de confiance).

Box qui répond à la place du site (contrôle parental, horaires d'accès : la box intercepte la connexion
de l'appareil bloqué) : `Bloque`, pour que la pastille dise « bloqué par la box » au lieu de « répond » ou
d'« injoignable ». Chaque box a ses propres signes : section [reseau] de la configuration,
box = ["nom présent dans son certificat", "adresse IP"]. Une adresse IP est reconnue dans le certificat ou
comme adresse qui répond à la connexion. Liste vide (défaut) : pas de détection.
Une box surveillée par un nom local doit l'être par son adresse IP, ou avoir ce nom dans la liste.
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

_box = ()  # noms et adresses IP de la section [reseau] box
MESSAGE_BOX = "la box répond à sa place (contrôle parental ou horaires d'accès à Internet de cet appareil ?)"


def configure_box(marks):
    """À appeler au démarrage avec la liste [reseau] box."""
    global _box
    _box = tuple(s for s in (str(m).strip().lower() for m in marks or ()) if s)


def mentions_box(text):
    """Le texte (message d'erreur d'un autre outil, nom d'hôte) cite-t-il un signe de la box ?"""
    t = text.lower()
    return any(m in t for m in _box)


class Blocked(Unavailable):
    """La box répond à la place du site demandé."""


def _ip(text):
    try:
        return ipaddress.ip_address(text)
    except ValueError:
        return None


def _is_the_box(host, pair, last=None):
    """La box répond (adresse `pair`, certificat `der`) alors qu'on demande un site d'Internet, pas la box elle-même."""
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
            return True  # adresse qui répond, texte du certificat, ou champ iPAddress du certificat
    return False


def _verify_box(host, port, timeout):
    """Après un certificat refusé : est-ce celui de la box ? (connexion sans vérification, juste pour le lire)"""
    if not _box:
        return False
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    try:
        with ctx.wrap_socket(socket.create_connection((host, port), timeout=timeout), server_hostname=host) as s:
            return _is_the_box(host, s.getpeername()[0], s.getpeercert(binary_form=True))
    except OSError:
        return False


def fetch(url, headers=None, body=None, fingerprint=None, timeout=15, method=None, details=None):
    """(code, octets du corps, durée en s). Lève Indisponible si le service ne répond pas.
    infos : dict rempli avec « expire » (epoch de fin du certificat HTTPS, s'il a été vérifié) et
    « entetes » (en-têtes de la réponse, noms en minuscules)."""
    u = urllib.parse.urlsplit(url)
    if u.scheme == "https":
        ctx = ssl.create_default_context()
        if fingerprint is not None or u.hostname.replace(".", "").isdigit():
            # Adresse IP ou certificat épinglé : pas de vérification par les autorités (auto-signé).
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
        except ssl.SSLCertCheckError as e:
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


def json_api(url, headers=None, body=None, fingerprint=None, timeout=15):
    """Réponse JSON d'une API ; code HTTP autre que 2xx → Indisponible."""
    code, content, _ = fetch(url, headers, body, fingerprint, timeout)
    if not 200 <= code < 300:
        raise Unavailable(f"{url} : HTTP {code} {content[:200].decode('utf-8', 'replace')}")
    return json.loads(content)
