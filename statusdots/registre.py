"""Modules : découverte, chargement et accès aux contrôles.

Un module est un dossier avec :
    module.toml    id, nom, api (= API), controles (types fournis), plateformes (facultatif : windows, linux, macos)
    page.js, page.css (facultatifs) : partie du module dans la page Nouvel onglet ; `page = true` dans module.toml l'active dès que cette page existe
    __init__.py    def creer(ctx) -> dictionnaire, chaque clé facultative :
                     controles  {type: objet avec controler(parametres, ctx)}
                     routes     [Route] du service web
                     demarrer   fonction sans argument appelée une fois le service lancé
                     arreter    fonction(redemarrage: bool) appelée à l'arrêt du service

Ils sont cherchés dans statusdots/modules/, puis dans les dossiers `chemins` de la section [modules] (à id égal, le
premier trouvé est gardé). Un module n'est importé que s'il sert : un contrôle de la configuration utilise un de ses
types, ou la configuration a une section à son nom. Un module cassé ou absent ne donne qu'une pastille grise.
"""
import importlib
import importlib.util
import logging
import os
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import jetons
from .adaptateurs import plateformes
from .modele import Indisponible

log = logging.getLogger(__name__)
API = 1
DOSSIER = Path(__file__).resolve().parent / "modules"


@dataclass
class Route:
    """`fonction(requete)` renvoie le corps (code 200) ou (code, corps). ValueError, KeyError ou OSError : réponse 400.
    public : hors du contrôle Host et Origin, à réserver à une route protégée autrement (jeton)."""
    methode: str
    chemin: str
    fonction: object
    prefixe: bool = False
    public: bool = False


@dataclass
class Requete:
    methode: str
    chemin: str
    parametres: dict
    entetes: object
    corps: object               # corps(maximum=4096) : objet JSON envoyé


@dataclass
class Descripteur:
    id: str
    nom: str
    dossier: Path
    api: int
    controles: tuple = ()
    plateformes: tuple = ()
    interne: bool = False
    page: bool = False


@dataclass
class Contexte:
    """Ce qu'un module reçoit du cœur."""
    id: str
    config: dict                # section de la configuration au nom du module ({} sans section)
    dossier: Path               # dossier des données
    moteur: object
    secrets: object             # port Secrets
    plateforme: object          # port Plateforme
    journal: logging.Logger = field(repr=False, default=None)


