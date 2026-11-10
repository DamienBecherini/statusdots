"""Photos exclues du fond (« Ne plus voir ») : elles ne sont plus tirées. Liste consultable et
modifiable depuis la page (bouton Filtres). Stockage : exclusions.json dans le dossier de données.
"""
import json
import threading
from datetime import date

GARDER = ("id", "source", "miniature", "credit", "lien_photo", "lien_auteur", "titre")


class Exclusions:
    def __init__(self, fichier):
        self.fichier = fichier
        self.verrou = threading.Lock()
        self._ids = None  # cache des identifiants, pour filtrer les tirages sans relire le fichier

    def lister(self):
        try:
            return json.loads(self.fichier.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def ids(self):
        with self.verrou:
            if self._ids is None:
                self._ids = {e["id"] for e in self.lister()}
            return self._ids

    def _ecrire(self, liste):
        tmp = self.fichier.with_suffix(".tmp")
        tmp.write_text(json.dumps(liste, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.fichier)
        self._ids = {e["id"] for e in liste}
        return liste

    def ajouter(self, photo):
        with self.verrou:
            liste = [e for e in self.lister() if e["id"] != photo["id"]]
            liste.insert(0, {**{k: photo.get(k) for k in GARDER}, "date": date.today().isoformat()})
            return self._ecrire(liste)

    def retirer(self, ident):
        with self.verrou:
            return self._ecrire([e for e in self.lister() if e["id"] != ident])
