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

from . import tokens
from .adapters import platforms
from .model import Unavailable

log = logging.getLogger(__name__)
API = 1
FOLDER = Path(__file__).resolve().parent / "modules"


@dataclass
class Route:
    """`fonction(requete)` renvoie le corps (code 200) ou (code, corps). ValueError, KeyError ou OSError : réponse 400.
    public : hors du contrôle Host et Origin, à réserver à une route protégée autrement (jeton)."""
    method: str
    path: str
    function: object
    prefix: bool = False
    public: bool = False


@dataclass
class Request:
    method: str
    path: str
    params: dict
    headers: object
    body: object               # corps(maximum=4096) : objet JSON envoyé


@dataclass
class Descriptor:
    id: str
    name: str
    folder: Path
    api: int
    checks: tuple = ()
    platforms: tuple = ()
    internal: bool = False
    page: bool = False


@dataclass
class Context:
    """Ce qu'un module reçoit du cœur."""
    id: str
    config: dict                # section de la configuration au nom du module ({} sans section)
    folder: Path               # dossier des données
    engine: object
    secrets: object             # port Secrets
    platform: object          # port Plateforme
    log: logging.Logger = field(repr=False, default=None)


def platform_name():
    return {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")


def _read(folder, internal):
    try:
        d = tomllib.loads((folder / "module.toml").read_text(encoding="utf-8"))
        return Descriptor(d["id"], d.get("name", d["id"]), folder, int(d.get("api", 0)), tuple(d.get("checks", ())),
                           tuple(d.get("platforms", ())), internal, bool(d.get("page")))
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.error("Module illisible dans %s : %s", folder, e)
        return None


def discover(paths=()):
    """{id: Descripteur} des modules trouvés, sans rien importer."""
    found = {}
    for root, internal in ((FOLDER, True), *((Path(os.path.expandvars(str(c))), False) for c in paths)):
        try:
            folders = sorted(p for p in root.iterdir() if (p / "module.toml").is_file())
        except OSError as e:
            log.warning("Dossier de modules illisible : %s", e)
            continue
        for folder in folders:
            d = _read(folder, internal)
            if d is None:
                continue
            if d.id in found:
                log.warning("Module %s en double : %s ignoré", d.id, folder)
                continue
            found[d.id] = d
    return found


def catalog(paths=()):
    """{type de contrôle: id du module qui le fournit}, sans rien importer."""
    return {t: d.id for d in discover(paths).values() for t in d.checks}


def _import(d):
    if d.internal:
        return importlib.import_module(f"statusdots.modules.{d.id}")
    name = f"statusdots_module_{d.id}"
    spec = importlib.util.spec_from_file_location(name, d.folder / "__init__.py", submodule_search_locations=[str(d.folder)])
    package = importlib.util.module_from_spec(spec)
    sys.modules[name] = package
    try:
        spec.loader.exec_module(package)
    except BaseException:
        del sys.modules[name]
        raise
    return package


# TRANSITION(english-v1): remove in wave 3 (old French name of a module section, still read)
OLD_SECTIONS = {"local_service": "service_local"}


def _section(config, ident):
    """Configuration section of a module (None when absent), including its old name during the transition."""
    section = config.get(ident)
    old = config.get(OLD_SECTIONS.get(ident, ""))
    if old is None:
        return section
    if section is None:
        return old
    return [*section, *old] if isinstance(section, list) and isinstance(old, list) else section


class Registry:
    """Modules actifs d'un moteur, et raison de l'absence de ceux qui n'ont pas pu être chargés."""

    def __init__(self, config, engine):
        self.checks, self.errors = {}, {}
        self._routes, self._start, self._stop = [], [], []
        self._pages = {}
        section = config.get("modules", {})
        modules = discover(section.get("paths", ()))
        wanted = {c["type"] for c in engine.checks}
        provided = {t for d in modules.values() for t in d.checks}
        for t in wanted - provided:
            self.errors[t] = f"type de contrôle inconnu : {t}"
        for d in modules.values():
            if wanted & set(d.checks) or _section(config, d.id) is not None or (d.page and "tab" in config):
                self._load(d, config, engine)

    def _load(self, d, config, engine):
        try:
            if d.api != API:
                raise Unavailable(f"module {d.name} : API {d.api}, ce programme attend {API}")
            if d.platforms and platform_name() not in d.platforms:
                raise Unavailable(f"module {d.name} : {', '.join(d.platforms)} seulement")
            ctx = Context(d.id, _section(config, d.id) or {}, engine.folder, engine, tokens, platforms.current(),
                           logging.getLogger(f"statusdots.module.{d.id}"))
            module = _import(d).create(ctx)
            provided = module.get("checks", {})
        except Unavailable as e:
            return self._refuse(d, str(e))
        except Exception as e:  # un module cassé ne doit empêcher ni le service ni les autres modules
            log.exception("Module %s en échec au chargement", d.id)
            return self._refuse(d, f"module {d.name} en erreur : {type(e).__name__}: {e}")
        self._routes.extend(module.get("routes", ()))
        self._pages[d.id] = d
        if module.get("start"):
            self._start.append(module["start"])
        if module.get("stop"):
            self._stop.append(module["stop"])
        for t in d.checks:
            if t in provided:
                self.checks[t] = (provided[t], ctx)
            else:
                self.errors[t] = f"module {d.name} : contrôle {t} non fourni"
        log.info("Module chargé : %s", d.id)

    def _refuse(self, d, reason):
        for t in d.checks:
            self.errors[t] = reason

    def pages(self):
        """Fichiers de page des modules actifs : [{"id", "js", "css"}], dans l'ordre de chargement."""
        return [{"id": i, **{key: f"/modules/{i}/page.{key}" if (d.folder / f"page.{key}").is_file() else None for key in ("js", "css")}}
                for i, d in self._pages.items() if (d.folder / "page.js").is_file() or (d.folder / "page.css").is_file()]

    def page_file(self, ident, name):
        """Chemin de page.js ou page.css d'un module actif ; None pour tout autre fichier."""
        d = self._pages.get(ident)
        f = d.folder / name if d and name in ("page.js", "page.css") else None
        return f if f and f.is_file() else None

    def routes(self):
        return list(self._routes)

    def start(self):
        for f in self._start:
            try:
                f()
            except Exception:
                log.exception("Démarrage d'un module en échec")

    def stop(self, restarting=False):
        for f in self._stop:
            try:
                f(restarting)
            except Exception:
                log.exception("Arrêt d'un module en échec")

    def check(self, type_):
        """(objet avec controler, contexte) ; lève Indisponible si le module n'a pas pu fournir ce type."""
        try:
            return self.checks[type_]
        except KeyError:
            raise Unavailable(self.errors.get(type_, f"type de contrôle inconnu : {type_}")) from None
