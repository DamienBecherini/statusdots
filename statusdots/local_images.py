"""Images locales pour le fond de la page « Nouvel onglet » : un dossier où l'on dépose ses photos.

Une photo « nom.jpg » peut avoir un fichier « nom.json » à côté ({id, credit, lien_auteur, lien_photo,
titre, source_origine}) : c'est le cas des favoris téléchargés, pour garder le crédit du photographe.
Les suppressions passent par la corbeille du système (récupérables).
"""
import json
import os
import random
from pathlib import Path
from urllib.parse import quote

from .adapters import platforms

EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".avif"}


class LocalImages:
    def __init__(self, folder):
        self.folder = Path(os.path.expandvars(folder))
        self.recent = []  # pour ne pas revoir tout de suite les mêmes

    def list(self):
        try:
            return sorted(f.name for f in self.folder.iterdir() if f.suffix.lower() in EXTENSIONS and f.is_file())
        except OSError:
            return []

    def path(self, name):
        """Chemin d'une image du dossier, ou None (nom inconnu ou tentative de sortir du dossier)."""
        f = (self.folder / name).resolve()
        if f.parent != self.folder.resolve() or f.suffix.lower() not in EXTENSIONS or not f.is_file():
            return None
        return f

    def at_random(self):
        names = self.list()
        if not names:
            return None
        candidates = [n for n in names if n not in self.recent] or names
        name = random.choice(candidates)
        self.recent = (self.recent + [name])[-max(1, len(names) // 2):]
        return self.describe(name)

    def describe(self, name):
        photo = {"id": "local:" + name, "url": "/api/images/file?name=" + quote(name), "source": "Locale",
                 "name": name, "title": Path(name).stem, "credit": ""}
        photo["thumbnail"] = photo["url"]
        try:
            details = json.loads((self.folder / name).with_suffix(".json").read_text(encoding="utf-8"))
            photo.update({k: details[k] for k in ("credit", "author_link", "photo_link", "title", "source_origin")
                          if details.get(k)})
        except (OSError, ValueError):
            pass
        return photo

    # --- favoris téléchargés -----------------------------------------------------------

    def copy_of(self, ident):
        """Image locale téléchargée depuis la photo « ident » (favori), ou None."""
        if not ident:
            return None
        try:
            for details in self.folder.glob("*.json"):
                try:
                    if json.loads(details.read_text(encoding="utf-8")).get("id") == ident:
                        image = next((details.with_suffix(e) for e in EXTENSIONS if details.with_suffix(e).exists()), None)
                        return image
                except (OSError, ValueError):
                    continue
        except OSError:
            pass
        return None

    def add(self, name, content, details):
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / name
        n = 2
        while path.exists():
            path = self.folder / f"{Path(name).stem} ({n}){Path(name).suffix}"
            n += 1
        path.write_bytes(content)
        path.with_suffix(".json").write_text(json.dumps(details, ensure_ascii=False, indent=1), encoding="utf-8")
        return path

    # --- suppression (Corbeille) ----------------------------------------------------------

    def delete(self, name):
        f = self.path(name)
        if not f:
            raise ValueError("image introuvable")
        self.trash(f)

    def trash(self, image):
        """Met l'image et son .json éventuel à la corbeille du système."""
        files = [str(image)] + ([str(image.with_suffix(".json"))] if image.with_suffix(".json").exists() else [])
        platforms.current().trash(files)
        self.recent = [n for n in self.recent if n != image.name]

    def open(self):
        """Ouvre le dossier dans le gestionnaire de fichiers (le crée s'il n'existe pas)."""
        self.folder.mkdir(parents=True, exist_ok=True)
        platforms.current().open_folder(self.folder)