def nom_plateforme():
    return {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")


def _lire(dossier, interne):
    try:
        d = tomllib.loads((dossier / "module.toml").read_text(encoding="utf-8"))
        return Descripteur(d["id"], d.get("nom", d["id"]), dossier, int(d.get("api", 0)), tuple(d.get("controles", ())),
                           tuple(d.get("plateformes", ())), interne, bool(d.get("page")))
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.error("Module illisible dans %s : %s", dossier, e)
        return None


def decouvrir(chemins=()):
    """{id: Descripteur} des modules trouvés, sans rien importer."""
    trouves = {}
    for racine, interne in ((DOSSIER, True), *((Path(os.path.expandvars(str(c))), False) for c in chemins)):
        try:
            dossiers = sorted(p for p in racine.iterdir() if (p / "module.toml").is_file())
        except OSError as e:
            log.warning("Dossier de modules illisible : %s", e)
            continue
        for dossier in dossiers:
            d = _lire(dossier, interne)
            if d is None:
                continue
            if d.id in trouves:
                log.warning("Module %s en double : %s ignoré", d.id, dossier)
                continue
            trouves[d.id] = d
    return trouves


def catalogue(chemins=()):
    """{type de contrôle: id du module qui le fournit}, sans rien importer."""
    return {t: d.id for d in decouvrir(chemins).values() for t in d.controles}


def _importer(d):
    if d.interne:
        return importlib.import_module(f"statusdots.modules.{d.id}")
    nom = f"statusdots_module_{d.id}"
    spec = importlib.util.spec_from_file_location(nom, d.dossier / "__init__.py", submodule_search_locations=[str(d.dossier)])
    paquet = importlib.util.module_from_spec(spec)
    sys.modules[nom] = paquet
    try:
        spec.loader.exec_module(paquet)
    except BaseException:
        del sys.modules[nom]
        raise
    return paquet


class Registre:
    """Modules actifs d'un moteur, et raison de l'absence de ceux qui n'ont pas pu être chargés."""

    def __init__(self, config, moteur):
        self.controles, self.erreurs = {}, {}
        self._routes, self._demarrer, self._arreter = [], [], []
        self._pages = {}
        section = config.get("modules", {})
        modules = decouvrir(section.get("chemins", ()))
        voulus = {c["type"] for c in moteur.controles}
        fournis = {t for d in modules.values() for t in d.controles}
        for t in voulus - fournis:
            self.erreurs[t] = f"type de contrôle inconnu : {t}"
        for d in modules.values():
            if voulus & set(d.controles) or d.id in config or (d.page and "onglet" in config):
                self._charger(d, config, moteur)

    def _charger(self, d, config, moteur):
        try:
            if d.api != API:
                raise Indisponible(f"module {d.nom} : API {d.api}, ce programme attend {API}")
            if d.plateformes and nom_plateforme() not in d.plateformes:
                raise Indisponible(f"module {d.nom} : {', '.join(d.plateformes)} seulement")
            ctx = Contexte(d.id, config.get(d.id, {}), moteur.dossier, moteur, jetons, plateformes.actuelle(),
                           logging.getLogger(f"statusdots.module.{d.id}"))
            module = _importer(d).creer(ctx)
            fournis = module.get("controles", {})
        except Indisponible as e:
            return self._refuser(d, str(e))
        except Exception as e:  # un module cassé ne doit empêcher ni le service ni les autres modules
            log.exception("Module %s en échec au chargement", d.id)
            return self._refuser(d, f"module {d.nom} en erreur : {type(e).__name__}: {e}")
        self._routes.extend(module.get("routes", ()))
        self._pages[d.id] = d
        if module.get("demarrer"):
            self._demarrer.append(module["demarrer"])
        if module.get("arreter"):
            self._arreter.append(module["arreter"])
        for t in d.controles:
            if t in fournis:
                self.controles[t] = (fournis[t], ctx)
            else:
                self.erreurs[t] = f"module {d.nom} : contrôle {t} non fourni"
        log.info("Module chargé : %s", d.id)

    def _refuser(self, d, raison):
        for t in d.controles:
            self.erreurs[t] = raison

    def pages(self):
        """Fichiers de page des modules actifs : [{"id", "js", "css"}], dans l'ordre de chargement."""
        return [{"id": i, **{cle: f"/modules/{i}/page.{cle}" if (d.dossier / f"page.{cle}").is_file() else None for cle in ("js", "css")}}
                for i, d in self._pages.items() if (d.dossier / "page.js").is_file() or (d.dossier / "page.css").is_file()]

    def page_fichier(self, ident, nom):
        """Chemin de page.js ou page.css d'un module actif ; None pour tout autre fichier."""
        d = self._pages.get(ident)
        f = d.dossier / nom if d and nom in ("page.js", "page.css") else None
        return f if f and f.is_file() else None

    def routes(self):
        return list(self._routes)

    def demarrer(self):
        for f in self._demarrer:
            try:
                f()
            except Exception:
                log.exception("Démarrage d'un module en échec")

    def arreter(self, redemarrage=False):
        for f in self._arreter:
            try:
                f(redemarrage)
            except Exception:
                log.exception("Arrêt d'un module en échec")

    def controle(self, type_):
        """(objet avec controler, contexte) ; lève Indisponible si le module n'a pas pu fournir ce type."""
        try:
            return self.controles[type_]
        except KeyError:
            raise Indisponible(self.erreurs.get(type_, f"type de contrôle inconnu : {type_}")) from None
