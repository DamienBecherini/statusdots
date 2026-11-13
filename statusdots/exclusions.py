"""Photos exclues du fond (« Ne plus voir ») : elles ne sont plus tirées. Liste consultable et
modifiable depuis la page (bouton Filtres). Stockage : exclusions.json dans le dossier de données.
"""
import json
import threading
from datetime import date

KEEP = ("id", "source", "thumbnail", "credit", "photo_link", "author_link", "title")


class Exclusions:
    def __init__(self, file):
        self.file = file
        self.lock = threading.Lock()
        self._ids = None  # cache des identifiants, pour filtrer les tirages sans relire le fichier

    def list(self):
        try:
            return json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def ids(self):
        with self.lock:
            if self._ids is None:
                self._ids = {e["id"] for e in self.list()}
            return self._ids

    def _write(self, items):
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.file)
        self._ids = {e["id"] for e in items}
        return items

    def add(self, photo):
        with self.lock:
            items = [e for e in self.list() if e["id"] != photo["id"]]
            items.insert(0, {**{k: photo.get(k) for k in KEEP}, "date": date.today().isoformat()})
            return self._write(items)

    def remove(self, ident):
        with self.lock:
            return self._write([e for e in self.list() if e["id"] != ident])
