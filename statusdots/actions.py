"""Actions lancées depuis la page : relancer une sauvegarde, sur le PC ou sur une machine du homelab.

Un contrôle déclare ses actions dans la configuration, par titre de résultat :
    actions = { "Documents (restic)" = { tache = "Sauvegarde des documents", libelle = "Lancer la sauvegarde" } }
ou `action = { … }` pour tous ses résultats. `confirmer` (facultatif) : avertissement affiché avant le
lancement (ex. « WSL va être arrêté »). Plusieurs boutons : une liste, ex.
    actions = { "Documents (restic)" = [
        { tache = "Sauvegarde…", libelle = "Lancer la sauvegarde", sauf = "dépôt verrouillé" },
        { tache = "Sauvegarde…", libelle = "Déverrouiller et relancer", si = "dépôt verrouillé" }] }
`si`, `sauf` (facultatifs) : expressions régulières cherchées (sans tenir compte de la casse) dans la valeur et
le détail du résultat ; le bouton n'est proposé que si `si` s'y trouve et que `sauf` ne s'y trouve pas. Une même
tâche peut ainsi changer de libellé selon la situation.

Deux sortes d'actions, désignées par `tache` (leur nom, le seul que la page transmet) :
- sans `hote` : `tache` est une tâche planifiée Windows, démarrée par Start-ScheduledTask (supervision du PC) ;
- avec `hote` (alias de ~/.ssh/config) : la machine reçoit en SSH le mot « lancer », puis « en_cours »
  toutes les 30 s jusqu'à ce qu'elle réponde « non ». La clé y est limitée par une commande imposée qui ne
  connaît que ces mots : la page ne peut rien faire d'autre.
Seules les actions ainsi déclarées peuvent être lancées (POST /api/action) : la page ne transmet qu'un nom,
jamais une commande. Pendant l'exécution, le résultat porte « en_cours » ; à la fin, les contrôles qui
déclarent l'action sont relancés, pour que la pastille reflète aussitôt le résultat.
"""
import logging
import re
import subprocess
import threading
import time

from .adapters import platforms
from .system import _NO_WIN

log = logging.getLogger(__name__)
DURATION_MAX = 6 * 3600  # au-delà, on cesse de suivre l'action (elle continue de tourner)


def _items(x):
    return x if isinstance(x, list) else ([x] if x else [])


def actions_of(check, title, result=None):
    """Actions déclarées pour un résultat (par son titre), dans l'ordre ; avec `resultat`, seulement celles
    dont les conditions `si` et `sauf` sont remplies."""
    declared = _items((check.get("actions") or {}).get(title) or check.get("action"))
    if result is None:
        return declared
    text = f"{result.get('value', '')}\n{result.get('detail', '')}"
    found = lambda pattern: re.search(pattern, text, re.IGNORECASE) is not None  # noqa: E731
    return [a for a in declared
            if (not a.get("when") or found(a["when"])) and (not a.get("unless") or not found(a["unless"]))]


def action_of(check, title, result=None):
    """Première action applicable à un résultat, ou None."""
    return next(iter(actions_of(check, title, result)), None)


def _declared(check):
    return [a for x in [check.get("action"), *(check.get("actions") or {}).values()] for a in _items(x)]


def _ssh(host, word):
    """Envoie un mot à la commande imposée de `hote` ; renvoie sa réponse (ValueError si refus ou erreur)."""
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
        try:
            if a.get("host"):
                response = _ssh(a["host"], "lancer")   # words of the remote forced command (French until that script changes)
                if response not in ("lance", "deja"):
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
        time.sleep(5)  # la tâche passe à « Running » après un court délai
        end = "suivi abandonné"
        while time.time() - start < DURATION_MAX:
            try:
                if a.get("host"):
                    if _ssh(a["host"], "en_cours") != "oui":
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
