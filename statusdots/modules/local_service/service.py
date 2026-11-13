"""Local services (for example the dashboard of an application) started, stopped and opened from the new tab page
("Local service" module).

An exception to the read-only principle, like the local AI: only the commands declared in the configuration can be
started; the page only sends an identifier.

    [[local_service]]
    id = "my-service"                       # identifier (setting of the module)
    name = "My service"                     # displayed title
    command = ["node", "bin/my-service.js", "serve"]   # first item looked up in the PATH
    cwd = "/path/to/my-service"             # working directory of the command
    port = 4410                             # listening port: also used to stop a server started elsewhere
    url = "http://127.0.0.1:4410/"          # "Open" button
    health = "http://127.0.0.1:4410/api/health"   # health address (default: /api/health on the host of url)

State: "ready" when `health` answers, "starting" while the process started from here runs without answering yet,
"error" when it stopped by itself with a failure code (end of its log shown), otherwise "stopped" (code 0 is a
normal end, for example after the idle delay). A server started by hand in a terminal is seen "ready" and can be
stopped (process listening on `port`). Log: <data folder>/service-<id>.log. The service is not stopped with the
supervision.

Common contract (health, busy or not, stop when idle): docs/local-service.md. A service that does not follow it yet
stays "ready" as soon as `health` answers 2xx, with no notion of being busy.
"""
import http.client
import json
import logging
import shutil
import socket
import subprocess
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

from statusdots import health_contract
from statusdots.adapters import platforms
from statusdots.ports import ServiceManaged
from statusdots.system import _NO_WIN

log = logging.getLogger(__name__)

# On Windows, a connection to a closed local port only fails after about 2 s (the system retries): a stopped
# service kept the whole page waiting. A listening service accepts the connection in less than 1 ms.
CONNECTION_S = 0.3


def listen(address: str) -> bool:
    """Is something listening on the host and port of this address? (answer within CONNECTION_S)"""
    u = urlsplit(address)
    try:
        port = u.port or (443 if u.scheme == "https" else 80)
        socket.create_connection((u.hostname or "127.0.0.1", port), timeout=CONNECTION_S).close()
        return True
    except (OSError, ValueError):
        return False


def _default_health(url, path):
    u = urlsplit(url)
    return f"{u.scheme}://{u.netloc}{path}"


def declaration(p):
    """Declaration of one service with the English keys and its health address filled in."""
    if "health" in p or "name" in p or "command" in p:
        d = dict(p)
        d.setdefault("health", _default_health(d["url"], health_contract.HEALTH_PATH))
        return d
    # TRANSITION(english-v1): remove in wave 3 (old [[service_local]] entry: nom, commande, dossier, sante)
    d = {"id": p["id"], "name": p.get("nom", p["id"]), "command": p.get("commande", []), "url": p["url"]}
    if "dossier" in p:
        d["cwd"] = p["dossier"]
    if "port" in p:
        d["port"] = p["port"]
    d["health"] = p.get("sante") or _default_health(p["url"], health_contract.V1_HEALTH_PATH)
    return d


class LocalService:
    def __init__(self, p, folder, platform=None):
        self.p = declaration(p)
        self.platform = platform or platforms.current()
        self.id = self.p["id"]
        self.log = Path(folder) / f"service-{self.id}.log"
        self.process = None
        self.message = ""

    def _health(self):
        """Answer of the health address as a contract 2 dict ({} when it is not a JSON object), or None when it does
        not answer."""
        address = self.p["health"]
        if not listen(address):
            return None
        try:
            with urllib.request.urlopen(address, timeout=2) as r:
                if not 200 <= r.status < 300:
                    return None
                try:
                    d = json.loads(r.read(65536))
                except ValueError:
                    return {}
                return health_contract.normalize(d) if isinstance(d, dict) else {}
        except (OSError, http.client.HTTPException):
            return None

    def _log_tail(self, n=6):
        try:
            return "\n".join(self.log.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
        except OSError:
            return ""

    def state(self):
        launched_here = self.process is not None and self.process.poll() is None
        health = self._health()
        if health is not None:
            e = "starting" if health.get("state") == "loading" else "ready"
        elif launched_here:
            e = "starting"
        elif self.process is not None and self.process.returncode != 0:
            e = "error"
            self.message = f"arrêté tout seul (code {self.process.returncode})"
        else:
            e = "stopped"  # never started from here, or normal end (code 0: stop after the idle delay)
        follows_the_contract = bool(health and health.get("contract"))
        return {"id": self.id, "name": self.p.get("name", self.id), "state": e, "url": self.p["url"],
                "message": self.message if e == "error" else "",
                "log": self._log_tail() if e == "error" else "",
                "busy": bool(health.get("busy")) if follows_the_contract else None,  # None: the service does not say
                "activity": str(health.get("activity") or "")[:120] if follows_the_contract else "",
                "remaining_work_s": health.get("remaining_work_s") if follows_the_contract else None,
                "idle": health.get("idle") if follows_the_contract else None}

    def start(self):
        if self._health() is not None or (self.process and self.process.poll() is None):
            raise ValueError("le service tourne déjà")
        command = list(self.p["command"])
        program = shutil.which(command[0])
        if not program:
            # A path (folder renamed or moved) is not looked up in the PATH: say only that it is missing.
            where = "introuvable" if Path(command[0]).parent != Path(".") else "introuvable dans le PATH"
            raise ValueError(f"« {command[0]} » {where}")
        self.log.parent.mkdir(parents=True, exist_ok=True)
        with open(self.log, "ab") as output:
            output.write(f"\n===== {time.strftime('%d/%m/%Y %H:%M:%S')} démarrage =====\n".encode())
            output.flush()
            self.process = subprocess.Popen([program, *command[1:]], stdout=output, stderr=subprocess.STDOUT,
                                            stdin=subprocess.DEVNULL, cwd=self.p.get("cwd"),
                                            creationflags=_NO_WIN)
        self.message = ""
        log.info("Service %s lancé (pid %d)", self.id, self.process.pid)
        return self.state()

    def stop(self):
        pids = set()
        if self.process and self.process.poll() is None:
            pids.add(self.process.pid)
        if self.p.get("port"):  # also a server started elsewhere (terminal)
            pids.update(int(e["pid"]) for e in self.platform.listeners(self.p["port"]))
        for pid in pids:
            self.platform.finish_tree(pid)
        if self.process:
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
        self.process = None
        log.info("Service %s arrêté (pid %s)", self.id, ", ".join(map(str, sorted(pids))) or "aucun")
        return self.state()


def states(services) -> list[dict]:
    """States of several services, checked at the same time (order kept)."""
    services = list(services)
    if len(services) < 2:
        return [s.state() for s in services]
    with ThreadPoolExecutor(max_workers=min(16, len(services))) as ex:
        return list(ex.map(lambda s: s.state(), services))


def create(config, folder) -> dict[str, ServiceManaged]:
    """{id: LocalService} for the [[local_service]] tables of the configuration (and the old [[service_local]]
    tables during the transition)."""
    entries = list(config.get("local_service", []))
    entries += config.get("service_local", [])   # TRANSITION(english-v1): remove in wave 3
    return {p["id"]: LocalService(p, folder) for p in entries}
