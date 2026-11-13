"""Appels au système : PowerShell, WSL, processus."""
import base64
import json
import subprocess
import sys

# Pas de fenêtre console qui clignote quand le service tourne sous pythonw.
_NO_WIN = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def launch(args, timeout=60, entry=None):
    r = subprocess.run(args, input=entry, capture_output=True, timeout=timeout,
                       creationflags=_NO_WIN)
    return r.returncode, r.stdout, r.stderr


def powershell_json(script, timeout=60):
    """Exécute un script PowerShell et décode sa sortie JSON (ConvertTo-Json)."""
    script = "[Console]::OutputEncoding = [Text.Encoding]::UTF8\n" + script
    # -EncodedCommand plutôt que l'entrée standard, qui exécute ligne par ligne et casse les blocs.
    code, out, err = launch(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand",
                             base64.b64encode(script.encode("utf-16-le")).decode()], timeout=timeout)
    text = out.decode("utf-8", "replace").strip()
    if code != 0 and not text:
        raise RuntimeError(err.decode("utf-8", "replace").strip() or f"PowerShell : code {code}")
    return json.loads(text) if text else None


def wsl_actives():
    """Noms des distributions WSL en cours d'exécution (sans en démarrer aucune)."""
    code, out, _ = launch(["wsl.exe", "-l", "-q", "--running"], timeout=20)
    text = out.decode("utf-16-le", "replace").replace("\x00", "")
    return {l.strip() for l in text.splitlines() if l.strip()}


def active_process(pattern):
    """Vrai si un processus dont le nom commence par `motif` tourne (casse ignorée).

    Windows : nom de l'image (tasklist). Linux et macOS : nom du programme, ou d'un fichier lancé par un
    interpréteur (`mono Duplicati.Server.exe`), d'après `ps`."""
    if sys.platform == "win32":
        code, out, _ = launch(["tasklist", "/FI", f"IMAGENAME eq {pattern}*", "/FO", "CSV", "/NH"], timeout=20)
        return pattern.lower() in out.decode("cp850", "replace").lower()
    code, out, _ = launch(["ps", "-A", "-o", "args="], timeout=20)
    m = pattern.lower()
    for row in out.decode("utf-8", "replace").lower().splitlines():
        if any(word.rsplit("/", 1)[-1].startswith(m) for word in row.split()[:2]):
            return True
    return False
