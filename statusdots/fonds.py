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

from . import jetons

log = logging.getLogger(__name__)
TAILLE_HISTORIQUE = 30
UTM = "?utm_source=supervision&utm_medium=referral"


class Fonds:
    def __init__(self, conf, prefs, lire_fond=None, locales=None, exclusions=None):
        # conf : section [onglet] de config.toml (chemins locaux : secrets, sops) ; lire_fond : réglages
        # du fond modifiables depuis la page (source, mode, collection).
        self.conf = conf
        self.lire_fond = lire_fond or (lambda: {"source": conf.get("fond", "bing")})
        self.unsplash = conf.get("unsplash", {})
        self.prefs = prefs
        self.locales = locales
        self.exclusions = exclusions
        self.verrou = threading.Lock()
        self.collection_lot = None
        self.lot_unsplash, self.echec_unsplash = [], 0.0
        self.bing, self.bing_jour, self.bing_rang = [], None, 0
        actuel = prefs.get("fond_actuel") if prefs else None
        self.historique = [actuel] if actuel else []
        self.position = len(self.historique) - 1

    # --- navigation ---------------------------------------------------------------

    def pour_nouvel_onglet(self):
        with self.verrou:
            if self.pause and self.position >= 0:
                return self._decrire()
            return self._ajouter(self._nouvelle())

    def precedente(self):
        with self.verrou:
            self.position = max(0, self.position - 1)
            return self._retenir()

    def suivante(self):
        with self.verrou:
            if self.position < len(self.historique) - 1:
                self.position += 1
                return self._retenir()
            return self._ajouter(self._nouvelle())

    def prochaine(self):
        """La photo qu'affichera le prochain onglet, sans la consommer : la page la précharge."""
        with self.verrou:
            if self.pause and self.position >= 0:
                return None
            if self.position < len(self.historique) - 1:
                return self.historique[self.position + 1]
            fond = self.lire_fond()
            if fond.get("source") == "unsplash" and fond.get("mode") != "local" and self.lot_unsplash:
                return {"url": self.lot_unsplash[-1]["urls"]["raw"], "redimensionnable": True}
            return None

    def basculer_pause(self):
        with self.verrou:
            self.prefs.set(fond_pause=not self.pause)
            return self._decrire()

    @property
    def pause(self):
        return bool(self.prefs and self.prefs.get("fond_pause", False))

    # --- favoris, exclusions, suppression -------------------------------------------

    def _trouver(self, ident):
        photo = next((p for p in self.historique if p and p.get("id") == ident), None)
        if photo is None:
            raise ValueError("photo inconnue (page à recharger ?)")
        return photo

    def basculer_favori(self, ident):
        """Télécharge la photo dans le dossier local, ou retire ce téléchargement s'il existe déjà."""
        with self.verrou:
            photo = self._trouver(ident)
        if photo.get("source") == "Locale":
            raise ValueError("cette image est déjà dans le dossier local")
        copie = self.locales.copie_de(ident)
        if copie:
            self.locales.corbeille(copie)
        else:
            self._telecharger(photo)
        with self.verrou:
            return self._decrire()

    def _telecharger(self, photo):
        if photo.get("source") == "Unsplash":
            url = photo["url"] + "&w=3840&q=90"  # pleine définition pour un écran 4K
            if photo.get("telechargement"):
                # Règle d'Unsplash : signaler chaque téléchargement (compte dans les statistiques du photographe).
                try:
                    req = urllib.request.Request(photo["telechargement"],
                                                 headers={"Authorization": f"Client-ID {self._cle_unsplash()}"})
                    urllib.request.urlopen(req, timeout=10).close()
                except (OSError, ValueError) as e:
                    log.warning("Signalement du téléchargement à Unsplash impossible : %s", e)
        else:
            url = photo["url"]
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "supervision"}), timeout=60) as r:
            contenu = r.read()
        nom = _nom_fichier(photo)
        infos = {k: photo.get(k) for k in ("id", "credit", "lien_auteur", "lien_photo", "titre")}
        infos["source_origine"] = photo.get("source")
        self.locales.ajouter(nom, contenu, infos)

    def exclure(self, ident):
        """« Ne plus voir » : exclue des tirages, retirée de l'historique, photo suivante affichée."""
        with self.verrou:
            photo = self._trouver(ident)
            if photo.get("source") == "Locale":
                raise ValueError("image locale : utiliser la suppression")
            self.exclusions.ajouter(photo)
            self._oublier(ident)
            return self._ajouter(self._nouvelle())

    def supprimer_locale(self, ident):
        """Image locale mise à la Corbeille de Windows (avec son .json), photo suivante affichée."""
        with self.verrou:
            photo = self._trouver(ident)
            if photo.get("source") != "Locale":
                raise ValueError("seule une image locale peut être supprimée")
            self.locales.supprimer(photo["nom"])
            self._oublier(ident)
            return self._ajouter(self._nouvelle())

    def _oublier(self, ident):
        actuelle = self.historique[self.position] if self.position >= 0 else None
        self.historique = [p for p in self.historique if p and p.get("id") != ident]
        self.position = (self.historique.index(actuelle) if actuelle in self.historique
                         else len(self.historique) - 1)

    # --- historique ------------------------------------------------------------------

    def _ajouter(self, photo):
        if photo is None:
            return self._decrire()
        self.historique = self.historique[:self.position + 1] + [photo]
        self.historique = self.historique[-TAILLE_HISTORIQUE:]
        self.position = len(self.historique) - 1
        return self._retenir()

    def _retenir(self):
        if self.prefs and self.position >= 0:
            self.prefs.set(fond_actuel=self.historique[self.position])
        return self._decrire()

    def _decrire(self):
        photo = self.historique[self.position] if self.position >= 0 else None
        favori = bool(photo and photo.get("source") != "Locale" and self.locales
                      and self.locales.copie_de(photo.get("id")))
        return {"photo": photo, "pause": self.pause, "precedente": self.position > 0, "favori": favori}

    # --- sources ---------------------------------------------------------------------

    def _nouvelle(self):
        fond = self.lire_fond()
        source = fond.get("source", "bing")
        if source == "aucun":
            return None
        if source == "locales" or fond.get("mode") == "local":
            return self.locales.au_hasard() if self.locales else None
        if source == "unsplash":
            photo = self._unsplash(str(fond.get("collection") or "1053828"))
            if photo:
                return photo
        return self._bing()

    def _exclue(self, ident):
        return bool(self.exclusions and ident in self.exclusions.ids())

    def _cle_unsplash(self):
        nom = self.unsplash.get("cle", "UNSPLASH_ACCESS_KEY")
        cle = jetons.lire(nom, self.unsplash)
        if not cle:
            raise ValueError(f"clé {nom.rpartition('#')[2]} introuvable")
        return cle

    def _unsplash(self, collection):
        if collection != self.collection_lot:  # collection changée dans les réglages : lot à refaire
            self.lot_unsplash, self.collection_lot, self.echec_unsplash = [], collection, 0.0
        for _ in range(3):  # un lot entièrement exclu : on en redemande un (3 fois au plus)
            if not self.lot_unsplash and time.time() - self.echec_unsplash > 600:
                try:
                    params = urllib.parse.urlencode({"collections": collection, "count": 30,
                                                     "orientation": "landscape", "content_filter": "high"})
                    req = urllib.request.Request(f"https://api.unsplash.com/photos/random?{params}",
                                                 headers={"Authorization": f"Client-ID {self._cle_unsplash()}",
                                                          "Accept-Version": "v1"})
                    with urllib.request.urlopen(req, timeout=15) as r:
                        self.lot_unsplash = json.load(r)
                except (OSError, ValueError, KeyError) as e:
                    log.warning("Unsplash indisponible : %s", e)
                    self.echec_unsplash = time.time()
            while self.lot_unsplash:
                p = self.lot_unsplash.pop()
                if not self._exclue(p["id"]):
                    return _photo_unsplash(p)
            if time.time() - self.echec_unsplash <= 600:
                break
        return None

    def _bing(self):
        if self.bing_jour != date.today():
            try:
                req = urllib.request.Request("https://www.bing.com/HPImageArchive.aspx?format=js&idx=0&n=8&mkt=fr-FR",
                                             headers={"User-Agent": "supervision"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    images = json.load(r)["images"]
                self.bing = [{"id": "bing:" + i["urlbase"].split("id=")[-1], "source": "Bing",
                              "url": "https://www.bing.com" + i["urlbase"] + "_UHD.jpg",
                              "miniature": "https://www.bing.com" + i["urlbase"] + "_320x180.jpg",
                              "titre": i.get("title", ""), "credit": i.get("copyright", ""),
                              "lien_photo": i.get("copyrightlink", "")} for i in images]
                self.bing_jour, self.bing_rang = date.today(), 0
            except (OSError, ValueError, KeyError) as e:
                log.warning("Photos Bing indisponibles : %s", e)
        disponibles = [p for p in self.bing if not self._exclue(p["id"])]
        if not disponibles:
            return None
        photo = disponibles[self.bing_rang % len(disponibles)]
        self.bing_rang += 1
        return photo


def _photo_unsplash(p):
    # Règles d'Unsplash : citer le photographe et Unsplash, avec liens (utm_source = nom de l'appli).
    # URL « raw » : la page y ajoute la largeur selon l'écran, avec les mêmes paramètres que Tabliss
    # (photos souvent déjà prêtes dans le cache d'Unsplash). Voir urlEcran() dans web/onglet.js.
    return {"id": p["id"], "source": "Unsplash", "url": p["urls"]["raw"], "redimensionnable": True,
            "miniature": p["urls"]["thumb"], "couleur": p.get("color"),
            "titre": p.get("description") or p.get("alt_description") or "",
            "credit": p["user"]["name"], "lien_auteur": p["user"]["links"]["html"] + UTM,
            "lien_photo": p["links"]["html"] + UTM, "lien_source": "https://unsplash.com/" + UTM,
            "telechargement": p["links"].get("download_location")}


def _nom_fichier(photo):
    """« Auteur - identifiant.jpg », sans caractères interdits sous Windows."""
    auteur = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", photo.get("credit") or photo.get("source") or "photo")
    auteur = re.sub(r"\s*\(©.*", "", auteur).strip()[:50] or "photo"
    ident = re.sub(r"[^\w-]", "", photo["id"].split(":")[-1])[-24:]
    return f"{auteur} - {ident}.jpg"
