"""Tools shared by the tests: programmable check, engine on a temporary folder, real web service on a free port.

Standard library only, to run on the PC as well as in the container of the server:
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

logging.disable(logging.CRITICAL)  # the failures caused on purpose by the tests must not clutter the output


class CheckTrial:
    """Behaves like a check module; the test chooses what it returns or the exception it raises."""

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
    """Real HTTP request; returns (code, decoded JSON or raw bytes)."""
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
    """Replaces the real modules by the programmable checks of the test."""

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

    def data_files(self):
        return []


class CaseTrial(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.check = CheckTrial()
        self.other_check = CheckTrial()
        self.routes = []                # routes of the modules, to complete before serve()

    def engine(self, *checks, service=None):
        return Engine({"service": service or {}, "check": list(checks)}, self.folder,
                      RegistryTrial({"trial": self.check, "other": self.other_check}, self.routes))

    def simple_check(self, **others):
        return {"type": "trial", "group": "Groupe", "interval": 10, **others}

    def serve(self, engine, **options):
        """Starts the real web service on a free port; returns the port."""
        port = free_port()
        httpd = server.create(engine, port, **options)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return port
