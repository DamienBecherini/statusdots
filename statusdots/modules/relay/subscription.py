"""PC side: subscription to the event stream of the supervision server (GET <url>/api/events, SSE).

The PC receives the state of the server on each change, instead of reading it only with each heartbeat (every
2 min). On each state received, the "remote" checks of this server run again: they take this state over without a
request (remote.py), and the heartbeat still leaves at its own pace. Stream cut (server stopped, network): nothing
changes compared to before, the state comes back with each heartbeat; reconnection with an increasing wait (5 s to
60 s). The shared token goes with the request (the server may require it); `ca`: certificate of the authority that
signed the one of the server, over HTTPS.
"""
import logging
import ssl
import threading
import time
import urllib.error
import urllib.request

from statusdots.events import read_sse

log = logging.getLogger(__name__)
SILENCE_MAX = 75        # seconds without anything (3 missed pings): connection made again
FRESH = 300             # a state received through the stream is used while the stream is open, at most 5 min without news


class Subscription:
    def __init__(self, url, token, on_state, ca=None):
        self.url = url.rstrip("/")
        self.token = token              # fonction -> jeton (lu par sops, en cache)
        self.on_state = on_state        # called without argument on each state received
        self.ca = ca
        self.state = None
        self.received = 0.0                 # last message (state or ping)
        self.connected = False
        self.error = None
        self.halt = threading.Event()

    def fresh(self):
        """State of the server received through the stream, still valid (stream open, recent news)."""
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
            except (OSError, ValueError) as e:      # cut, 75 s without ping, certificate, broken JSON…
                self.error = f"{type(e).__name__}: {e}"
            if self.connected:
                log.warning("Abonnement au flux du serveur %s interrompu : %s", self.url, self.error)
            self.connected = False
            self.halt.wait(waiting)
            waiting = min(60, waiting * 2)
