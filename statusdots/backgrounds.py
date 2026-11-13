"""Background photos of the new tab page, with history (← →) and pause (⏸), as in Tabliss, plus favourites,
exclusions and local images.

Sources:
  unsplash  a different photo for each tab, taken from a collection (default 1053828, the "Official
            Collection" of Tabliss). The photos come in batches of 30 (one request for 30 tabs; free limit of
            Unsplash: 50 requests per hour). Access key read by tokens.py (`key`: reference of the secret,
            default UNSPLASH_ACCESS_KEY), never written in clear.
  bing      the last 8 photos of the day of Bing (no key), also used as a fallback for Unsplash.
  local     only the images of the local folder (see local_images.py).
  none      no photo (gradient).
With unsplash or bing, the "mode" switch (remote / local) of the page goes to the local images.

Each photo has a stable identifier ("id"): the Unsplash one, "bing:…" or "local:<name>".
  Favourite   the photo is downloaded into the local images folder, with a .json that keeps its credit; for
              Unsplash, the download is reported to the API (rule of Unsplash).
  Exclusion   the photo is no longer drawn (exclusions.py); a local image goes to the Recycle Bin.

Pause: the photo shown is kept for all new tabs; the state is kept in the preferences (background_pause,
current_background), so also after a restart.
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
        # conf: [tab] section of config.toml (local paths: secrets, sops); read_background: settings
        # of the background that can be changed from the page (source, mode, collection).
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
        """The photo the next tab will show, without using it up: the page preloads it."""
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
        """Downloads the photo into the local folder, or removes that download when it already exists."""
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
            url = photo["url"] + "&w=3840&q=90"  # full definition for a 4K screen
            if photo.get("download"):
                # Rule of Unsplash: report each download (counts in the statistics of the photographer).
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
        """Do not show again: excluded from the draws, removed from the history, next photo shown."""
        with self.lock:
            photo = self._find(ident)
            if photo.get("source") == "Locale":
                raise ValueError("image locale : utiliser la suppression")
            self.exclusions.add(photo)
            self._forget(ident)
            return self._add(self._new())

    def delete_local(self, ident):
        """Local image sent to the Windows Recycle Bin (with its .json), next photo shown."""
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
        if collection != self.collection_batch:  # collection changed in the settings: batch to fetch again
            self.batch_unsplash, self.collection_batch, self.failure_unsplash = [], collection, 0.0
        for _ in range(3):  # a batch entirely excluded: ask for another one (3 times at most)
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
    # Rules of Unsplash: credit the photographer and Unsplash, with links (utm_source = name of the application).
    # "raw" URL: the page adds the width for the screen, with the same parameters as Tabliss
    # (photos often already ready in the cache of Unsplash). See screenUrl() in web/tab.js.
    return {"id": p["id"], "source": "Unsplash", "url": p["urls"]["raw"], "resizable": True,
            "thumbnail": p["urls"]["thumb"], "color": p.get("color"),
            "title": p.get("description") or p.get("alt_description") or "",
            "credit": p["user"]["name"], "author_link": p["user"]["links"]["html"] + UTM,
            "photo_link": p["links"]["html"] + UTM, "source_link": "https://unsplash.com/" + UTM,
            "download": p["links"].get("download_location")}


def _name_file(photo):
    """File name "Author - identifier.jpg", without characters forbidden on Windows."""
    author = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", photo.get("credit") or photo.get("source") or "photo")
    author = re.sub(r"\s*\(©.*", "", author).strip()[:50] or "photo"
    ident = re.sub(r"[^\w-]", "", photo["id"].split(":")[-1])[-24:]
    return f"{author} - {ident}.jpg"
