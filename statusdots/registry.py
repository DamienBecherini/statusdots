"""Modules: discovery, loading and access to the checks.

A module is a folder with:
    module.toml    id, name, api (= API), checks (provided types), platforms (optional: windows, linux, macos)
    page.js, page.css (optional): part of the module in the new tab page; `page = true` in module.toml enables it as soon as this page exists
    __init__.py    def create(ctx) -> dictionary, each key optional:
                     checks     {type: object with check(params, ctx)}
                     routes     [Route] of the web service
                     start      function without argument called once the service is started
                     stop       function(restarting: bool) called when the service stops

They are looked up in statusdots/modules/, then in the `paths` folders of the [modules] section (for the same id,
the first one found is kept). A module is only imported when it is used: a check of the configuration uses one of
its types, or the configuration has a section named after it. A broken or missing module only gives a grey dot.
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
    """`function(request)` returns the body (code 200) or (code, body). ValueError, KeyError or OSError: response 400.
    public: outside the Host and Origin check, to keep for a route protected otherwise (token)."""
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
    body: object               # body(maximum=4096): JSON object sent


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
    """What a module receives from the core."""
    id: str
    config: dict                # section of the configuration named after the module ({} without section)
    folder: Path               # data folder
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
    """{id: Descriptor} of the modules found, without importing anything."""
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
    """{check type: id of the module that provides it}, without importing anything."""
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
    """Active modules of an engine, and reason why the others could not be loaded."""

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
        except Exception as e:  # a broken module must prevent neither the service nor the other modules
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
        """Page files of the active modules: [{"id", "js", "css"}], in loading order."""
        return [{"id": i, **{key: f"/modules/{i}/page.{key}" if (d.folder / f"page.{key}").is_file() else None for key in ("js", "css")}}
                for i, d in self._pages.items() if (d.folder / "page.js").is_file() or (d.folder / "page.css").is_file()]

    def page_file(self, ident, name):
        """Path of page.js or page.css of an active module; None for any other file."""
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
        """(object with check, context); raises Unavailable when the module could not provide this type."""
        try:
            return self.checks[type_]
        except KeyError:
            raise Unavailable(self.errors.get(type_, f"type de contrôle inconnu : {type_}")) from None
