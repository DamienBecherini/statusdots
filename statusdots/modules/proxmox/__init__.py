"""Proxmox : contrôles proxmox."""
from . import check


def create(_ctx):
    return {"checks": {"proxmox": check}}
