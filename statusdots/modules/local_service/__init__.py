"""Local services: programs declared by [[local_service]], started and stopped from the page."""
from urllib.parse import unquote

from statusdots.registry import Route

from . import service


def routes(services):
    """GET /api/services             states of all services (checked in parallel)
       GET /api/services?state=0     declared list only (id, name, url), nothing checked: immediate
       GET /api/services/<id>        state of one service: the page shows each module as soon as its own answers
       POST /api/services/<id>/start | stop"""
    def items(req):
        if req.params.get("state") == ["0"]:
            return [{"id": s.id, "name": s.p.get("name", s.id), "url": s.p["url"]} for s in services.values()]
        return service.states(services.values())

    def one(req):
        s = services.get(unquote(req.path.removeprefix("/api/services/")))
        return s.state() if s else (404, {"error": "service inconnu"})

    def command(req):
        ident, _, action = req.path.removeprefix("/api/services/").partition("/")
        s = services.get(unquote(ident))
        if not s or action not in ("start", "stop"):
            return 404, {"error": "service inconnu"}
        return s.start() if action == "start" else s.stop()
    return [Route("GET", "/api/services", items),
            Route("GET", "/api/services/", one, prefix=True),
            Route("POST", "/api/services/", command, prefix=True)]


def create(ctx):
    return {"routes": routes(service.create({"local_service": ctx.config}, ctx.folder))}
