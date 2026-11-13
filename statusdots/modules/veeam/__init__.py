"""Veeam Agent : contrôles veeam."""
from . import check


def create(_ctx):
    return {"checks": {"veeam": check}}
