"""Syncthing: syncthing checks."""
from . import check


def create(_ctx):
    return {"checks": {"syncthing": check}}
