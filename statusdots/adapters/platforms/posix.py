"""Linux and macOS: ss or lsof for the ports, signals to stop. A capability without its tool raises CapabilityMissing."""
import os
import re
import shutil
import signal
import subprocess
import sys
import time

from ...ports import CapabilityMissing

DELAY_HALT_S = 5


def _output(*command, timeout=30):
    return subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=timeout).stdout


def _by_ss(port):
    result = []
    for row in _output("ss", "-H", "-l", "-t", "-n", "-p", "sport", "=", f":{int(port)}").splitlines():
        fields = row.split()
        if len(fields) < 4:
            continue
        address = fields[3].rsplit(":", 1)[0].strip("[]")
        for name, pid in re.findall(r'\("([^"]+)",pid=(\d+)', row):
            result.append({"pid": int(pid), "address": address, "name": name})
    return result


def _by_lsof(port):
    result, pid, name = [], None, ""
    for row in _output("lsof", "-nP", f"-iTCP:{int(port)}", "-sTCP:LISTEN", "-Fpcn").splitlines():
        field, value = row[:1], row[1:]
        if field == "p":
            pid = int(value)
        elif field == "c":
            name = value
        elif field == "n":
            result.append({"pid": pid, "address": value.rsplit(":", 1)[0].strip("[]"), "name": name})
    return result


def _children(pid):
    return [int(x) for x in _output("pgrep", "-P", str(pid)).split()]


def _descendants(pid):
    return [d for e in _children(pid) for d in (e, *_descendants(e))]


def _alive(pid):
    state = _output("ps", "-o", "stat=", "-p", str(pid)).strip()
    return bool(state) and not state.startswith("Z")         # zombie: finished, only its parent still has to reap it


def _signal(pids, sig):
    for pid in pids:
        try:
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError):
            pass


class Posix:
    def listeners(self, port):
        if shutil.which("ss"):
            return _by_ss(port)
        if shutil.which("lsof"):
            return _by_lsof(port)
        raise CapabilityMissing("ni ss ni lsof : impossible de trouver le processus qui écoute sur le port")

    def finish_tree(self, pid):
        pids = [pid, *_descendants(pid)]
        _signal(reversed(pids), signal.SIGTERM)
        limit = time.monotonic() + DELAY_HALT_S
        while time.monotonic() < limit and any(_alive(p) for p in pids):
            time.sleep(0.1)
        _signal([p for p in pids if _alive(p)], signal.SIGKILL)

    def choose_folder(self, initial=""):
        if sys.platform == "darwin":
            command = ["osascript", "-e", "POSIX path of (choose folder)"]
        elif shutil.which("zenity"):
            command = ["zenity", "--file-selection", "--directory", f"--filename={initial}/"]
        elif shutil.which("kdialog"):
            command = ["kdialog", "--getexistingdirectory", str(initial)]
        else:
            raise CapabilityMissing("aucun sélecteur de dossier (zenity ou kdialog) : saisir le chemin")
        r = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=600)
        return (r.stdout.strip() or None) if r.returncode == 0 else None

    def open_folder(self, path):
        program = "open" if sys.platform == "darwin" else "xdg-open"
        if not shutil.which(program):
            raise CapabilityMissing(f"« {program} » introuvable : ouverture du dossier impossible")
        subprocess.Popen([program, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def trash(self, paths):
        if shutil.which("gib"):
            command = ["gib", "trash", *paths]
        elif shutil.which("trash"):
            command = ["trash", *paths]
        else:
            raise CapabilityMissing("ni gio ni trash : mise à la corbeille impossible, rien n'est supprimé")
        r = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=60)
        if r.returncode:
            raise OSError(f"mise à la corbeille impossible : {r.stderr.strip()[:200]}")

    def launch_task(self, name):
        raise CapabilityMissing("tâches planifiées : Windows seulement")

    def state_task(self, name):
        raise CapabilityMissing("tâches planifiées : Windows seulement")
