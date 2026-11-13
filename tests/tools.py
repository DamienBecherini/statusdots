"""Outils communs aux tests : contrôle programmable, moteur sur dossier temporaire, service web réel sur un port libre.

Bibliothèque standard seulement, pour tourner aussi bien sur le PC que dans le conteneur du serveur :
    python -m unittest discover -s tests -t .
"""
import http.client
import json
import logging
import socket
import tempfile
import threading
import unittest
from pathlib import Path

from statusdots import server
from statusdots.model import Unavailable, Result
from statusdots.engine import Engine

logging.disable(logging.CRITICAL)  # les échecs provoqués exprès par les tests ne doivent pas encombrer la sortie


class CheckTrial:
    """Se comporte comme un module de contrôle ; le test choisit ce qu'il renvoie ou l'exception qu'il lève."""

    def __init__(self):
        self.results, self.error = [], None

    def check(self, _params, _ctx):
        if self.error:
            raise self.error
        return list(self.results)


def result(state="ok", key="essai/un", title="Un", value="value", **others):
    return Result(key, title, state, value, **others)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def call(port, method, path, body=None, headers=None):
    """Requête HTTP réelle ; renvoie (code, JSON décodé ou octets bruts)."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    data = None if body is None else json.dumps(body).encode("utf-8")
    connection.request(method, path, body=data, headers=headers or {})
    response = connection.getresponse()
    raw = response.read()
    connection.close()
    try:
        return response.status, json.loads(raw)
    except ValueError:
        return response.status, raw


class RegistryTrial:
    """Remplace les modules réels par les contrôles programmables du test."""

    def __init__(self, types, routes):
        self.types, self._routes = types, routes

    def check(self, type_):
        if type_ not in self.types:
            raise Unavailable(f"type inconnu : {type_}")
        return self.types[type_], None

    def routes(self):
        return list(self._routes)

    def pages(self):
        return []

    def page_file(self, _ident, _name):
        return None


class CaseTrial(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.check = CheckTrial()
        self.other_check = CheckTrial()
        self.routes = []                # routes des modules, à compléter avant servir()

    def engine(self, *checks, service=None):
        return Engine({"service": service or {}, "check": list(checks)}, self.folder,
                      RegistryTrial({"trial": self.check, "other": self.other_check}, self.routes))

    def simple_check(self, **others):
        return {"type": "trial", "group": "Groupe", "interval": 10, **others}

    def serve(self, engine, **options):
        """Lance le vrai service web sur un port libre ; renvoie le port."""
        port = free_port()
        httpd = server.create(engine, port, **options)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return port
