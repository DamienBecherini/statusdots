"""Serveur web local : page complète et API JSON.

  GET  /                  page complète (web/index.html)
  GET  /static/<fichier>  fichiers de web/
  GET  /api/etat          état de tous les contrôles, regroupés
  GET  /api/historique    changements d'état récents (?cle=… pour un seul contrôle)
  GET  /api/flux?sujets=etat,onglet,…  flux d'événements (SSE, voir flux.py) : état complet de chaque sujet
                          à la connexion, puis à chaque changement ; sujets des modules (ex. ia) compris
  POST /api/relancer      relance tous les contrôles maintenant
Les modules ajoutent leurs routes (registre.Route) : /api/battement (relais), /api/ia (ia_locale), /api/services (service_local), /api/taches, /api/connexion.
Service du serveur (sans section [onglet]) : seules les routes ci-dessus existent.
  GET  /onglet            page « Nouvel onglet » (web/onglet.html)
  GET  /api/onglet        réglages de cette page ([onglet] de la configuration) + photo de fond
  POST /api/fond/<action> photo de fond : precedente, suivante, pause (bascule)
  GET  /api/fond/prochaine  photo du prochain onglet, pour la précharger
  POST /api/fond/favori|exclure|supprimer  ({"id"}) favori (bascule), « ne plus voir », image locale à la Corbeille
  GET  /api/exclusions    photos exclues ; POST /api/exclusions/<id>/retirer : ne plus l'exclure
  GET  /api/images        dossier des images locales et nombre d'images ; /api/images/fichier?nom=… : une image
  POST /api/images/ouvrir ouvre ce dossier dans l'Explorateur
  GET  /api/donnees       dossiers actuels des données et des images
  POST /api/donnees/choisir|analyser|appliquer   changement d'emplacement ({"quoi", "chemin", "action"}),
                          suivi d'un redémarrage du service
  POST /api/onglet/reglages  enregistre les réglages de la page (JSON complet) ; /api/onglet/reinitialiser
  POST /api/action        lance l'action d'un contrôle ({"tache"} : seulement une action déclarée dans la
                          configuration, tâche planifiée Windows ou commande SSH, voir actions.py) ; PC et serveur
  GET  /api/onglet/pages  fichiers page.js et page.css des modules actifs ; /modules/<id>/page.js|page.css : ces fichiers
Identification des navigateurs (section [auth], voir authentification.py) ; mode « integre » seulement :
  GET  /auth/connexion    page de connexion (?suite=/chemin : page où revenir)
  POST /auth/connexion    {"utilisateur", "mot_de_passe", "suite"} → cookie de session ; /auth/logout : le retire
"""
import hmac
import io
import json
import logging
import mimetypes
import os
import subprocess
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import location, tokens
from .authentication import Authentication, is_local, next_safe
from .events import MAX_SUBSCRIBERS, broadcast
from .adapters import platforms
from .registry import Request

WEB = Path(__file__).parent / "web"
log = logging.getLogger(__name__)


def write_no_origin_allowed(address, authorization, token):
    """POST sans en-tête Origin : tout navigateur l'envoie, donc c'est un programme. Accepté depuis ce poste
    même (PC : lien des notifications, outils locaux), ou avec le jeton partagé (« Authorization: Bearer »,
    ex. le PC qui relaie une action ou une relance au serveur). Sinon, n'importe quel appareil du réseau
    pourrait lancer les actions déclarées du serveur. `jeton` : fonction qui le lit, appelée seulement
    s'il sert (sops : une ou deux secondes la première fois)."""
    if is_local(address):
        return True
    provided = authorization[7:].strip() if authorization[:7].lower() == "bearer " else ""
    if not provided:
        return False
    expected = token()
    return bool(expected) and hmac.compare_digest(provided.encode(), expected.encode())


class _Server(ThreadingHTTPServer):
    # Sous Windows, cette option laisserait un second programme écouter sur le même port : il ne verrait pas qu'il est déjà lancé.
    allow_reuse_address = os.name != "nt"


