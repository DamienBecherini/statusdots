"""Photos de fond de la page « Nouvel onglet », avec historique (← →) et pause (⏸), comme Tabliss,
plus favoris, exclusions et images locales.

Sources :
  unsplash  une photo différente à chaque onglet, tirée d'une collection (par défaut 1053828,
            l'« Official Collection » de Tabliss). Les photos arrivent par lots de 30 (une requête
            pour 30 onglets ; limite gratuite d'Unsplash : 50 requêtes par heure). Clé d'accès lue
            par jetons.py (`cle` : référence du secret, défaut UNSPLASH_ACCESS_KEY), jamais écrite en clair.
  bing      les 8 dernières photos du jour de Bing (sans clé), aussi utilisées en secours d'Unsplash.
  locales   seulement les images du dossier local (voir images_locales.py).
  aucun     pas de photo (dégradé).
Avec unsplash ou bing, la bascule « mode » (distant / local) de la page permet de passer aux images locales.

Chaque photo a un identifiant stable (« id ») : celui d'Unsplash, « bing:… » ou « local:<nom> ».
  Favori      la photo est téléchargée dans le dossier des images locales, avec un .json qui garde
              son crédit ; pour Unsplash, le téléchargement est signalé à l'API (règle d'Unsplash).
  Exclusion   la photo n'est plus tirée (exclusions.py) ; pour une image locale, on la met à la Corbeille.

Pause : la photo affichée est gardée pour tous les nouveaux onglets ; l'état est retenu dans les
préférences (fond_pause, fond_actuel), donc aussi après un redémarrage.
"""
import json
import logging
import re
import threading
import time
import urllib.parse
import urllib.request
from datetime import date

from . import tokens

log = logging.getLogger(__name__)
SIZE_HISTORY = 30
UTM = "?utm_source=supervision&utm_medium=referral"


