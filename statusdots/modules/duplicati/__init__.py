"""Duplicati : contrôles duplicati."""
from . import controle


def creer(_ctx):
    return {"controles": {"duplicati": controle}}
