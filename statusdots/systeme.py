"""Appels au système : PowerShell, WSL, processus."""
import base64
import json
import subprocess
import sys

# Pas de fenêtre console qui clignote quand le service tourne sous pythonw.
_SANS_FENETRE = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def lancer(args, timeout=60, entree=None):
    r = subprocess.run(args, input=entree, capture_output=True, timeout=timeout,
                       creationflags=_SANS_FENETRE)
    return r.returncode, r.stdout, r.stderr


def powershell_json(script, timeout=60):
    """Exécute un script PowerShell et décode sa sortie JSON (ConvertTo-Json)."""
    script = "[Console]::OutputEncoding = [Text.Encoding]::UTF8\n" + script
    # -EncodedCommand plutôt que l'entrée standard, qui exécute ligne par ligne et casse les blocs.
    code, out, err = lancer(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand",
                             base64.b64encode(script.encode("utf-16-le")).decode()], timeout=timeout)
    texte = out.decode("utf-8", "replace").strip()
    if code != 0 and not texte:
        raise RuntimeError(err.decode("utf-8", "replace").strip() or f"PowerShell : code {code}")
    return json.loads(texte) if texte else None


def wsl_actives():
    """Noms des distributions WSL en cours d'exécution (sans en démarrer aucune)."""
    code, out, _ = lancer(["wsl.exe", "-l", "-q", "--running"], timeout=20)
    texte = out.decode("utf-16-le", "replace").replace("\x00", "")
    return {l.strip() for l in texte.splitlines() if l.strip()}


def processus_actif(motif):
    """Vrai si un processus dont le nom commence par `motif` tourne (casse ignorée).

    Windows : nom de l'image (tasklist). Linux et macOS : nom du programme, ou d'un fichier lancé par un
    interpréteur (`mono Duplicati.Server.exe`), d'après `ps`."""
    if sys.platform == "win32":
        code, out, _ = lancer(["tasklist", "/FI", f"IMAGENAME eq {motif}*", "/FO", "CSV", "/NH"], timeout=20)
        return motif.lower() in out.decode("cp850", "replace").lower()
    code, out, _ = lancer(["ps", "-A", "-o", "args="], timeout=20)
    m = motif.lower()
    for ligne in out.decode("utf-8", "replace").lower().splitlines():
        if any(mot.rsplit("/", 1)[-1].startswith(m) for mot in ligne.split()[:2]):
            return True
    return False
