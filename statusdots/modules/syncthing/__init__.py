"""Syncthing : contrôles syncthing."""
from . import controle


def creer(_ctx):
    return {"controles": {"syncthing": controle}}
