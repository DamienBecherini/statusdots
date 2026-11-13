"""Tâches de la page Nouvel onglet (taches.json dans le dossier de données)."""
from statusdots.registry import Route

from .service import Tasks


def routes(tasks):
    def write_(req):
        parts = req.path.split("/")         # /api/taches, /api/taches/<id>, /api/taches/<id>/supprimer
        body = req.body()
        if len(parts) == 3:
            return tasks.add(body.get("text", ""))
        if len(parts) == 4:
            return tasks.modify(parts[3], body.get("text"), body.get("done"))
        if len(parts) == 5 and parts[4] == "delete":
            return tasks.delete(parts[3])
        return 404, {"error": "not_found"}
    return [Route("GET", "/api/tasks", lambda _req: tasks.list()), Route("POST", "/api/tasks", write_),
            Route("POST", "/api/tasks/", write_, prefix=True)]


def create(ctx):
    return {"routes": routes(Tasks(ctx.folder / "tasks.json"))}
