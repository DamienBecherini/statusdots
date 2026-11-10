"""Choix de l'adaptateur du système en cours : Windows, ou POSIX (Linux et macOS)."""
import functools
import os

from ...ports import Plateforme


@functools.cache
def actuelle() -> Plateforme:
    if os.name == "nt":
        from .windows import Windows
        return Windows()
    from .posix import Posix
    return Posix()
