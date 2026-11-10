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

from .adaptateurs import plateformes

EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".avif"}


class ImagesLocales:
    def __init__(self, dossier):
        self.dossier = Path(os.path.expandvars(dossier))
        self.recentes = []  # pour ne pas revoir tout de suite les mêmes

    def lister(self):
        try:
            return sorted(f.name for f in self.dossier.iterdir() if f.suffix.lower() in EXTENSIONS and f.is_file())
        except OSError:
            return []

    def chemin(self, nom):
        """Chemin d'une image du dossier, ou None (nom inconnu ou tentative de sortir du dossier)."""
        f = (self.dossier / nom).resolve()
        if f.parent != self.dossier.resolve() or f.suffix.lower() not in EXTENSIONS or not f.is_file():
            return None
        return f

    def au_hasard(self):
        noms = self.lister()
        if not noms:
            return None
        candidats = [n for n in noms if n not in self.recentes] or noms
        nom = random.choice(candidats)
        self.recentes = (self.recentes + [nom])[-max(1, len(noms) // 2):]
        return self.decrire(nom)

    def decrire(self, nom):
        photo = {"id": "local:" + nom, "url": "/api/images/fichier?nom=" + quote(nom), "source": "Locale",
                 "nom": nom, "titre": Path(nom).stem, "credit": ""}
        photo["miniature"] = photo["url"]
        try:
            infos = json.loads((self.dossier / nom).with_suffix(".json").read_text(encoding="utf-8"))
            photo.update({k: infos[k] for k in ("credit", "lien_auteur", "lien_photo", "titre", "source_origine")
                          if infos.get(k)})
        except (OSError, ValueError):
            pass
        return photo

    # --- favoris téléchargés -----------------------------------------------------------

    def copie_de(self, ident):
        """Image locale téléchargée depuis la photo « ident » (favori), ou None."""
        if not ident:
            return None
        try:
            for infos in self.dossier.glob("*.json"):
                try:
                    if json.loads(infos.read_text(encoding="utf-8")).get("id") == ident:
                        image = next((infos.with_suffix(e) for e in EXTENSIONS if infos.with_suffix(e).exists()), None)
                        return image
                except (OSError, ValueError):
                    continue
        except OSError:
            pass
        return None

    def ajouter(self, nom, contenu, infos):
        self.dossier.mkdir(parents=True, exist_ok=True)
        chemin = self.dossier / nom
        n = 2
        while chemin.exists():
            chemin = self.dossier / f"{Path(nom).stem} ({n}){Path(nom).suffix}"
            n += 1
        chemin.write_bytes(contenu)
        chemin.with_suffix(".json").write_text(json.dumps(infos, ensure_ascii=False, indent=1), encoding="utf-8")
        return chemin

    # --- suppression (Corbeille) ----------------------------------------------------------

    def supprimer(self, nom):
        f = self.chemin(nom)
        if not f:
            raise ValueError("image introuvable")
        self.corbeille(f)

    def corbeille(self, image):
        """Met l'image et son .json éventuel à la corbeille du système."""
        fichiers = [str(image)] + ([str(image.with_suffix(".json"))] if image.with_suffix(".json").exists() else [])
        plateformes.actuelle().corbeille(fichiers)
        self.recentes = [n for n in self.recentes if n != image.name]

    def ouvrir(self):
        """Ouvre le dossier dans le gestionnaire de fichiers (le crée s'il n'existe pas)."""
        self.dossier.mkdir(parents=True, exist_ok=True)
        plateformes.actuelle().ouvrir_dossier(self.dossier)
