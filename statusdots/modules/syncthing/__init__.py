"""Syncthing : contrôles syncthing."""
from . import check


def create(_ctx):
    return {"checks": {"syncthing": check}}
