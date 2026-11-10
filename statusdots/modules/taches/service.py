"""Liste de tâches de la page « Nouvel onglet » (reprise du widget de Tabliss).

Une tâche : {id, texte, fait}. Les tâches faites sont gardées ; la page les masque par défaut.
Stockage : taches.json dans le dossier de données du service.
"""
import json
import threading
import uuid


def _propre(texte):
    return " ".join(str(texte).split())[:300]


class Taches:
    def __init__(self, fichier):
        self.fichier = fichier
        self.verrou = threading.Lock()

    def lister(self):
        try:
            taches = json.loads(self.fichier.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [{"fait": False, **t} for t in taches]

    def _ecrire(self, taches):
        tmp = self.fichier.with_suffix(".tmp")
        tmp.write_text(json.dumps(taches, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.fichier)
        return taches

    def ajouter(self, texte):
        with self.verrou:
            taches = self.lister()
            if _propre(texte):
                taches.append({"id": uuid.uuid4().hex[:12], "texte": _propre(texte), "fait": False})
            return self._ecrire(taches)

    def modifier(self, ident, texte=None, fait=None):
        """Texte vide : la tâche est supprimée (comme dans Tabliss)."""
        with self.verrou:
            taches = []
            for t in self.lister():
                if t["id"] == ident:
                    if texte is not None:
                        t["texte"] = _propre(texte)
                    if fait is not None:
                        t["fait"] = bool(fait)
                    if not t["texte"]:
                        continue
                taches.append(t)
            return self._ecrire(taches)

    def supprimer(self, ident):
        with self.verrou:
            return self._ecrire([t for t in self.lister() if t["id"] != ident])
