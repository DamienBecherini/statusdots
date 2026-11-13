"""Windows : contrôles windows, smart, bitlocker."""
from . import admin, health


def create(_ctx):
    return {"checks": {"windows": health, "smart": admin.smart, "bitlocker": admin.bitlocker}}
