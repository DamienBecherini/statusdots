"""Secrets (API tokens, passwords): never in config.toml nor in the repository. Adapter of the `Secrets` port.

A secret is designated by a reference:
  env:NAME                 environment variable;
  file:path                file with restricted rights, whose content is the secret;
  sops:file.env#NAME       value NAME of a file encrypted by sops;
  NAME                     the environment variable NAME (on the server: environment file loaded by systemd),
                           otherwise the value NAME of the encrypted file `secrets` given in the parameters.
The sops program is the one of the `sops` parameter, otherwise the one of the PATH.
"""
import os
import subprocess
import threading
import time
from pathlib import Path

_cache, _lock = {}, threading.Lock()
DURATION_CACHE = 3600  # sops takes a second or two: the value is kept for an hour


def _sops(file, name, p):
    with _lock:
        v = _cache.get((file, name))
        if v and time.time() - v[1] < DURATION_CACHE:
            return v[0]
    try:
        r = subprocess.run([(p or {}).get("sops", "sops"), "-d", "--extract", f'["{name}"]', file],
                           capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    value = r.stdout.decode().strip() if r.returncode == 0 else None
    if value:
        with _lock:
            _cache[(file, name)] = (value, time.time())
    return value


def _file(path):
    try:
        return Path(os.path.expandvars(path)).expanduser().read_text(encoding="utf-8").strip() or None
    except (OSError, ValueError):
        return None


def read(name, p=None):
    """Value of the secret designated by `name`, or None when not found. `p`: parameters with `secrets` and `sops`."""
    kind, two_points, remaining = name.partition(":")
    if two_points and kind == "env":
        return os.environ.get(remaining, "").strip() or None
    if two_points and kind == "file":
        return _file(remaining)
    if two_points and kind == "sops":
        file, _, key = remaining.rpartition("#")
        return _sops(file, key, p) if file and key else None
    if os.environ.get(name):
        return os.environ[name].strip()
    file = (p or {}).get("secrets")
    return _sops(file, name, p) if file else None
