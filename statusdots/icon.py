"""Taskbar icon (Windows): color of the overall state, menu, notifications."""
import threading
import webbrowser
from datetime import datetime
from urllib.parse import quote

import pystray
from PIL import Image, ImageDraw

from . import windows_notification
from .model import STATES

COLORS = {"ok": "#2e9e5b", "unknown": "#8a8f98", "warning": "#e8a33d", "critical": "#d64545"}
LABELS = {"ok": "tout va bien", "unknown": "état inconnu", "warning": "à surveiller", "critical": "à traiter"}


def _image(state):
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((4, 4, 60, 60), fill=COLORS[state], outline="#ffffff", width=4)
    return img


def launch(engine, url, halt, restart=None):
    """Blocks until "Quit" (the pystray loop must run in the main thread).
    restart: asks for the stop then the restart of the program (the `refresh` loop then closes the icon)."""
    icon = pystray.Icon("supervision", _image("unknown"), "Supervision")

    def open(*_):
        webbrowser.open(url)

    def quit(*_):
        halt.set()
        icon.stop()

    icon.menu = pystray.Menu(
        pystray.MenuItem("Ouvrir le tableau de bord", open, default=True),
        pystray.MenuItem("Relancer les contrôles", lambda *_: engine.rerun()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Redémarrer la supervision", lambda *_: restart(), visible=restart is not None),
        pystray.MenuItem("Quitter", quit),
    )

    def refresh():
        last = None
        while not halt.is_set():
            e = engine.state()
            num = sum(1 for g in e["groups"] for c in g["checks"] if c["state"] in ("warning", "critical"))
            title = f"Supervision : {LABELS[e['global']]}" + (f" ({num})" if num else "")
            if (e["global"], title) != last:
                icon.icon, icon.title = _image(e["global"]), title
                last = (e["global"], title)
            halt.wait(10)
        # Stop asked elsewhere (restart after a change of location): give control back.
        icon.stop()

    # Dot turned red: notification; back (green or orange): a second one, with the times
    # of the outage. The dots of the server (remote/…) say "server": Internet down on the server side
    # is thus told apart from the PC one (alert = false, no notification).
    # Dot with actions (run a backup again…) that turns orange or red: persistent notification
    # with one button per action (without `confirm`), when the machine has a link handler
    # (`actions_protocol` of [service], see windows_notification.py); removed when it turns green again.
    outages, persistent = {}, set()
    protocol = engine.service.get("actions_protocol")

    def buttons(r):
        if not protocol:
            return []
        actions = engine.buttons_of(engine.checks[r["source"]], r).get("actions", [])
        return [(a.get("label") or "Lancer", f"{protocol}:action/{quote(a['task'], safe='')}")
                for a in actions if not a.get("confirm")]

    def alert_on(key, old, r):
        if not engine.alert(r):
            return
        title = r["title"] + (" (serveur)" if key.startswith("remote/") else "")
        items = buttons(r) if r["state"] in ("warning", "critical") else []
        if items and STATES.index(r["state"]) > STATES.index(old or "ok"):
            if r["state"] == "critical":
                outages.setdefault(key, datetime.now())
            persistent.add(key)
            windows_notification.display(
                key, f"{'✖' if r['state'] == 'critical' else '⚠'} {title}", r["value"],
                "Supervision : reste affichée jusqu'à un clic", items, url)
            return
        if key in persistent and r["state"] == "ok":
            persistent.discard(key)
            windows_notification.remove(key)
        if r["state"] == "critical" and old != "critical":
            outages[key] = datetime.now()
            icon.notify(r["value"], f"✖ {title}")
        elif key in outages and r["state"] in ("ok", "warning"):
            start = outages.pop(key)
            icon.notify(f"Coupé de {start:%H:%M} à {datetime.now():%H:%M} ; {r['value']}", f"✔ {title} rétabli")

    engine.listeners.append(alert_on)
    threading.Thread(target=refresh, daemon=True, name="icon").start()
    icon.run()
