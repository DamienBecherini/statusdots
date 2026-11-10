"""Indicateur d'accès à Internet de la page Nouvel onglet."""
from statusdots.registre import Route

from .service import Connexion


def routes(connexion):
    return [Route("GET", "/api/connexion", lambda _req: connexion.etat())]


def creer(_ctx):
    return {"routes": routes(Connexion())}
