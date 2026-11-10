"""Icône de barre des tâches (Windows) : couleur de l'état global, menu, notifications."""
import threading
import webbrowser
from datetime import datetime

import pystray
from PIL import Image, ImageDraw

from .preferences import THEMES

COULEURS = {"ok": "#2e9e5b", "inconnu": "#8a8f98", "attention": "#e8a33d", "critique": "#d64545"}
LIBELLES = {"ok": "tout va bien", "inconnu": "état inconnu", "attention": "à surveiller", "critique": "à traiter"}


def _image(etat):
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((4, 4, 60, 60), fill=COULEURS[etat], outline="#ffffff", width=4)
    return img


def _menu_theme(prefs, bureau):
    def choisir(cle):
        def action(*_):
            prefs.set(theme=cle)
            if bureau:
                bureau.redessiner()  # la page web suit d'elle-même à sa prochaine actualisation
        return action
    return pystray.Menu(*(pystray.MenuItem(libelle, choisir(cle), radio=True,
                                           checked=lambda _, cle=cle: prefs.theme == cle)
                          for cle, libelle in THEMES.items()))


def lancer(moteur, url, arret, prefs, bureau=None, redemarrer=None):
    """Bloque jusqu'à « Quitter » (la boucle de pystray doit tourner dans le fil principal).
    redemarrer : demande l'arrêt puis la relance du programme (la boucle `actualiser` ferme alors l'icône)."""
    icone = pystray.Icon("supervision", _image("inconnu"), "Supervision")

    def ouvrir(*_):
        webbrowser.open(url)

    def quitter(*_):
        arret.set()
        if bureau:
            bureau.arreter()
        icone.stop()

    icone.menu = pystray.Menu(
        pystray.MenuItem("Ouvrir le tableau de bord", ouvrir, default=True),
        pystray.MenuItem("Afficher sur le bureau", lambda *_: bureau.basculer(),
                         checked=lambda _: bureau.visible, visible=bureau is not None),
        pystray.MenuItem("Réinitialiser la position (bas droite)", lambda *_: bureau.reinitialiser_position(),
                         visible=bureau is not None),
        pystray.MenuItem("Thème", _menu_theme(prefs, bureau)),
        pystray.MenuItem("Relancer les contrôles", lambda *_: moteur.relancer()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Redémarrer la supervision", lambda *_: redemarrer(), visible=redemarrer is not None),
        pystray.MenuItem("Quitter", quitter),
    )

    def actualiser():
        dernier = None
        while not arret.is_set():
            e = moteur.etat()
            nb = sum(1 for g in e["groupes"] for c in g["controles"] if c["etat"] in ("attention", "critique"))
            titre = f"Supervision : {LIBELLES[e['global']]}" + (f" ({nb})" if nb else "")
            if (e["global"], titre) != dernier:
                icone.icon, icone.title = _image(e["global"]), titre
                dernier = (e["global"], titre)
            arret.wait(10)
        # Arrêt demandé ailleurs (redémarrage après un changement d'emplacement) : on rend la main.
        if bureau:
            bureau.arreter()
        icone.stop()

    # Pastille passée au rouge : notification ; revenue (vert ou orange) : une seconde, avec les heures
    # de la panne. Les pastilles du serveur (distant/…) disent « serveur » : Internet coupé côté serveur
    # se distingue ainsi de celui du PC (alerte = false, pas de notification).
    pannes = {}

    def alerter(cle, ancien, r):
        if not moteur.alerte(r):
            return
        titre = r["titre"] + (" (serveur)" if cle.startswith("distant/") else "")
        if r["etat"] == "critique" and ancien != "critique":
            pannes[cle] = datetime.now()
            icone.notify(r["valeur"], f"✖ {titre}")
        elif cle in pannes and r["etat"] in ("ok", "attention"):
            debut = pannes.pop(cle)
            icone.notify(f"Coupé de {debut:%H:%M} à {datetime.now():%H:%M} ; {r['valeur']}", f"✔ {titre} rétabli")

    moteur.ecouteurs.append(alerter)
    threading.Thread(target=actualiser, daemon=True, name="icone").start()
    icone.run()
