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
MAX_SUBSCRIBERS = 20    # au-delà, refus (503) : chaque abonné occupe un fil du service


class EventBus:
    def __init__(self):
        self.cond = threading.Condition()
        self.sources = {}           # sujet -> (fournir, champs ignorés pour la comparaison)
        self.number = 0             # augmente à chaque signal
        self.subscribers = 0

    def topic(self, name, provide, ignore=()):
        self.sources[name] = (provide, tuple(ignore))

    def signal(self, name=None):
        """Le contenu d'un sujet a (peut-être) changé : réveille les abonnés, qui comparent avant d'envoyer."""
        with self.cond:
            self.number += 1
            self.cond.notify_all()

    def wait(self, number, delay=PING):
        """Attend un signal postérieur à `numero` (au plus `delai` s). -> (nouveau numéro, signalé ?)"""
        with self.cond:
            self.cond.wait_for(lambda: self.number != number, delay)
            return self.number, self.number != number

    def provide(self, name):
        provide, ignore = self.sources[name]
        d = provide()
        comparable = {k: v for k, v in d.items() if k not in ignore} if isinstance(d, dict) else d
        fingerprint = hashlib.sha1(json.dumps(comparable, sort_keys=True, ensure_ascii=False, default=str)
                                 .encode()).hexdigest()
        return d, fingerprint

    def enter(self):
        with self.cond:
            if self.subscribers >= MAX_SUBSCRIBERS:
                return False
            self.subscribers += 1
            return True

    def exit(self):
        with self.cond:
            self.subscribers -= 1


def message(event, data, number):
    return (f"id: {number}\nevent: {event}\ndata: "
            + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n\n")


def broadcast(events, topics, write, halt=None, ping=PING):
    """Boucle d'un abonné : `ecrire(texte)` envoie au client (lève OSError quand il est parti).
    `arret` (threading.Event, facultatif) et `ping` : pour les essais."""
    sent, id_ = {}, 0
    number = events.number
    write("retry: 5000\n\n")
    while halt is None or not halt.is_set():
        parts = []
        for s in topics:
            try:
                d, fingerprint = events.provide(s)
            except Exception:                            # un sujet en panne ne coupe pas les autres
                log.exception("Flux : sujet %s indisponible", s)
                continue
            if sent.get(s) != fingerprint:
                sent[s] = fingerprint
                id_ += 1
                parts.append(message(s, d, id_))
        if parts:
            write("".join(parts))
        number, flagged = events.wait(number, ping)
        if not flagged:
            write(": ping\n\n")


def read_sse(response, receive):
    """Côté client : lit un flux SSE ligne à ligne (réponse HTTP itérable) ; recevoir(evenement, donnees JSON)
    à chaque message, recevoir("ping", None) à chaque commentaire. Renvoie le `retry` conseillé (s) ou None."""
    event, data, retry = "message", [], None
    for raw in response:
        row = raw.decode("utf-8").rstrip("\r\n")
        if not row:
            if data:
                receive(event, json.loads("\n".join(data)))
            event, data = "message", []
        elif row.startswith(":"):
            receive("ping", None)
        else:
            field, _, value = row.partition(":")
            value = value.removeprefix(" ")
            if field == "event":
                event = value
            elif field == "data":
                data.append(value)
            elif field == "retry" and value.isdigit():
                retry = int(value) / 1000
    return retry
