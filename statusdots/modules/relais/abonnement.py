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

from statusdots.flux import lire_sse

log = logging.getLogger(__name__)
SILENCE_MAX = 75        # secondes sans rien (3 pings manqués) : connexion refaite
FRAIS = 300             # un état reçu par le flux sert tant que le flux est ouvert, au plus 5 min sans nouvelles


class Abonnement:
    def __init__(self, url, jeton, sur_etat, ca=None):
        self.url = url.rstrip("/")
        self.jeton = jeton              # fonction -> jeton (lu par sops, en cache)
        self.sur_etat = sur_etat        # appelée sans argument à chaque état reçu
        self.ca = ca
        self.etat = None
        self.recu = 0.0                 # dernier message (état ou ping)
        self.connecte = False
        self.erreur = None
        self.arret = threading.Event()

    def frais(self):
        """État du serveur reçu par le flux, encore valable (flux ouvert, nouvelles récentes)."""
        return self.connecte and self.etat is not None and time.time() - self.recu < FRAIS

    def demarrer(self):
        threading.Thread(target=self._boucle, daemon=True, name="abonnement-serveur").start()

    def arreter(self, _redemarrage=False):
        self.arret.set()

    def _recevoir(self, evenement, donnees):
        self.recu = time.time()
        if evenement == "etat" and isinstance(donnees, dict):
            self.etat = donnees
            try:
                self.sur_etat()
            except Exception:
                log.exception("Abonnement au serveur : relance des contrôles en échec")

    def _boucle(self):
        attente = 5
        while not self.arret.is_set():
            entetes = {"Accept": "text/event-stream", "User-Agent": "supervision"}
            jeton = self.jeton()
            if jeton:
                entetes["Authorization"] = f"Bearer {jeton}"
            req = urllib.request.Request(self.url + "/api/flux?sujets=etat", headers=entetes)
            contexte = ssl.create_default_context(cafile=self.ca) if self.url.startswith("https") else None
            try:
                with urllib.request.urlopen(req, timeout=SILENCE_MAX, context=contexte) as r:
                    self.connecte, self.erreur, attente = True, None, 5
                    log.info("Abonnement au flux du serveur %s ouvert", self.url)
                    lire_sse(r, self._recevoir)
                    self.erreur = "flux fermé par le serveur"
            except urllib.error.HTTPError as e:
                self.erreur = f"HTTP {e.code}"
            except (OSError, ValueError) as e:      # coupure, 75 s sans ping, certificat, JSON abîmé…
                self.erreur = f"{type(e).__name__}: {e}"
            if self.connecte:
                log.warning("Abonnement au flux du serveur %s interrompu : %s", self.url, self.erreur)
            self.connecte = False
            self.arret.wait(attente)
            attente = min(60, attente * 2)
