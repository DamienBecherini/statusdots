"""Duplicati: duplicati checks."""
from . import check


def create(_ctx):
    return {"checks": {"duplicati": check}}
