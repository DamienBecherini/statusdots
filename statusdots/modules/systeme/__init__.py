"""Système et réseau : contrôles espace, fichiers, fraicheur, http, ssh, git."""
from . import espace, fichiers, fraicheur, git, ssh, web


def creer(_ctx):
    return {"controles": {"espace": espace, "fichiers": fichiers, "fraicheur": fraicheur, "http": web, "ssh": ssh, "git": git}}