class Backgrounds:
    def __init__(self, conf, prefs, read_background=None, local=None, exclusions=None):
        # conf : section [onglet] de config.toml (chemins locaux : secrets, sops) ; lire_fond : réglages
        # du fond modifiables depuis la page (source, mode, collection).
        self.conf = conf
        self.read_background = read_background or (lambda: {"source": conf.get("background", "bing")})
        self.unsplash = conf.get("unsplash", {})
        self.prefs = prefs
        self.local = local
        self.exclusions = exclusions
        self.lock = threading.Lock()
        self.collection_batch = None
        self.batch_unsplash, self.failure_unsplash = [], 0.0
        self.bing, self.bing_daily, self.bing_rank = [], None, 0
        current = prefs.get("current_background") if prefs else None
        self.history = [current] if current else []
        self.position = len(self.history) - 1

    # --- navigation ---------------------------------------------------------------

    def for_new_tab(self):
        with self.lock:
            if self.pause and self.position >= 0:
                return self._describe()
            return self._add(self._new())

    def previous(self):
        with self.lock:
            self.position = max(0, self.position - 1)
            return self._keep()

    def next(self):
        with self.lock:
            if self.position < len(self.history) - 1:
                self.position += 1
                return self._keep()
            return self._add(self._new())

    def upcoming(self):
        """La photo qu'affichera le prochain onglet, sans la consommer : la page la précharge."""
        with self.lock:
            if self.pause and self.position >= 0:
                return None
            if self.position < len(self.history) - 1:
                return self.history[self.position + 1]
            background = self.read_background()
            if background.get("source") == "unsplash" and background.get("mode") != "local" and self.batch_unsplash:
                return {"url": self.batch_unsplash[-1]["urls"]["raw"], "resizable": True}
            return None

    def toggle_pause(self):
        with self.lock:
            self.prefs.set(background_pause=not self.pause)
            return self._describe()

    @property
    def pause(self):
        return bool(self.prefs and self.prefs.get("background_pause", False))

    # --- favoris, exclusions, suppression -------------------------------------------

    def _find(self, ident):
        photo = next((p for p in self.history if p and p.get("id") == ident), None)
        if photo is None:
            raise ValueError("photo inconnue (page à recharger ?)")
        return photo

    def toggle_favorite(self, ident):
        """Télécharge la photo dans le dossier local, ou retire ce téléchargement s'il existe déjà."""
        with self.lock:
            photo = self._find(ident)
        if photo.get("source") == "Locale":
            raise ValueError("cette image est déjà dans le dossier local")
        copy = self.local.copy_of(ident)
        if copy:
            self.local.trash(copy)
        else:
            self._download(photo)
        with self.lock:
            return self._describe()

    def _download(self, photo):
        if photo.get("source") == "Unsplash":
            url = photo["url"] + "&w=3840&q=90"  # pleine définition pour un écran 4K
            if photo.get("download"):
                # Règle d'Unsplash : signaler chaque téléchargement (compte dans les statistiques du photographe).
                try:
                    req = urllib.request.Request(photo["download"],
                                                 headers={"Authorization": f"Client-ID {self._unsplash_key()}"})
                    urllib.request.urlopen(req, timeout=10).close()
                except (OSError, ValueError) as e:
                    log.warning("Signalement du téléchargement à Unsplash impossible : %s", e)
        else:
            url = photo["url"]
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "supervision"}), timeout=60) as r:
            content = r.read()
        name = _name_file(photo)
        details = {k: photo.get(k) for k in ("id", "credit", "author_link", "photo_link", "title")}
        details["source_origin"] = photo.get("source")
        self.local.add(name, content, details)

    def exclude(self, ident):
        """« Ne plus voir » : exclue des tirages, retirée de l'historique, photo suivante affichée."""
        with self.lock:
            photo = self._find(ident)
            if photo.get("source") == "Locale":
                raise ValueError("image locale : utiliser la suppression")
            self.exclusions.add(photo)
            self._forget(ident)
            return self._add(self._new())

    def delete_local(self, ident):
        """Image locale mise à la Corbeille de Windows (avec son .json), photo suivante affichée."""
        with self.lock:
            photo = self._find(ident)
            if photo.get("source") != "Locale":
                raise ValueError("seule une image locale peut être supprimée")
            self.local.delete(photo["name"])
            self._forget(ident)
            return self._add(self._new())

    def _forget(self, ident):
        current = self.history[self.position] if self.position >= 0 else None
        self.history = [p for p in self.history if p and p.get("id") != ident]
        self.position = (self.history.index(current) if current in self.history
                         else len(self.history) - 1)

    # --- historique ------------------------------------------------------------------

    def _add(self, photo):
        if photo is None:
            return self._describe()
        self.history = self.history[:self.position + 1] + [photo]
        self.history = self.history[-SIZE_HISTORY:]
        self.position = len(self.history) - 1
        return self._keep()

    def _keep(self):
        if self.prefs and self.position >= 0:
            self.prefs.set(current_background=self.history[self.position])
        return self._describe()

    def _describe(self):
        photo = self.history[self.position] if self.position >= 0 else None
        favorite = bool(photo and photo.get("source") != "Locale" and self.local
                      and self.local.copy_of(photo.get("id")))
        return {"photo": photo, "pause": self.pause, "previous": self.position > 0, "favorite": favorite}

    # --- sources ---------------------------------------------------------------------

    def _new(self):
        background = self.read_background()
        source = background.get("source", "bing")
        if source == "none":
            return None
        if source == "local" or background.get("mode") == "local":
            return self.local.at_random() if self.local else None
        if source == "unsplash":
            photo = self._unsplash(str(background.get("collection") or "1053828"))
            if photo:
                return photo
        return self._bing()

    def _excluded(self, ident):
        return bool(self.exclusions and ident in self.exclusions.ids())

    def _unsplash_key(self):
        name = self.unsplash.get("key", "UNSPLASH_ACCESS_KEY")
        key = tokens.read(name, self.unsplash)
        if not key:
            raise ValueError(f"clé {name.rpartition('#')[2]} introuvable")
        return key

    def _unsplash(self, collection):
        if collection != self.collection_batch:  # collection changée dans les réglages : lot à refaire
            self.batch_unsplash, self.collection_batch, self.failure_unsplash = [], collection, 0.0
        for _ in range(3):  # un lot entièrement exclu : on en redemande un (3 fois au plus)
            if not self.batch_unsplash and time.time() - self.failure_unsplash > 600:
                try:
                    params = urllib.parse.urlencode({"collections": collection, "count": 30,
                                                     "orientation": "landscape", "content_filter": "high"})
                    req = urllib.request.Request(f"https://api.unsplash.com/photos/random?{params}",
                                                 headers={"Authorization": f"Client-ID {self._unsplash_key()}",
                                                          "Accept-Version": "v1"})
                    with urllib.request.urlopen(req, timeout=15) as r:
                        self.batch_unsplash = json.load(r)
                except (OSError, ValueError, KeyError) as e:
                    log.warning("Unsplash indisponible : %s", e)
                    self.failure_unsplash = time.time()
            while self.batch_unsplash:
                p = self.batch_unsplash.pop()
                if not self._excluded(p["id"]):
                    return _photo_unsplash(p)
            if time.time() - self.failure_unsplash <= 600:
                break
        return None

    def _bing(self):
        if self.bing_daily != date.today():
            try:
                req = urllib.request.Request("https://www.bing.com/HPImageArchive.aspx?format=js&idx=0&n=8&mkt=fr-FR",
                                             headers={"User-Agent": "supervision"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    images = json.load(r)["images"]
                self.bing = [{"id": "bing:" + i["urlbase"].split("id=")[-1], "source": "Bing",
                              "url": "https://www.bing.com" + i["urlbase"] + "_UHD.jpg",
                              "thumbnail": "https://www.bing.com" + i["urlbase"] + "_320x180.jpg",
                              "title": i.get("title", ""), "credit": i.get("copyright", ""),
                              "photo_link": i.get("copyrightlink", "")} for i in images]
                self.bing_daily, self.bing_rank = date.today(), 0
            except (OSError, ValueError, KeyError) as e:
                log.warning("Photos Bing indisponibles : %s", e)
        available = [p for p in self.bing if not self._excluded(p["id"])]
        if not available:
            return None
        photo = available[self.bing_rank % len(available)]
        self.bing_rank += 1
        return photo


def _photo_unsplash(p):
    # Règles d'Unsplash : citer le photographe et Unsplash, avec liens (utm_source = nom de l'appli).
    # URL « raw » : la page y ajoute la largeur selon l'écran, avec les mêmes paramètres que Tabliss
    # (photos souvent déjà prêtes dans le cache d'Unsplash). Voir urlEcran() dans web/onglet.js.
    return {"id": p["id"], "source": "Unsplash", "url": p["urls"]["raw"], "resizable": True,
            "thumbnail": p["urls"]["thumb"], "color": p.get("color"),
            "title": p.get("description") or p.get("alt_description") or "",
            "credit": p["user"]["name"], "author_link": p["user"]["links"]["html"] + UTM,
            "photo_link": p["links"]["html"] + UTM, "source_link": "https://unsplash.com/" + UTM,
            "download": p["links"].get("download_location")}


def _name_file(photo):
    """« Auteur - identifiant.jpg », sans caractères interdits sous Windows."""
    author = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", photo.get("credit") or photo.get("source") or "photo")
    author = re.sub(r"\s*\(©.*", "", author).strip()[:50] or "photo"
    ident = re.sub(r"[^\w-]", "", photo["id"].split(":")[-1])[-24:]
    return f"{author} - {ident}.jpg"
