"""Windows : contrôles windows, smart, bitlocker."""
from . import admin, sante


def creer(_ctx):
    return {"controles": {"windows": sante, "smart": admin.smart, "bitlocker": admin.bitlocker}}
