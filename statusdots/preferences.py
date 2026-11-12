"""Préférences de l'utilisateur gardées par le service (fichier preferences.json : fond de la page Nouvel onglet)."""
import json
import threading


class Preferences:
    def __init__(self, fichier):
        self.fichier = fichier
        self.verrou = threading.Lock()
        try:
            self.valeurs = json.loads(fichier.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.valeurs = {}

    def get(self, cle, defaut=None):
        with self.verrou:
            return self.valeurs.get(cle, defaut)

    def set(self, **valeurs):
        with self.verrou:
            self.valeurs.update(valeurs)
            self.fichier.write_text(json.dumps(self.valeurs, ensure_ascii=False), encoding="utf-8")

