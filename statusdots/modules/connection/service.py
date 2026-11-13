"""Test de la connexion à Internet pour l'indicateur de la page « Nouvel onglet ».

Une seule petite requête HTTP vers la page de test de connectivité de Windows (celle qu'utilise
l'icône réseau de la barre des tâches), avec le temps de réponse. Résultat gardé 5 s : plusieurs
onglets ouverts ne multiplient pas les requêtes.
"""
import threading
import time
import urllib.request

URL, EXPECTED = "http://www.msftconnecttest.com/connecttest.txt", b"Microsoft Connect Test"
SLOW_MS = 600


class Connection:
    def __init__(self):
        self.lock = threading.Lock()
        self.result, self.date = None, 0.0

    def state(self):
        with self.lock:
            if time.time() - self.date > 5:
                self.result, self.date = self._test(), time.time()
            return self.result

    @staticmethod
    def _test():
        start = time.perf_counter()
        try:
            with urllib.request.urlopen(URL, timeout=4) as r:
                ok = r.read(64).startswith(EXPECTED)
        except OSError:
            ok = False
        ms = round((time.perf_counter() - start) * 1000)
        if not ok:
            # Réponse inattendue : portail captif (Wi-Fi d'hôtel…) ou pas de réseau.
            return {"state": "offline", "ms": None}
        return {"state": "slow" if ms > SLOW_MS else "ok", "ms": ms}
