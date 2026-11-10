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

_cache, _verrou = {}, threading.Lock()
DUREE_CACHE = 3600  # sops prend une seconde ou deux : on garde la valeur une heure


def _sops(fichier, nom, p):
    with _verrou:
        v = _cache.get((fichier, nom))
        if v and time.time() - v[1] < DUREE_CACHE:
            return v[0]
    try:
        r = subprocess.run([(p or {}).get("sops", "sops"), "-d", "--extract", f'["{nom}"]', fichier],
                           capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    valeur = r.stdout.decode().strip() if r.returncode == 0 else None
    if valeur:
        with _verrou:
            _cache[(fichier, nom)] = (valeur, time.time())
    return valeur


def _fichier(chemin):
    try:
        return Path(os.path.expandvars(chemin)).expanduser().read_text(encoding="utf-8").strip() or None
    except (OSError, ValueError):
        return None


def lire(nom, p=None):
    """Valeur du secret désigné par `nom`, ou None s'il est introuvable. `p` : paramètres avec `secrets` et `sops`."""
    genre, deux_points, reste = nom.partition(":")
    if deux_points and genre == "env":
        return os.environ.get(reste, "").strip() or None
    if deux_points and genre == "file":
        return _fichier(reste)
    if deux_points and genre == "sops":
        fichier, _, cle = reste.rpartition("#")
        return _sops(fichier, cle, p) if fichier and cle else None
    if os.environ.get(nom):
        return os.environ[nom].strip()
    fichier = (p or {}).get("secrets")
    return _sops(fichier, nom, p) if fichier else None
