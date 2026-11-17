"""Calls to the system: PowerShell, WSL, processes."""
import base64
import json
import subprocess
import sys

# No console window flashing when the service runs under pythonw.
_NO_WIN = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def launch(args, timeout=60, entry=None):
    r = subprocess.run(args, input=entry, capture_output=True, timeout=timeout,
                       creationflags=_NO_WIN)
    return r.returncode, r.stdout, r.stderr


def powershell_json(script, timeout=60):
    """Runs a PowerShell script and decodes its JSON output (ConvertTo-Json)."""
    script = "[Console]::OutputEncoding = [Text.Encoding]::UTF8\n" + script
    # -EncodedCommand rather than the standard input, which runs line by line and breaks the blocks.
    code, out, err = launch(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand",
                             base64.b64encode(script.encode("utf-16-le")).decode()], timeout=timeout)
    text = out.decode("utf-8", "replace").strip()
    if code != 0 and not text:
        raise RuntimeError(err.decode("utf-8", "replace").strip() or f"PowerShell : code {code}")
    return json.loads(text) if text else None


def running_wsl_distributions():
    """Names of the running WSL distributions (without starting any)."""
    code, out, _ = launch(["wsl.exe", "-l", "-q", "--running"], timeout=20)
    text = out.decode("utf-16-le", "replace").replace("\x00", "")
    return {l.strip() for l in text.splitlines() if l.strip()}


def active_process(pattern):
    """True when a process whose name starts with `pattern` runs (case ignored).

    Windows: image name (tasklist). Linux and macOS: name of the program, or of a file run by an interpreter
    (`mono Duplicati.Server.exe`), from `ps`."""
    if sys.platform == "win32":
        code, out, _ = launch(["tasklist", "/FI", f"IMAGENAME eq {pattern}*", "/FO", "CSV", "/NH"], timeout=20)
        return pattern.lower() in out.decode("cp850", "replace").lower()
    code, out, _ = launch(["ps", "-A", "-o", "args="], timeout=20)
    m = pattern.lower()
    for row in out.decode("utf-8", "replace").lower().splitlines():
        if any(word.rsplit("/", 1)[-1].startswith(m) for word in row.split()[:2]):
            return True
    return False
