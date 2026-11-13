"""Système et réseau : contrôles espace, fichiers, fraicheur, http, ssh, git."""
from . import space, files, freshness, git, ssh, web


def create(_ctx):
    return {"checks": {"space": space, "files": files, "freshness": freshness, "http": web, "ssh": ssh, "git": git}}
