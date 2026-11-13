"""Côté PC : abonnement au flux d'événements du serveur de supervision (GET <url>/api/flux, SSE).

Le PC reçoit l'état du serveur à chaque changement, au lieu de le relire seulement à chaque signe de vie (toutes les
2 min). À chaque état reçu, les contrôles « distant » de ce serveur sont relancés : ils reprennent cet état sans
requête (distant.py), et le signe de vie part toujours à son rythme. Flux coupé (serveur arrêté, réseau) : rien ne
change par rapport à avant, l'état revient avec chaque signe de vie ; reconnexion avec attente croissante (5 s à
60 s). Le jeton partagé accompagne la demande (le serveur pourra l'exiger) ; `ca` : certificat de l'autorité qui a
signé celui du serveur, en HTTPS.
"""
import logging
import ssl
import threading
import time
import urllib.error
import urllib.request

from statusdots.events import read_sse

log = logging.getLogger(__name__)
SILENCE_MAX = 75        # secondes sans rien (3 pings manqués) : connexion refaite
FRESH = 300             # un état reçu par le flux sert tant que le flux est ouvert, au plus 5 min sans nouvelles


class Subscription:
    def __init__(self, url, token, on_state, ca=None):
        self.url = url.rstrip("/")
        self.token = token              # fonction -> jeton (lu par sops, en cache)
        self.on_state = on_state        # appelée sans argument à chaque état reçu
        self.ca = ca
        self.state = None
        self.received = 0.0                 # dernier message (état ou ping)
        self.connected = False
        self.error = None
        self.halt = threading.Event()

    def fresh(self):
        """État du serveur reçu par le flux, encore valable (flux ouvert, nouvelles récentes)."""
        return self.connected and self.state is not None and time.time() - self.received < FRESH

    def start(self):
        threading.Thread(target=self._loop, daemon=True, name="subscription-server").start()

    def stop(self, _restarting=False):
        self.halt.set()

    def _receive(self, event, data):
        self.received = time.time()
        if event == "state" and isinstance(data, dict):
            self.state = data
            try:
                self.on_state()
            except Exception:
                log.exception("Abonnement au serveur : relance des contrôles en échec")

    def _loop(self):
        waiting = 5
        while not self.halt.is_set():
            headers = {"Accept": "text/event-stream", "User-Agent": "supervision"}
            token = self.token()
            if token:
                headers["Authorization"] = f"Bearer {token}"
            req = urllib.request.Request(self.url + "/api/events?topics=state", headers=headers)
            context = ssl.create_default_context(cafile=self.ca) if self.url.startswith("https") else None
            try:
                with urllib.request.urlopen(req, timeout=SILENCE_MAX, context=context) as r:
                    self.connected, self.error, waiting = True, None, 5
                    log.info("Abonnement au flux du serveur %s ouvert", self.url)
                    read_sse(r, self._receive)
                    self.error = "flux fermé par le serveur"
            except urllib.error.HTTPError as e:
                self.error = f"HTTP {e.code}"
            except (OSError, ValueError) as e:      # coupure, 75 s sans ping, certificat, JSON abîmé…
                self.error = f"{type(e).__name__}: {e}"
            if self.connected:
                log.warning("Abonnement au flux du serveur %s interrompu : %s", self.url, self.error)
            self.connected = False
            self.halt.wait(waiting)
            waiting = min(60, waiting * 2)
