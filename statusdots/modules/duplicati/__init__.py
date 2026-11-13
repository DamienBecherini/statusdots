"""Duplicati : contrôles duplicati."""
from . import check


def create(_ctx):
    return {"checks": {"duplicati": check}}
