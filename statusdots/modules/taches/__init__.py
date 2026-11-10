"""Tâches de la page Nouvel onglet (taches.json dans le dossier de données)."""
from statusdots.registre import Route

from .service import Taches


def routes(taches):
    def ecrire_(req):
        parties = req.chemin.split("/")         # /api/taches, /api/taches/<id>, /api/taches/<id>/supprimer
        corps = req.corps()
        if len(parties) == 3:
            return taches.ajouter(corps.get("texte", ""))
        if len(parties) == 4:
            return taches.modifier(parties[3], corps.get("texte"), corps.get("fait"))
        if len(parties) == 5 and parties[4] == "supprimer":
            return taches.supprimer(parties[3])
        return 404, {"erreur": "introuvable"}
    return [Route("GET", "/api/taches", lambda _req: taches.lister()), Route("POST", "/api/taches", ecrire_),
            Route("POST", "/api/taches/", ecrire_, prefixe=True)]


def creer(ctx):
    return {"routes": routes(Taches(ctx.dossier / "taches.json"))}
