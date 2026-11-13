"""Indicateur d'accès à Internet de la page Nouvel onglet."""
from statusdots.registry import Route

from .service import Connection


def routes(connection):
    return [Route("GET", "/api/connection", lambda _req: connection.state())]


def create(_ctx):
    return {"routes": routes(Connection())}
