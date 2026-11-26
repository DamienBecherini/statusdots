"""Actions started from the page: run a backup again, on the PC or on a machine of the homelab.

A check declares its actions in the configuration, by result title:
    actions = { "Documents (restic)" = { task = "Sauvegarde des documents", label = "Lancer la sauvegarde" } }
or `action = { … }` for all its results. `confirm` (optional): warning shown before the start (for example
« WSL va être arrêté »). Several buttons: a list, for example
    actions = { "Documents (restic)" = [
        { task = "Sauvegarde…", label = "Lancer la sauvegarde", unless = "dépôt verrouillé" },
        { task = "Sauvegarde…", label = "Déverrouiller et relancer", when = "dépôt verrouillé" }] }
`when`, `unless` (optional): regular expressions searched (case-insensitive) in the value and the detail of the
result; the button is offered only when `when` is found and `unless` is not. The same task can thus change its
label depending on the situation.

Two kinds of actions, named by `task` (their name, the only thing the page sends):
- without `host`: `task` is a Windows scheduled task, started by Start-ScheduledTask (supervision of the PC);
- with `host` (alias of ~/.ssh/config): the machine receives over SSH the word "start", then "running"
  every 30 s until it answers "no". The key is restricted there by a forced command that only knows these
  words: the page cannot do anything else.
Only the actions declared this way can be started (POST /api/action): the page only sends a name, never a
command. While it runs, the result carries « running »; at the end, the checks that declare the action run
again, so that the dot reflects the outcome right away.
A scheduled task already running when its button is clicked (started by its own schedule, a script, by hand) is
not started again: it is followed the same way, and its button shows « En cours… ». Checked at the click only, so
nothing runs in the background meanwhile.
"""
import logging
import re
import subprocess
import threading
import time

from .adapters import platforms
from .system import _NO_WIN

log = logging.getLogger(__name__)
DURATION_MAX = 6 * 3600  # beyond this, the action is no longer followed (it keeps running)


def _items(x):
    return x if isinstance(x, list) else ([x] if x else [])


def actions_of(check, title, result=None):
    """Actions declared for a result (by its title), in order; with `result`, only those whose `when` and `unless`
    conditions are met."""
    declared = _items((check.get("actions") or {}).get(title) or check.get("action"))
    if result is None:
        return declared
    text = f"{result.get('value', '')}\n{result.get('detail', '')}"
    found = lambda pattern: re.search(pattern, text, re.IGNORECASE) is not None  # noqa: E731
    return [a for a in declared
            if (not a.get("when") or found(a["when"])) and (not a.get("unless") or not found(a["unless"]))]


def action_of(check, title, result=None):
    """First action that applies to a result, or None."""
    return next(iter(actions_of(check, title, result)), None)


def _declared(check):
    return [a for x in [check.get("action"), *(check.get("actions") or {}).values()] for a in _items(x)]


def _ssh(host, word):
    """Sends a word to the forced command of `host`; returns its answer (ValueError on refusal or error)."""
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, word],
                           capture_output=True, timeout=60, creationflags=_NO_WIN)
    except (OSError, subprocess.SubprocessError) as e:
        raise ValueError(f"{host} : {e}") from e
    if r.returncode != 0:
        raise ValueError(f"{host} : {r.stderr.decode('utf-8', 'replace').strip() or f'code {r.returncode}'}")
    return r.stdout.decode("utf-8", "replace").strip()


class Actions:
    def __init__(self, engine, platform=None):
        self.engine = engine
        self.platform = platform or platforms.current()
        self.allowed = {a["task"]: a for c in engine.checks for a in _declared(c)}
        self.lock = threading.Lock()

    def _already_running(self, task):
        """Is this scheduled task running already (started outside the page)? False when it cannot be known."""
        try:
            return self.platform.state_task(task).get("state") == "Running"
        except Exception as e:
            log.debug("État de la tâche « %s » : %s", task, e)
            return False

    def launch(self, task):
        if task not in self.allowed:
            for relay in self.engine.relay_actions:
                if (response := relay(task)) is not None:
                    return response
            raise ValueError("action inconnue")
        a = self.allowed[task]
        with self.lock:
            if task in self.engine.actions_running:
                return {"ok": True, "already": True}
            self.engine.actions_running[task] = time.time()
        self.engine.events.signal("state")   # every open page shows it running at once (a remote start takes seconds)
        if not a.get("host") and self._already_running(task):
            log.info("Action « %s » déjà en cours (lancée hors de la page) : suivie sans nouveau lancement", task)
            threading.Thread(target=self._follow, args=(task, a), daemon=True, name="action").start()
            return {"ok": True, "already": True}
        try:
            if a.get("host"):
                response = _ssh(a["host"], "start")   # words of the remote forced command
                if response not in ("started", "already"):
                    raise ValueError(f"réponse inattendue : {response[:100]}")
            else:
                self.platform.launch_task(task)
        except Exception as e:
            self.engine.actions_running.pop(task, None)
            self.engine.events.signal("state")
            raise ValueError(f"lancement impossible : {e}") from e
        log.info("Action lancée depuis la page : « %s »%s", task, f" sur {a['host']}" if a.get("host") else "")
        threading.Thread(target=self._follow, args=(task, a), daemon=True, name="action").start()
        self.engine.wake.set()
        self.engine.events.signal("state")
        return {"ok": True}

    def _follow(self, task, a):
        start = time.time()
        time.sleep(5)  # the task becomes "Running" after a short delay
        end = "suivi abandonné"
        while time.time() - start < DURATION_MAX:
            try:
                if a.get("host"):
                    if _ssh(a["host"], "running") != "yes":
                        end = "terminée"
                        break
                    time.sleep(30)
                    continue
                info = self.platform.state_task(task)
            except Exception as e:
                log.warning("Suivi de l'action « %s » : %s", task, e)
                break
            if info.get("state") != "Running":
                end = f"terminée (code {info.get('result')})"
                break
            time.sleep(10)
        self.engine.actions_running.pop(task, None)
        self.engine.events.signal("state")
        log.info("Action « %s » : %s", task, end)
        self.engine.rerun(lambda c: any(x["task"] == task for x in _declared(c)))