def create(engine, port, prefs=None, tab=None, restart=None, listen="127.0.0.1", hosts=(), page=None,
          auth=None):
    """onglet : section [onglet] de la configuration ; absente (service du serveur), pas de page « Nouvel
    onglet ». ecoute : adresse d'écoute ; hotes : noms ou adresses par lesquels on joint le service
    (en plus de 127.0.0.1 et localhost). auth : Authentification (section [auth]) ; absente : mode « integre »
    sans mot de passe, donc seuls ce poste et les porteurs du jeton sont acceptés."""
    auth = auth or Authentication()
    complete = tab is not None
    routes = engine.registry.routes()
    if complete:
        from .exclusions import Exclusions
        from .backgrounds import Backgrounds
        from .local_images import LocalImages
        from .tab_settings import TabSettings
        settings = TabSettings(engine.folder / "tab.json", tab)
        local = LocalImages(tab.get("images_folder", r"%USERPROFILE%\Pictures\Nouvel onglet"))
        exclusions = Exclusions(engine.folder / "exclusions.json")
        backgrounds = Backgrounds(tab, prefs, settings.background, local, exclusions)
    from .actions import Actions
    launcher = Actions(engine)  # aussi sur le serveur : actions déclarées par sa configuration
    # Sujets du flux d'événements : l'état (le même que /api/etat ; « maj », l'heure de génération, ne compte
    # pas comme un changement) et, avec la page Nouvel onglet, ses réglages (onglets ouverts synchronisés).
    engine.events.topic("state", lambda: {**engine.state(), "page": page or {}}, ignore=("updated",))
    if complete:
        engine.events.topic("tab", lambda: {"settings": settings.read()})
    names = {"127.0.0.1", "localhost", *hosts}
    # Avec le port (accès direct) ou sans (derrière un mandataire HTTPS, ex. Caddy : Host « supervision.exemple »).
    hosts_ok = {f"{h}:{port}" for h in names} | set(hosts)
    origins = {f"{schema}://{h}" for h in hosts_ok for schema in ("http", "https")}
    svc = engine.service
    service_token = lambda: tokens.read(svc.get("token", "SUPERVISION_JETON"), svc)  # noqa: E731

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # pas de journal par requête

        def _send(self, code, body, type_="application/json; charset=utf-8", cache="no-store", headers=()):
            if isinstance(body, (dict, list)):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", type_)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            for name, value in headers:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def _access_refused(self):
            """Identification (section [auth]) : ce poste, le jeton partagé, puis le mode choisi. Refus : une page
            redirige vers la connexion (mode integre), l'API répond 401 (les pages se rechargent, voir flux.js)."""
            address = self.client_address[0]
            if write_no_origin_allowed(address, self.headers.get("Authorization", ""), service_token):
                return False
            if auth.identifier(address, self.headers):
                return False
            path = urllib.parse.urlsplit(self.path).path
            if auth.mode == "builtin" and self.command == "GET" and not path.startswith("/api/"):
                target = "/auth/login?next=" + urllib.parse.quote(next_safe(self.path), safe="")
                self._send(303, b"", "text/plain", headers=[("Location", target)])
            elif auth.mode == "proxy":
                self._send(403, {"error": "accès seulement par le mandataire d'identification"})
            else:
                self._send(401, {"error": "identification requise", "login": "/auth/login"})
            return True

        def _auth_handled(self):
            """Routes /auth/* (mode integre) ; ailleurs, refus si l'identification manque. True : réponse envoyée."""
            url = urllib.parse.urlsplit(self.path)
            if not url.path.startswith("/auth/"):
                return self._access_refused()
            if auth.mode != "builtin":
                self._send(404, {"error": "not_found"})
            elif url.path == "/auth/login" and self.command == "GET":
                self._send(200, (WEB / "login.html").read_bytes(), "text/html; charset=utf-8")
            elif url.path == "/auth/login" and self.command == "POST":
                try:
                    c = self._body()
                except ValueError as e:
                    self._send(400, {"error": str(e)})
                    return True
                code, message, cookie = auth.connect(self.client_address[0], c.get("user", ""),
                                                       c.get("password", ""))
                if cookie:
                    self._send(200, {"next": next_safe(c.get("next"))}, headers=[("Set-Cookie", cookie)])
                else:
                    self._send(code, {"error": message})
            elif url.path == "/auth/logout" and self.command == "POST":
                self._send(200, {"ok": True}, headers=[("Set-Cookie", auth.disconnect())])
            else:
                self._send(404, {"error": "not_found"})
            return True

        def _host_refused(self):
            # Pas d'en-tête CORS : seules nos propres pages lisent l'API. Le contrôle de l'en-tête
            # Host bloque en plus le « DNS rebinding » (un site qui se ferait passer pour 127.0.0.1).
            # Pour les écritures (POST), l'en-tête Origin doit être le nôtre : un autre site ouvert dans
            # le navigateur ne peut pas ajouter ou supprimer des tâches à notre place. Sans Origin (un
            # programme) : ce poste même, ou le jeton partagé (ecriture_sans_origine_permise).
            origin = self.headers.get("Origin")
            if self.headers.get("Host") in hosts_ok and (
                    self.command == "GET" or origin in origins
                    or (origin is None and write_no_origin_allowed(
                        self.client_address[0], self.headers.get("Authorization", ""), service_token))):
                return False
            self._send(403, {"error": "hôte refusé"})
            return True

        def _body(self, maximum=4096):
            length = min(int(self.headers.get("Content-Length") or 0), maximum)
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("objet JSON attendu")
            return body

        def _data(self, action):
            """Emplacement des données et des images : choisir (sélecteur Windows), analyser, appliquer."""
            try:
                c = self._body()
                what = c.get("what")
                if what not in ("data", "images"):
                    raise ValueError("« quoi » : donnees ou images")
                current = engine.folder if what == "data" else local.folder
                if action == "choose":
                    return self._send(200, {"path": platforms.current().choose_folder(current)})
                if action == "analyze":
                    return self._send(200, location.analyze(what, c["path"], current))
                if action == "apply":
                    info = location.analyze(what, c["path"], current)
                    if info.get("error") or info["same"]:
                        raise ValueError(info.get("error") or "C'est déjà l'emplacement actuel.")
                    if what == "data":
                        if c["action"] not in ("move", "use", "replace"):
                            raise ValueError("action inconnue")
                        engine.save_now()  # derniers résultats écrits avant la copie
                        message = location.move_data(current, c["path"], c["action"])
                    else:
                        if c["action"] not in ("merge", "use"):
                            raise ValueError("action inconnue")
                        message = location.move_images(current, c["path"], c["action"])
                    log.info("Emplacement (%s) : %s", what, message)
                    self._send(200, {"message": message, "restarting": bool(restart)})
                    if restart:
                        threading.Timer(0.5, restart).start()  # après l'envoi de la réponse
                    return
            except (KeyError, ValueError, OSError, subprocess.SubprocessError) as e:
                return self._send(400, {"error": str(e)})
            self._send(404, {"error": "not_found"})

        def _route(self):
            path = urllib.parse.urlsplit(self.path).path
            return next((r for r in routes if r.method == self.command
                         and (path.startswith(r.path) if r.prefix else path == r.path)), None)

        def _handle(self, route):
            url = urllib.parse.urlsplit(self.path)
            fetch = Request(self.command, url.path, urllib.parse.parse_qs(url.query), self.headers, self._body)
            try:
                response = route.function(fetch)
            except (KeyError, ValueError, OSError, subprocess.SubprocessError) as e:
                log.warning("%s : %s", self.path, e)
                return self._send(400, {"error": str(e)})
            code, body = response if isinstance(response, tuple) else (200, response)
            self._send(code, body)

        def _route_handled(self):
            """Route d'un module : traitée (ou refusée) ici ; sinon False, le cœur continue, contrôle d'hôte fait."""
            route = self._route()
            if route and route.public:
                self._handle(route)
                return True
            if self._host_refused() or self._auth_handled():
                return True
            if route:
                self._handle(route)
                return True
            return False

        def _flow(self, topics):
            """Flux SSE : tient la connexion (un fil du service) jusqu'au départ du client."""
            known = [s for s in dict.fromkeys(topics) if s in engine.events.sources]
            if not known:
                return self._send(400, {"error": "sujets possibles : " + ", ".join(engine.events.sources)})
            if not engine.events.enter():
                return self._send(503, {"error": f"plus de {MAX_SUBSCRIBERS} abonnés au flux"})
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Accel-Buffering", "no")
                self.end_headers()

                def write(text):
                    self.wfile.write(text.encode("utf-8"))
                    self.wfile.flush()
                broadcast(engine.events, known, write)
            except OSError:          # client parti (onglet fermé ou masqué, veille) : fin normale
                pass
            finally:
                engine.events.exit()
                self.close_connection = True

        def do_GET(self):
            if self._route_handled():
                return
            url = urllib.parse.urlsplit(self.path)
            q = urllib.parse.parse_qs(url.query)
            if url.path == "/api/events":
                return self._flow(",".join(q.get("topics", ["state"])).split(","))
            if not complete and url.path not in ("/", "/index.html", "/api/state", "/api/history") \
                    and not url.path.startswith("/static/"):
                return self._send(404, {"error": "not_found"})
            if url.path == "/api/state":
                return self._send(200, {**engine.state(), "page": page or {}})
            if url.path == "/api/history":
                return self._send(200, engine.history(q.get("key", [None])[0]))
            if url.path == "/api/tab":
                return self._send(200, {"settings": settings.read(), "background_image": backgrounds.for_new_tab()})
            if url.path == "/api/exclusions":
                return self._send(200, exclusions.list())
            if url.path == "/api/data":
                return self._send(200, {"data": str(engine.folder), "images": str(local.folder)})
            if url.path == "/api/images":
                return self._send(200, {"folder": str(local.folder), "count": len(local.list())})
            if url.path == "/api/images/file":
                f = local.path(q.get("name", [""])[0])
                if not f:
                    return self._send(404, {"error": "image introuvable"})
                return self._send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "image/jpeg",
                                     cache="private, max-age=86400")
            if url.path == "/api/background/upcoming":
                return self._send(200, {"photo": backgrounds.upcoming()})
            if url.path == "/api/tab/pages":
                return self._send(200, engine.registry.pages())
            if url.path.startswith("/modules/"):
                ident, _, name = url.path.removeprefix("/modules/").partition("/")
                f = engine.registry.page_file(ident, name)
                if not f:
                    return self._send(404, {"error": "not_found"})
                return self._send(200, f.read_bytes(), ("text/javascript" if name.endswith(".js") else "text/css") + "; charset=utf-8")
            pages = {"/": "index.html", "/index.html": "index.html", "/tab": "tab.html",
                     "/onglet": "tab.html"}   # TRANSITION(english-v1): remove in wave 3 (installed new tab extensions)
            name = pages.get(url.path) or url.path.removeprefix("/static/")
            file = (WEB / name).resolve()
            if WEB.resolve() not in file.parents or not file.is_file():
                return self._send(404, {"error": "not_found"})
            type_ = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
            if type_.startswith("text/") or type_ == "application/javascript":
                type_ += "; charset=utf-8"
            self._send(200, file.read_bytes(), type_)

        def do_POST(self):
            # Corps lu d'avance : une réponse envoyée sans l'avoir lu (refus, /api/relancer) fait couper la connexion par Windows.
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 1_000_000:
                self.rfile = io.BytesIO(self.rfile.read(length))
            if self._route_handled():
                return
            if self.path == "/api/rerun":
                engine.rerun()
                return self._send(202, {"ok": True})
            if self.path == "/api/action":  # PC et serveur (ex. sauvegarde distante lancée en SSH)
                try:
                    return self._send(202, launcher.launch(str(self._body().get("task", ""))))
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            if not complete:
                return self._send(404, {"error": "not_found"})
            actions = {"/api/background/previous": backgrounds.previous, "/api/background/next": backgrounds.next,
                       "/api/background/pause": backgrounds.toggle_pause}
            if self.path in actions:
                return self._send(200, actions[self.path]())
            if self.path == "/api/tab/settings":
                length = int(self.headers.get("Content-Length") or 0)
                if length > 200_000:
                    return self._send(413, {"error": "réglages trop volumineux"})
                try:
                    response = settings.write(json.loads(self.rfile.read(length)))
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
                engine.events.signal("tab")      # les autres onglets ouverts se mettent à jour
                return self._send(200, response)
            # Photo affichée : favori (bascule), « ne plus voir », suppression d'une image locale.
            gestures = {"/api/background/favorite": backgrounds.toggle_favorite, "/api/background/exclude": backgrounds.exclude,
                      "/api/background/delete": backgrounds.delete_local}
            if self.path in gestures:
                try:
                    return self._send(200, gestures[self.path](self._body()["id"]))
                except (KeyError, ValueError, OSError) as e:
                    log.warning("%s : %s", self.path, e)
                    return self._send(400, {"error": str(e)})
            if self.path.startswith("/api/exclusions/") and self.path.endswith("/remove"):
                ident = urllib.parse.unquote(self.path.removeprefix("/api/exclusions/").removesuffix("/remove"))
                return self._send(200, exclusions.remove(ident))
            if self.path.startswith("/api/data/"):
                return self._data(self.path.removeprefix("/api/data/"))
            if self.path == "/api/images/open":
                try:
                    local.open()
                except (ValueError, OSError) as e:
                    return self._send(400, {"error": str(e)})
                return self._send(200, {"ok": True})
            if self.path == "/api/tab/reset":
                response = settings.reset()
                engine.events.signal("tab")
                return self._send(200, response)
            self._send(404, {"error": "not_found"})

    # PC : 127.0.0.1 seulement, rien n'est exposé sur le réseau. Serveur : `ecoute` de la configuration.
    return _Server((listen, port), Handler)
