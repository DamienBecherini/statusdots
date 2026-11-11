"""Services locaux : programmes déclarés par [[service_local]], lancés et arrêtés depuis la page."""
from urllib.parse import unquote

from statusdots.registre import Route

from . import service


def routes(services):
    """GET /api/services             états de tous les services (vérifiés en parallèle)
       GET /api/services?etat=0      liste déclarée seulement (id, nom, url), sans rien vérifier : immédiat
       GET /api/services/<id>        état d'un service : la page affiche chaque module dès que le sien répond
       POST /api/services/<id>/demarrer | arreter"""
    def liste(req):
        if req.parametres.get("etat") == ["0"]:
            return [{"id": s.id, "nom": s.p.get("nom", s.id), "url": s.p["url"]} for s in services.values()]
        return service.etats(services.values())

    def un(req):
        s = services.get(unquote(req.chemin.removeprefix("/api/services/")))
        return s.etat() if s else (404, {"erreur": "service inconnu"})

    def commande(req):
        ident, _, action = req.chemin.removeprefix("/api/services/").partition("/")
        s = services.get(unquote(ident))
        if not s or action not in ("demarrer", "arreter"):
            return 404, {"erreur": "service inconnu"}
        return s.demarrer() if action == "demarrer" else s.arreter()
    return [Route("GET", "/api/services", liste),
            Route("GET", "/api/services/", un, prefixe=True),
            Route("POST", "/api/services/", commande, prefixe=True)]


def creer(ctx):
    return {"routes": routes(service.creer({"service_local": ctx.config}, ctx.dossier))}
