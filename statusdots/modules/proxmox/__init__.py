"""Proxmox : contrôles proxmox."""
from . import controle


def creer(_ctx):
    return {"controles": {"proxmox": controle}}
