"""Veeam Agent : contrôles veeam."""
from . import controle


def creer(_ctx):
    return {"controles": {"veeam": controle}}
