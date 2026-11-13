"""Veeam Agent: veeam checks."""
from . import check


def create(_ctx):
    return {"checks": {"veeam": check}}
