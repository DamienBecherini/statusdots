"""Windows: windows, smart, bitlocker checks."""
from . import admin, health


def create(_ctx):
    return {"checks": {"windows": health, "smart": admin.smart, "bitlocker": admin.bitlocker}}
