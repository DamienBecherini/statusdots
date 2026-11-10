"""Test de la connexion à Internet pour l'indicateur de la page « Nouvel onglet ».

Une seule petite requête HTTP vers la page de test de connectivité de Windows (celle qu'utilise
l'icône réseau de la barre des tâches), avec le temps de réponse. Résultat gardé 5 s : plusieurs
onglets ouverts ne multiplient pas les requêtes.
"""
import threading
import time
import urllib.request

URL, ATTENDU = "http://www.msftconnecttest.com/connecttest.txt", b"Microsoft Connect Test"
LENTE_MS = 600


class Connexion:
    def __init__(self):
        self.verrou = threading.Lock()
        self.resultat, self.date = None, 0.0

    def etat(self):
        with self.verrou:
            if time.time() - self.date > 5:
                self.resultat, self.date = self._tester(), time.time()
            return self.resultat

    @staticmethod
    def _tester():
        debut = time.perf_counter()
        try:
            with urllib.request.urlopen(URL, timeout=4) as r:
                ok = r.read(64).startswith(ATTENDU)
        except OSError:
            ok = False
        ms = round((time.perf_counter() - debut) * 1000)
        if not ok:
            # Réponse inattendue : portail captif (Wi-Fi d'hôtel…) ou pas de réseau.
            return {"etat": "hors_ligne", "ms": None}
        return {"etat": "lente" if ms > LENTE_MS else "ok", "ms": ms}
