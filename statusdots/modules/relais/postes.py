"""Signes de vie reçus par le serveur, relance des serveurs et relais des actions, côté PC."""
import json
import logging
import time

from statusdots import jetons
from statusdots.modele import Indisponible
from statusdots.reseau import json_api

log = logging.getLogger(__name__)


def _autorisation(distant):
    """En-tête du jeton partagé avec le serveur (le même que le signe de vie) : le serveur refuse un POST
    venu du réseau sans lui."""
    jeton = jetons.lire(distant.get("jeton", "SUPERVISION_JETON"), distant)
    return {"Authorization": f"Bearer {jeton}"} if jeton else {}


class Postes:
    def __init__(self, moteur):
        self.moteur = moteur
        self.fichier = moteur.dossier / "battements.json"
        self.verrou = moteur.verrou
        self.battements = {}            # poste → {"t": horodatage, "resume": …}
        try:
            self.battements = json.loads(self.fichier.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass

    def recevoir(self, poste, resume):
        with self.verrou:
            self.battements[poste] = {"t": time.time(), "resume": resume}
            if not getattr(self.moteur, "fige", False):
                tmp = self.fichier.with_suffix(".tmp")
                tmp.write_text(json.dumps(self.battements, ensure_ascii=False), encoding="utf-8")
                tmp.replace(self.fichier)
        # Les contrôles « battement » sont relancés pour que l'état reçu s'affiche tout de suite.
        self.moteur.relancer(lambda c: c["type"] == "battement")


def relancer_serveurs(moteur, distants):
    """Relance complète sur le PC : le serveur relance aussi les siens, puis on relit son état une fois ses mesures faites."""
    for c in distants:
        try:
            json_api(c["url"].rstrip("/") + "/api/relancer", _autorisation(c), corps={}, timeout=5)
        except Indisponible as e:
            log.warning("Relance du serveur %s impossible : %s", c["url"], e)
    for attente in (15, 45):  # les contrôles ssh du serveur prennent quelques secondes, les sites plus
        time.sleep(attente)
        moteur.relancer(lambda c: c["type"] == "distant")


def relayer_action(moteur, tache):
    """Bouton d'une pastille relayée du serveur : le clic lui est transmis ; il ne lance que ses actions déclarées. None si ce n'en est pas un."""
    with moteur.verrou:
        distant = next((moteur.controles[r["source"]] for r in moteur.resultats.values()
                        if ((r.get("donnees") or {}).get("action_serveur") or {}).get("tache") == tache), None)
    if distant is None:
        return None
    try:
        json_api(distant["url"].rstrip("/") + "/api/action", _autorisation(distant), corps={"tache": tache},
                 timeout=30)
    except Indisponible as e:
        raise ValueError(f"lancement impossible sur le serveur : {e}") from e
    log.info("Action « %s » relayée au serveur", tache)
    moteur.relancer(lambda c: c["type"] == "distant")
    return {"ok": True, "serveur": True}
