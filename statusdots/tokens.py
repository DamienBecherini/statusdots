"""Secrets (jetons d'API, mots de passe) : jamais dans config.toml ni dans le dépôt. Adaptateur du port `Secrets`.

Un secret se désigne par une référence :
  env:NOM                  variable d'environnement ;
  file:chemin              fichier à droits restreints, dont le contenu est le secret ;
  sops:fichier.env#NOM     valeur NOM d'un fichier chiffré par sops ;
  NOM                      la variable d'environnement NOM (sur le serveur : fichier d'environnement chargé par systemd),
                           sinon la valeur NOM du fichier chiffré `secrets` indiqué dans les paramètres.
Le programme sops est celui du paramètre `sops`, sinon celui du PATH.
"""
import os
import subprocess
import threading
import time
from pathlib import Path

_cache, _lock = {}, threading.Lock()
DURATION_CACHE = 3600  # sops prend une seconde ou deux : on garde la valeur une heure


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
    """Valeur du secret désigné par `nom`, ou None s'il est introuvable. `p` : paramètres avec `secrets` et `sops`."""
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
