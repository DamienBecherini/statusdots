"""System and network: space, files, freshness, http, ssh, git checks."""
from . import space, files, freshness, git, ssh, web


def create(_ctx):
    return {"checks": {"space": space, "files": files, "freshness": freshness, "http": web, "ssh": ssh, "git": git}}
