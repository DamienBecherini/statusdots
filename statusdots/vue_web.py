"""Fenêtre du mode L du widget de bureau : la page Liste du tableau de bord, en version compacte
(?widget=1 : barre S / M / L, cadenas, ↗), dans WebView2 (moteur d'Edge) par pywebview.

Lancée et arrêtée par le widget (bureau.py) dans un processus à part : pywebview veut le fil principal,
déjà pris par l'icône de la barre des tâches. Comme le widget : sans bordure, sans bouton dans la barre
des tâches, posée derrière les autres fenêtres, jamais plus grande que son écran. Sa position et sa taille
sont renvoyées au service (POST /api/bureau), qui les retient dans les préférences.

python -m statusdots.vue_web --url http://127.0.0.1:8300 --x 40 --y 40 --largeur 1000 --hauteur 700
"""
import argparse
import ctypes
import json
import os
import time
import urllib.request
from ctypes import wintypes
from pathlib import Path

import webview

user32 = ctypes.windll.user32
GWL_EXSTYLE, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = -20, 0x00000080, 0x00040000
HWND_TOP, HWND_BOTTOM = wintypes.HWND(0), wintypes.HWND(1)
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0004, 0x0010
MONITOR_DEFAULTTONEAREST, MARGE = 2, 16


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


def zone_ecran(hwnd):
    """Zone de travail (sans la barre des tâches) de l'écran où se trouve la fenêtre."""
    info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST), ctypes.byref(info))
    return info.rcWork


# Position et taille en pixels physiques, par l'API Windows (comme le widget Tk et les préférences) :
# pywebview, lui, compte en pixels mis à l'échelle (125 % : 1000 px demandés en font 1250).
def rectangle(hwnd):
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def placer(hwnd, x, y, w, h):
    """Jamais plus grande que son écran ni en dehors."""
    z = zone_ecran(hwnd)
    w, h = max(300, min(w, z.right - z.left - 2 * MARGE)), max(150, min(h, z.bottom - z.top - 2 * MARGE))
    x, y = max(z.left, min(x, z.right - w)), max(z.top, min(y, z.bottom - h))
    user32.SetWindowPos(hwnd, None, x, y, w, h, SWP_NOACTIVATE | SWP_NOZORDER)


class Api:
    """Appelée par la page (window.pywebview.api) : poignée de redimensionnement. Les tailles de la page
    sont en pixels CSS ; converties ici avec l'échelle de l'écran."""

    def __init__(self):
        self.hwnd = None

    def echelle(self):
        return user32.GetDpiForWindow(self.hwnd) / 96

    def taille(self):
        _, _, w, h = rectangle(self.hwnd)
        return [w / self.echelle(), h / self.echelle()]

    def premier_plan(self):
        """Clic dans la page : la fenêtre passe devant. La page est dans un processus à part (WebView2) :
        sans cela, la fenêtre, posée derrière les autres à l'ouverture, y resterait."""
        user32.SetWindowPos(self.hwnd, HWND_TOP, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE)
        user32.SetForegroundWindow(self.hwnd)

    def redimensionner(self, largeur, hauteur):
        x, y, _, _ = rectangle(self.hwnd)
        placer(self.hwnd, x, y, round(largeur * self.echelle()), round(hauteur * self.echelle()))


def envoyer(url, corps):
    req = urllib.request.Request(url + "/api/bureau", json.dumps(corps).encode(), {"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=5).read()
    except OSError:
        pass  # service arrêté : la fenêtre sera fermée avec lui


def apres_ouverture(fenetre, api, url, geometrie):
    """Dans un fil de pywebview, une fois la fenêtre affichée."""
    fenetre.events.shown.wait()
    hwnd = int(fenetre.native.Handle.ToInt64())
    api.hwnd = hwnd
    # Pas de bouton dans la barre des tâches ni dans Alt+Tab ; derrière les autres fenêtres.
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, (style | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW)
    user32.SetWindowPos(hwnd, HWND_BOTTOM, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
    # Position et taille retenues (pixels physiques), ramenées dans l'écran ; puis renvoyées au service
    # quand elles changent (déplacement, poignée).
    placer(hwnd, *geometrie)
    dernier = None
    while True:
        time.sleep(2)
        actuel = rectangle(hwnd)
        if actuel != dernier:
            if dernier is not None:
                envoyer(url, {"geometrie": dict(zip(("x", "y", "largeur", "hauteur"), actuel))})
            dernier = actuel


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", required=True)
    p.add_argument("--x", type=int, default=40)
    p.add_argument("--y", type=int, default=40)
    p.add_argument("--largeur", type=int, default=1000)
    p.add_argument("--hauteur", type=int, default=700)
    a = p.parse_args()
    api = Api()
    # Ouverte petite ; apres_ouverture la met à sa place et à sa taille, en pixels physiques.
    fenetre = webview.create_window("Supervision", f"{a.url}/?vue=liste&widget=1", js_api=api,
                                    x=a.x, y=a.y, width=400, height=300, frameless=True,
                                    easy_drag=False, shadow=True, focus=False, background_color="#1d2129")
    # Profil gardé d'une ouverture à l'autre : groupes repliés, disposition des colonnes (localStorage).
    profil = Path(os.environ.get("LOCALAPPDATA", ".")) / "supervision" / "vue-web"
    webview.start(apres_ouverture, (fenetre, api, a.url, (a.x, a.y, a.largeur, a.hauteur)),
                  private_mode=False, storage_path=str(profil))


if __name__ == "__main__":
    main()
