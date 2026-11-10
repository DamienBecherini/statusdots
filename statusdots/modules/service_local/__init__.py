"""Services locaux : programmes déclarés par [[service_local]], lancés et arrêtés depuis la page."""
from urllib.parse import unquote

from statusdots.registre import Route

from . import service


def routes(services):
    def commande(req):
        ident, _, action = req.chemin.removeprefix("/api/services/").partition("/")
        s = services.get(unquote(ident))
        if not s or action not in ("demarrer", "arreter"):
            return 404, {"erreur": "service inconnu"}
        return s.demarrer() if action == "demarrer" else s.arreter()
    return [Route("GET", "/api/services", lambda _req: [s.etat() for s in services.values()]),
            Route("POST", "/api/services/", commande, prefixe=True)]


def creer(ctx):
    return {"routes": routes(service.creer({"service_local": ctx.config}, ctx.dossier))}
