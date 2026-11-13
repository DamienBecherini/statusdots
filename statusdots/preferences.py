"""Préférences de l'utilisateur gardées par le service (fichier preferences.json : fond de la page Nouvel onglet)."""
import json
import threading


class Preferences:
    def __init__(self, file):
        self.file = file
        self.lock = threading.Lock()
        try:
            self.values = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.values = {}

    def get(self, key, fallback=None):
        with self.lock:
            return self.values.get(key, fallback)

    def set(self, **values):
        with self.lock:
            self.values.update(values)
            self.file.write_text(json.dumps(self.values, ensure_ascii=False), encoding="utf-8")

