"""Relais entre postes : contrôles distant et battement, signe de vie reçu par le serveur."""
import hmac
import threading
from types import SimpleNamespace

from statusdots.registre import Route

from . import battement, distant
from .abonnement import Abonnement
from .postes import Postes, relancer_serveurs, relayer_action


def routes(moteur, postes, jeton):
    def recevoir(req):
        # Route publique (le poste joint le serveur par son adresse IP) : le jeton suffit, il n'est jamais dans une page web.
        fourni = req.entetes.get("Authorization", "").removeprefix("Bearer ")
        if not jeton or not hmac.compare_digest(fourni.encode(), jeton.encode()):
            return 401, {"erreur": "jeton absent ou incorrect"}
        c = req.corps(maximum=200_000)
        postes.recevoir(str(c["poste"])[:100], c.get("resume") or {})
        return moteur.etat()
    return [Route("POST", "/api/battement", recevoir, public=True)]


def creer(ctx):
    moteur, svc = ctx.moteur, ctx.moteur.service
    postes = Postes(moteur)
    jeton = None
    if any(c["type"] == "battement" for c in moteur.controles):
        jeton = ctx.secrets.lire(svc.get("jeton", "SUPERVISION_JETON"), svc)
    distants = [c for c in moteur.controles if c["type"] == "distant"]
    if distants:
        moteur.sur_relance_complete.append(
            lambda: threading.Thread(target=relancer_serveurs, args=(moteur, distants), daemon=True).start())
        moteur.relais_actions.append(lambda tache: relayer_action(moteur, tache))
    # Flux d'événements de chaque serveur (abonnement.py) : son état arrive en direct entre deux signes de vie.
    moteur.abonnements_serveur = {}
    for c in distants:
        url = c["url"].rstrip("/")
        if c.get("flux", True) and url not in moteur.abonnements_serveur:
            moteur.abonnements_serveur[url] = Abonnement(
                url, lambda c=c: ctx.secrets.lire(c.get("jeton", "SUPERVISION_JETON"), c),
                lambda url=url: moteur.relancer(lambda x: x["type"] == "distant" and x["url"].rstrip("/") == url),
                ca=c.get("ca"))
    abonnements = list(moteur.abonnements_serveur.values())
    return {"controles": {"distant": distant,
                          "battement": SimpleNamespace(controler=lambda p, c: battement.controler(p, c, postes))},
            "routes": routes(moteur, postes, jeton),
            "demarrer": lambda: [a.demarrer() for a in abonnements],
            "arreter": lambda redemarrage: [a.arreter() for a in abonnements]}
