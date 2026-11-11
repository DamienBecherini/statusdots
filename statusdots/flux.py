"""Flux d'événements du service (SSE, GET /api/flux?sujets=etat,onglet,…) : les pages reçoivent les changements
au lieu d'interroger le service en boucle.

Chaque sujet a une fonction qui fournit son état complet (ex. « etat » : celui de /api/etat). Un abonné reçoit
l'état de chaque sujet demandé à la connexion, puis chaque fois que ce contenu change. Le contenu est comparé
(empreinte, sans les champs volatils comme l'heure de génération) : un signal sans vrai changement n'envoie rien,
et un changement qui ne passe par aucun signal (pastille qui vieillit et devient grise) part au plus tard au
réveil suivant (25 s, comme le ping). Pas de file d'attente : un abonné lent ou reconnecté reçoit l'état actuel.

Qui signale : le moteur après chaque mesure et chaque action (« etat »), le service à l'enregistrement des
réglages (« onglet »), les modules pour leurs propres sujets (ex. « ia »).

Conventions communes des flux SSE du projet : messages nommés (`event:` = sujet), `id:` croissant, `retry:`
donné à la connexion, commentaire `: ping` après 25 s de silence, état complet à chaque connexion.
"""
import hashlib
import json
import logging
import threading

log = logging.getLogger(__name__)
PING = 25           # secondes de silence avant un ping (et réévaluation de tous les sujets)
MAX_ABONNES = 20    # au-delà, refus (503) : chaque abonné occupe un fil du service


class Flux:
    def __init__(self):
        self.cond = threading.Condition()
        self.sources = {}           # sujet -> (fournir, champs ignorés pour la comparaison)
        self.numero = 0             # augmente à chaque signal
        self.abonnes = 0

    def sujet(self, nom, fournir, ignorer=()):
        self.sources[nom] = (fournir, tuple(ignorer))

    def signaler(self, nom=None):
        """Le contenu d'un sujet a (peut-être) changé : réveille les abonnés, qui comparent avant d'envoyer."""
        with self.cond:
            self.numero += 1
            self.cond.notify_all()

    def attendre(self, numero, delai=PING):
        """Attend un signal postérieur à `numero` (au plus `delai` s). -> (nouveau numéro, signalé ?)"""
        with self.cond:
            self.cond.wait_for(lambda: self.numero != numero, delai)
            return self.numero, self.numero != numero

    def fournir(self, nom):
        fournir, ignorer = self.sources[nom]
        d = fournir()
        comparable = {k: v for k, v in d.items() if k not in ignorer} if isinstance(d, dict) else d
        empreinte = hashlib.sha1(json.dumps(comparable, sort_keys=True, ensure_ascii=False, default=str)
                                 .encode()).hexdigest()
        return d, empreinte

    def entrer(self):
        with self.cond:
            if self.abonnes >= MAX_ABONNES:
                return False
            self.abonnes += 1
            return True

    def sortir(self):
        with self.cond:
            self.abonnes -= 1


def message(evenement, donnees, numero):
    return (f"id: {numero}\nevent: {evenement}\ndata: "
            + json.dumps(donnees, ensure_ascii=False, separators=(",", ":")) + "\n\n")


def diffuser(flux, sujets, ecrire, arret=None, ping=PING):
    """Boucle d'un abonné : `ecrire(texte)` envoie au client (lève OSError quand il est parti).
    `arret` (threading.Event, facultatif) et `ping` : pour les essais."""
    envoyes, id_ = {}, 0
    numero = flux.numero
    ecrire("retry: 5000\n\n")
    while arret is None or not arret.is_set():
        parties = []
        for s in sujets:
            try:
                d, empreinte = flux.fournir(s)
            except Exception:                            # un sujet en panne ne coupe pas les autres
                log.exception("Flux : sujet %s indisponible", s)
                continue
            if envoyes.get(s) != empreinte:
                envoyes[s] = empreinte
                id_ += 1
                parties.append(message(s, d, id_))
        if parties:
            ecrire("".join(parties))
        numero, signale = flux.attendre(numero, ping)
        if not signale:
            ecrire(": ping\n\n")


def lire_sse(reponse, recevoir):
    """Côté client : lit un flux SSE ligne à ligne (réponse HTTP itérable) ; recevoir(evenement, donnees JSON)
    à chaque message, recevoir("ping", None) à chaque commentaire. Renvoie le `retry` conseillé (s) ou None."""
    evenement, donnees, retry = "message", [], None
    for brut in reponse:
        ligne = brut.decode("utf-8").rstrip("\r\n")
        if not ligne:
            if donnees:
                recevoir(evenement, json.loads("\n".join(donnees)))
            evenement, donnees = "message", []
        elif ligne.startswith(":"):
            recevoir("ping", None)
        else:
            champ, _, valeur = ligne.partition(":")
            valeur = valeur.removeprefix(" ")
            if champ == "event":
                evenement = valeur
            elif champ == "data":
                donnees.append(valeur)
            elif champ == "retry" and valeur.isdigit():
                retry = int(valeur) / 1000
    return retry
