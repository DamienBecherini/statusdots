"""Local images for the background of the new tab page: a folder where one drops one's photos.

A photo "name.jpg" can have a "name.json" file next to it ({id, credit, author_link, photo_link, title,
source_origin}): this is the case of the downloaded favourites, to keep the credit of the photographer.
Deletions go through the Recycle Bin of the system (recoverable).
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
        self.recent = []  # so as not to see the same ones again right away

    def list(self):
        try:
            return sorted(f.name for f in self.folder.iterdir() if f.suffix.lower() in EXTENSIONS and f.is_file())
        except OSError:
            return []

    def path(self, name):
        """Path of an image of the folder, or None (unknown name or attempt to leave the folder). A plain file name
        only, checked before the disk is touched: on Windows, "//host/share/x.jpg" would already open a network
        connection (SMB) to that host."""
        if not isinstance(name, str) or name in ("", ".", "..") or any(c in name for c in "/\\:"):
            return None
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

    # --- downloaded favourites ---------------------------------------------------------

    def copy_of(self, ident):
        """Local image downloaded from the photo "ident" (favourite), or None."""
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
        """Sends the image and its .json, if any, to the Recycle Bin of the system."""
        files = [str(image)] + ([str(image.with_suffix(".json"))] if image.with_suffix(".json").exists() else [])
        platforms.current().trash(files)
        self.recent = [n for n in self.recent if n != image.name]

    def open(self):
        """Opens the folder in the file manager (creates it when it does not exist)."""
        self.folder.mkdir(parents=True, exist_ok=True)
        platforms.current().open_folder(self.folder)
