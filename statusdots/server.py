"""Local web server: complete page and JSON API.

  GET  /                  complete page (web/index.html)
  GET  /static/<file>     files of web/
  GET  /api/state         state of all the checks, grouped
  GET  /api/history       recent changes of state (?key=… for a single check)
  GET  /api/events?topics=state,tab,…  event stream (SSE, see events.py): complete state of each topic on
                          connection, then on each change; topics of the modules (for example ai) included
  POST /api/rerun         runs all the checks again now
  GET  /api/mutes         muted dots (mutes.py); POST /api/mutes {"pattern", "reason", "until", "lift_on_ok"}: mutes
                          (or changes the mute); POST /api/mutes/remove {"pattern"}: unmutes. A dot relayed from
                          the server: forwarded to it.
The modules add their routes (registry.Route): /api/heartbeat (relay), /api/ai (local_ai), /api/services
(local_service), /api/tasks, /api/connection.
Service of the server (without [tab] section): only the routes above exist.
  GET  /tab               new tab page (web/tab.html)
  GET  /api/tab           settings of this page ([tab] of the configuration) + background photo
  POST /api/background/<action>  background photo: previous, next, pause (toggle)
  GET  /api/background/upcoming  photo of the next tab, to preload it
  POST /api/background/favorite|exclude|delete  ({"id"}) favourite (toggle), "do not show again", local image to
                          the Recycle Bin
  GET  /api/exclusions    excluded photos; POST /api/exclusions/<id>/remove: no longer exclude it
  GET  /api/images        local images folder and number of images; /api/images/file?name=…: one image
  POST /api/images/open   opens this folder in the Explorer
  GET  /api/data          current folders of the data and of the images
  POST /api/data/choose|analyze|apply   change of location ({"what", "path", "action"}), followed by a restart of
                          the service
  POST /api/tab/settings  saves the settings of the page (complete JSON); /api/tab/reset
  POST /api/action        runs the action of a check ({"task"}: only an action declared in the configuration,
                          Windows scheduled task or SSH command, see actions.py); PC and server
  GET  /api/tab/pages     page.js and page.css files of the active modules; /modules/<id>/page.js|page.css: these files
Identification of the browsers ([auth] section, see authentication.py); "builtin" mode only:
  GET  /auth/login        sign-in page (?next=/path: page to return to)
  POST /auth/login        {"user", "password", "next"} → session cookie; /auth/logout: removes it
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
from .authentication import Authentication, from_this_machine, next_safe
from .events import MAX_SUBSCRIBERS, broadcast
from .adapters import platforms
from .registry import Request

WEB = Path(__file__).parent / "web"
log = logging.getLogger(__name__)
# What makes the dashboard installable on a phone's home screen: public files, given without identification in every
# mode, because a browser fetches the manifest without the session (cookie or proxy sign-in). The Host check still
# applies, and nothing else is opened.
INSTALLABLE = {"/static/manifest.webmanifest", "/static/icon-192.png", "/static/icon-512.png"}
mimetypes.add_type("application/manifest+json", ".webmanifest")
# Served with "nosniff": a script or a style sheet must carry its real type, whatever the Windows registry says.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
BODY_MAX = 1_000_000     # bytes of a request body; beyond, refused without being read
READ_TIMEOUT = 30        # seconds: a client that stops sending in the middle of a request is cut off
# Pages shown in a frame only by this service itself; the new tab page also by the Firefox extension (moz-extension:),
# which shows it in a frame to keep the address bar empty. Another site cannot hide a page of the service under its own.
FRAMES = "frame-ancestors 'self'"
FRAMES_TAB = "frame-ancestors 'self' moz-extension:"


def _web_file(name):
    """File of web/ named by a relative path of the URL, or None. Checked before the file system is touched: on
    Windows, a path like "//host/share/x.js" would already open a network connection (SMB) to that host."""
    parts = name.split("/")
    if any(p in ("", ".", "..") or "\\" in p or ":" in p for p in parts):
        return None
    f = WEB.joinpath(*parts)
    return f if f.is_file() else None


def write_no_origin_allowed(local, authorization, token):
    """POST without Origin header: every browser sends one, so this is a program. Accepted from this machine itself
    (`local`, see authentication.from_this_machine; PC: link of the notifications, local tools), or with the shared
    token ("Authorization: Bearer", for example the PC that relays an action or a rerun to the server). Otherwise, any device of the network could run the declared
    actions of the server. `token`: function that reads it, called only when needed (sops: one or two seconds the
    first time)."""
    if local:
        return True
    provided = authorization[7:].strip() if authorization[:7].lower() == "bearer " else ""
    if not provided:
        return False
    expected = token()
    return bool(expected) and hmac.compare_digest(provided.encode(), expected.encode())


class _Server(ThreadingHTTPServer):
    # On Windows, this option would let a second program listen on the same port: it would not see that it already runs.
    allow_reuse_address = os.name != "nt"


def create(engine, port, prefs=None, tab=None, restart=None, listen="127.0.0.1", hosts=(), page=None,
          auth=None):
    """tab: [tab] section of the configuration; absent (service of the server), no new tab page. listen: listening
    address; hosts: names or addresses through which the service is reached (besides 127.0.0.1 and localhost).
    auth: Authentication ([auth] section); absent: "builtin" mode without password, so only this machine and the
    holders of the token are accepted."""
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
    launcher = Actions(engine)  # also on the server: actions declared by its configuration
    # Topics of the event stream: the state (the same as /api/state; "updated", the generation time, does not count
    # as a change) and, with the new tab page, its settings (open tabs kept in sync).
    engine.events.topic("state", lambda: {**engine.state(), "page": page or {}}, ignore=("updated",))
    if complete:
        engine.events.topic("tab", lambda: {"settings": settings.read()})
    names = {"127.0.0.1", "localhost", *hosts}
    # With the port (direct access) or without (behind an HTTPS proxy, for example Caddy: Host "supervision.example").
    hosts_ok = {f"{h}:{port}" for h in names} | set(hosts)
    origins = {f"{schema}://{h}" for h in hosts_ok for schema in ("http", "https")}
    svc = engine.service
    service_token = lambda: tokens.read(svc.get("token", "SUPERVISION_TOKEN"), svc)  # noqa: E731

    class Handler(BaseHTTPRequestHandler):
        timeout = READ_TIMEOUT

        def log_message(self, *args):
            pass  # no log per request

        def _local(self):
            """A program of this machine talking to the service directly (not through a reverse proxy, see
            from_this_machine); in proxy mode, never the address of a declared proxy."""
            address = self.client_address[0]
            relayed = auth.mode == "proxy" and auth.from_proxy(address)
            return from_this_machine(address, self.headers, port) and not relayed

        def _length(self):
            """Length of the body announced by the client; -1 when it is unreadable or negative."""
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return -1
            return n if n >= 0 else -1

        def _send(self, code, body, type_="application/json; charset=utf-8", cache="no-store", headers=()):
            if isinstance(body, (dict, list)):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", type_)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            if urllib.parse.urlsplit(self.path).path == "/tab":
                self.send_header("Content-Security-Policy", FRAMES_TAB)
            else:
                self.send_header("Content-Security-Policy", FRAMES)
                self.send_header("X-Frame-Options", "SAMEORIGIN")
            for name, value in headers:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def _access_refused(self):
            """Identification ([auth] section): this machine, the shared token, then the chosen mode. Refusal: a page
            redirects to the sign-in (builtin mode), the API answers 401 (the pages reload, see events.js)."""
            address = self.client_address[0]
            if write_no_origin_allowed(self._local(), self.headers.get("Authorization", ""), service_token):
                return False
            if auth.identifier(address, self.headers):
                return False
            path = urllib.parse.urlsplit(self.path).path
            if self.command == "GET" and path in INSTALLABLE:
                return False
            if auth.mode == "builtin" and self.command == "GET" and not path.startswith("/api/"):
                target = "/auth/login?next=" + urllib.parse.quote(next_safe(self.path), safe="")
                self._send(303, b"", "text/plain", headers=[("Location", target)])
            elif auth.mode == "proxy":
                self._send(403, {"error": "accès seulement par le mandataire d'identification"})
            else:
                self._send(401, {"error": "identification requise", "login": "/auth/login"})
            return True

        def _auth_handled(self):
            """/auth/* routes (builtin mode); elsewhere, refusal when the identification is missing. True: response sent."""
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
            # No CORS header: only our own pages read the API. The check of the Host header
            # also blocks "DNS rebinding" (a site pretending to be 127.0.0.1).
            # For writes (POST), the Origin header must be ours: another site open in the
            # browser cannot add or delete tasks in our place. Without Origin (a
            # program): this machine itself, or the shared token (write_no_origin_allowed).
            origin = self.headers.get("Origin")
            if self.headers.get("Host") in hosts_ok and (
                    self.command == "GET" or origin in origins
                    or (origin is None and write_no_origin_allowed(
                        self._local(), self.headers.get("Authorization", ""), service_token))):
                return False
            self._send(403, {"error": "hôte refusé"})
            return True

        def _body(self, maximum=4096):
            length = min(max(self._length(), 0), maximum)
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("objet JSON attendu")
            return body

        def _data(self, action):
            """Location of the data and of the images: choose (Windows picker), analyze, apply."""
            try:
                c = self._body()
                what = c.get("what")
                if what not in ("data", "images"):
                    raise ValueError("« what » : data ou images")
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
                        engine.save_now()  # last results written before the copy
                        message = location.move_data(current, c["path"], c["action"], engine.registry.data_files())
                    else:
                        if c["action"] not in ("merge", "use"):
                            raise ValueError("action inconnue")
                        message = location.move_images(current, c["path"], c["action"])
                    log.info("Emplacement (%s) : %s", what, message)
                    self._send(200, {"message": message, "restarting": bool(restart)})
                    if restart:
                        threading.Timer(0.5, restart).start()  # after the response is sent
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
            """Route of a module: handled (or refused) here; otherwise False, the core goes on, host check done."""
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
            """SSE stream: holds the connection (a thread of the service) until the client leaves."""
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
            except OSError:          # client gone (tab closed or hidden, sleep): normal end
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
            if not complete and url.path not in ("/", "/index.html", "/api/state", "/api/history", "/api/mutes") \
                    and not url.path.startswith("/static/"):
                return self._send(404, {"error": "not_found"})
            if url.path == "/api/state":
                return self._send(200, {**engine.state(), "page": page or {}})
            if url.path == "/api/mutes":
                return self._send(200, engine.mutes_list())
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
            pages = {"/": "index.html", "/index.html": "index.html", "/tab": "tab.html"}
            file = _web_file(pages.get(url.path) or url.path.removeprefix("/static/"))
            if not file:
                return self._send(404, {"error": "not_found"})
            type_ = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
            if type_.startswith("text/") or type_ == "application/javascript":
                type_ += "; charset=utf-8"
            self._send(200, file.read_bytes(), type_)

        def do_POST(self):
            # Body read beforehand: a response sent without reading it (refusal, /api/rerun) makes Windows cut the
            # connection. A length that is negative, unreadable or too large: refused without reading anything.
            length = self._length()
            if length < 0 or length > BODY_MAX:
                self.close_connection = True
                return self._send(400 if length < 0 else 413,
                                  {"error": "longueur invalide" if length < 0 else "corps de la requête trop volumineux"},
                                  headers=[("Connection", "close")])
            self.rfile = io.BytesIO(self.rfile.read(length))
            if self._route_handled():
                return
            if self.path == "/api/rerun":
                engine.rerun()
                return self._send(202, {"ok": True})
            if self.path in ("/api/mutes", "/api/mutes/remove"):  # PC and server (command line, dashboard)
                try:
                    c = self._body()
                    pattern = str(c.get("pattern") or "")
                    if self.path == "/api/mutes":
                        lift = c.get("lift_on_ok")
                        return self._send(200, engine.mute(pattern, str(c.get("reason") or ""), c.get("until"),
                                                           None if lift is None else bool(lift)))
                    removed = engine.unmute(pattern)
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
                if removed is None:
                    return self._send(404, {"error": f"aucune sourdine « {pattern} »"})
                return self._send(200, removed)
            if self.path == "/api/action":  # PC and server (for example a remote backup started over SSH)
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
                length = self._length()
                if length > 200_000:
                    return self._send(413, {"error": "réglages trop volumineux"})
                try:
                    response = settings.write(json.loads(self.rfile.read(length)))
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
                engine.events.signal("tab")      # the other open tabs update themselves
                return self._send(200, response)
            # Photo shown: favourite (toggle), "do not show again", deletion of a local image.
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

    # PC: 127.0.0.1 only, nothing is exposed on the network. Server: `listen` of the configuration.
    return _Server((listen, port), Handler)
