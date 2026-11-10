"""Fenêtre sur le bureau (Windows) : résumé des pastilles.

Fenêtre Tk sans bordure ni bouton dans la barre des tâches, jamais « toujours au premier
plan » : placée derrière les autres fenêtres à l'affichage, elle passe devant quand on clique
dessus et repasse derrière dès qu'une autre fenêtre reprend le focus.

Trois niveaux de détail (boutons S, M, L de l'en-tête) :
  S  pastille et nom de chaque groupe ; le détail du groupe en info-bulle au survol
  M  groupes + contrôles qui ne sont pas au vert
  L  la page Liste du tableau de bord en version compacte (icônes, repli, liens), dans une fenêtre
     WebView2 lancée à part (vue_web.py) qui remplace alors la fenêtre Tk
La poignée ◢ (bas droite) redimensionne la fenêtre ; chaque mode garde sa taille. Un clic sur le
bouton du mode déjà choisi revient à la taille du contenu. Les groupes se rangent en colonnes :
autant que la largeur choisie en permet (et qu'il en faut), ou, sans taille choisie, assez pour
que tout tienne dans la hauteur de l'écran. La fenêtre est toujours ramenée dans son écran. Le
cadenas bloque déplacement et redimensionnement. Glisser pour déplacer ; ↗ ou double-clic ouvre
le tableau de bord. Mode, tailles, position et verrou sont retenus dans les préférences.

Tk tourne entièrement dans son propre fil ; les autres fils lui parlent par une file de commandes.
"""
import ctypes
import logging
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from ctypes import wintypes
from pathlib import Path

log = logging.getLogger(__name__)
COULEURS = {"ok": "#2e9e5b", "inconnu": "#8a8f98", "attention": "#e8a33d", "critique": "#d64545"}
PALETTES = {
    "sombre": {"fond": "#1d2129", "texte": "#e6e8ec", "discret": "#9299a6", "survol": "#2c313b",
               "actif": "#3a4150", "attention": "#e8a33d", "critique": "#e06464"},
    "clair": {"fond": "#ffffff", "texte": "#1d2330", "discret": "#687083", "survol": "#eef0f4",
              "actif": "#dde1e8", "attention": "#b5751a", "critique": "#c43c3c"},
}
POLICE, ICONES = "Segoe UI", "Segoe Fluent Icons"
VERROU, DEVERROU, OUVRIR = "", "", ""
ACTUALISER = ""  # Refresh (Segoe Fluent Icons)
MODES = ("S", "M", "L")
LARGEUR_MIN, HAUTEUR_MIN = 150, 60
MARGE = 16  # écart au bord de l'écran, position réinitialisée
LARGEUR_COLONNE, ECART_COLONNES = 300, 18  # largeur minimale d'une colonne de groupes

user32 = ctypes.windll.user32
MONITOR_DEFAULTTONEAREST = 2


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]
HWND_TOP, HWND_BOTTOM = wintypes.HWND(0), wintypes.HWND(1)
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
GWL_EXSTYLE, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = -20, 0x00000080, 0x00040000
SPI_GETWORKAREA = 0x0030


class Bureau:
    def __init__(self, moteur, url, prefs):
        self.moteur, self.url, self.prefs = moteur, url, prefs
        self.commandes = queue.Queue()
        self.en_deplacement = False
        self.bulle = None
        self.structure = None  # disposition affichée (voir _structure)
        self.textes = {}       # clé d'un contrôle → (étiquette de sa ligne, préfixe du texte)
        self.vue_web, self.lancement_web = None, 0.0  # processus de la vue web (mode L)

    @property
    def visible(self):
        return self.prefs.get("bureau", True)

    @property
    def mode(self):
        return self.prefs.get("mode", "M")

    @property
    def taille(self):
        """Taille choisie pour le mode affiché, [largeur, hauteur], ou None : taille du contenu."""
        tailles = self.prefs.get("tailles")
        if tailles is None:  # préférences d'avant les tailles par mode : l'ancienne taille va au mode courant
            tailles = {self.mode: self.prefs.get("taille")} if self.prefs.get("taille") else {}
            self.prefs.set(tailles=tailles, taille=None)
        return tailles.get(self.mode)

    def _retenir_taille(self, taille):
        self.prefs.set(tailles={**(self.prefs.get("tailles") or {}), self.mode: taille})

    @property
    def verrouille(self):
        return self.prefs.get("verrou", False)

    # --- interface publique (appelée depuis n'importe quel fil) -------------

    def demarrer(self):
        threading.Thread(target=self._boucle, daemon=True, name="bureau").start()

    def basculer(self):
        self.prefs.set(bureau=not self.visible)
        self.commandes.put("afficher" if self.visible else "masquer")

    def redessiner(self):
        self.commandes.put("redessiner")

    def reinitialiser_position(self):
        """En bas à droite de l'écran principal, affichée et au premier plan (écran débranché,
        résolution changée : fenêtre restée hors de vue)."""
        self.prefs.set(bureau=True)
        self.commandes.put("reinitialiser")

    def arreter(self):
        self.commandes.put("quitter")

    # --- fil Tk --------------------------------------------------------------

    def _boucle(self):
        self.tk = tk.Tk()
        self.tk.overrideredirect(True)          # sans bordure ni barre de titre
        self.tk.attributes("-alpha", 0.94)
        # Contenu dans une zone qui défile : la fenêtre ne dépasse jamais son écran (voir _ajuster_taille).
        self.barre = tk.Scrollbar(self.tk, orient="vertical")
        self.vue = tk.Canvas(self.tk, highlightthickness=0, bd=0, yscrollcommand=self.barre.set)
        self.barre.configure(command=self.vue.yview)
        self.vue.pack(side="left", fill="both", expand=True)
        self.cadre = tk.Frame(self.vue, padx=12, pady=8)
        self.id_cadre = self.vue.create_window(0, 0, window=self.cadre, anchor="nw")
        self.tk.bind_all("<MouseWheel>", self._molette)
        self.poignee = tk.Label(self.tk, text="◢", font=(POLICE, 8), cursor="size_nw_se")
        self.poignee.bind("<ButtonPress-1>", self._saisir_poignee)
        self.poignee.bind("<B1-Motion>", self._tirer_poignee)
        self.poignee.bind("<ButtonRelease-1>", self._lacher_poignee)
        self.poignee.bind("<Double-Button-1>", lambda e: "break")
        self._appliquer_geometrie()
        self.tk.update_idletasks()
        self.hwnd = user32.GetParent(self.tk.winfo_id())
        # Pas de bouton dans la barre des tâches ni dans Alt+Tab.
        style = user32.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(self.hwnd, GWL_EXSTYLE, (style | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW)
        self._lier(self.tk)
        if self.visible:
            self._placer(HWND_BOTTOM)
        else:
            self.tk.withdraw()
        self._synchroniser()  # mode L retenu : la vue web à la place de la fenêtre Tk
        self._rafraichir()
        self._ecouter()
        self.tk.mainloop()

    def _appliquer_geometrie(self):
        x, y = self.prefs.get("x", 40), self.prefs.get("y", 40)
        taille = self.taille  # None : la fenêtre prend la taille de son contenu
        self.tk.geometry(f"{taille[0]}x{taille[1]}+{x}+{y}" if taille else f"+{x}+{y}")
        if not taille:
            self.tk.geometry("")  # annule une taille imposée auparavant
            self.tk.geometry(f"+{x}+{y}")

    def _lier(self, w):
        # Posées sur la fenêtre racine, ces liaisons valent pour tous ses widgets (bindtags) ;
        # les boutons et la poignée renvoient « break » pour ne pas déclencher aussi le déplacement.
        w.bind("<ButtonPress-1>", self._saisir)
        w.bind("<B1-Motion>", self._glisser)
        w.bind("<ButtonRelease-1>", self._lacher)
        w.bind("<Double-Button-1>", lambda e: webbrowser.open(self.url))

    def _placer(self, ou):
        user32.SetWindowPos(self.hwnd, ou, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)

    def _reinitialiser(self):
        if self.mode == "L":  # vue web : relancée en bas à droite de l'écran principal
            zone = wintypes.RECT()
            user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(zone), 0)
            w, h = self.taille or (1000, 700)
            w, h = min(w, zone.right - zone.left - 2 * MARGE), min(h, zone.bottom - zone.top - 2 * MARGE)
            self.prefs.set(x=zone.right - w - MARGE, y=zone.bottom - h - MARGE)
            self._arreter_web()
            self._synchroniser()
            return
        self.tk.deiconify()
        self._dessiner()
        self.tk.update_idletasks()
        zone = wintypes.RECT()  # zone de travail de l'écran principal (sans la barre des tâches), en pixels
        user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(zone), 0)
        w, h = self.tk.winfo_width(), self.tk.winfo_height()
        w, h = min(w, zone.right - zone.left - 2 * MARGE), min(h, zone.bottom - zone.top - 2 * MARGE)
        x, y = zone.right - w - MARGE, zone.bottom - h - MARGE
        self.tk.geometry(f"{w}x{h}+{x}+{y}" if self.taille else f"+{x}+{y}")
        self.prefs.set(x=x, y=y)
        if self.taille:
            self._retenir_taille([w, h])
        self._premier_plan()

    def _premier_plan(self):
        # Fenêtre sans bordure : Windows ne l'active pas seul au clic, on la fait passer devant.
        self._placer(HWND_TOP)
        user32.SetForegroundWindow(self.hwnd)

    # --- déplacement -----------------------------------------------------------

    def _saisir(self, e):
        self._premier_plan()
        if self.verrouille:
            return
        self.en_deplacement = True
        self._depart = (e.x_root - self.tk.winfo_x(), e.y_root - self.tk.winfo_y())

    def _glisser(self, e):
        if self.en_deplacement:
            dx, dy = self._depart
            self.tk.geometry(f"+{e.x_root - dx}+{e.y_root - dy}")

    def _lacher(self, e):
        if self.en_deplacement:
            self.en_deplacement = False
            self.prefs.set(x=self.tk.winfo_x(), y=self.tk.winfo_y())

    # --- redimensionnement -------------------------------------------------------

    def _saisir_poignee(self, e):
        self._premier_plan()
        self.en_deplacement = True
        self._depart = (e.x_root, e.y_root, self.tk.winfo_width(), self.tk.winfo_height())
        return "break"

    def _tirer_poignee(self, e):
        x0, y0, w0, h0 = self._depart
        z = self._zone_ecran()  # jamais plus grande que son écran
        w = max(LARGEUR_MIN, min(w0 + e.x_root - x0, z.right - self.tk.winfo_x()))
        h = max(HAUTEUR_MIN, min(h0 + e.y_root - y0, z.bottom - self.tk.winfo_y()))
        self.tk.geometry(f"{w}x{h}")
        return "break"

    def _lacher_poignee(self, e):
        self.en_deplacement = False
        self._retenir_taille([self.tk.winfo_width(), self.tk.winfo_height()])
        self._dessiner()  # colonnes recalculées pour la nouvelle largeur
        return "break"

    def _choisir_mode(self, mode):
        if mode == self.mode:  # bouton du mode déjà affiché : retour à la taille du contenu
            self._retenir_taille(None)
        self.prefs.set(mode=mode)
        self._synchroniser()  # L : vue web ; S, M : fenêtre Tk
        if mode != "L":
            self._appliquer_geometrie()
            self._dessiner()

    def _zone_ecran(self):
        """Zone de travail (sans la barre des tâches) de l'écran où se trouve la fenêtre."""
        info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
        user32.GetMonitorInfoW(user32.MonitorFromWindow(self.hwnd, MONITOR_DEFAULTTONEAREST), ctypes.byref(info))
        return info.rcWork

    def _ajuster_taille(self):
        """Taille de la fenêtre : celle choisie pour le mode, sinon celle du contenu, jamais plus que la
        zone de travail de son écran. Contenu plus haut que la fenêtre : barre de défilement."""
        self.tk.update_idletasks()
        z = self._zone_ecran()
        w_max, h_max = z.right - z.left - 2 * MARGE, z.bottom - z.top - 2 * MARGE
        cw, ch = self.cadre.winfo_reqwidth(), self.cadre.winfo_reqheight()
        taille = self.taille or (cw, ch)
        w, h = min(taille[0], w_max), min(taille[1], h_max)
        defile = ch > h
        if defile:
            self.barre.pack(side="right", fill="y", before=self.vue)
            w = min(max(w, cw + self.barre.winfo_reqwidth()) if not self.taille else w, w_max)
        else:
            self.barre.pack_forget()
            self.vue.yview_moveto(0)
        largeur_vue = w - (self.barre.winfo_reqwidth() if defile else 0)
        self.vue.itemconfigure(self.id_cadre, width=max(largeur_vue, cw) if not self.taille else largeur_vue)
        self.vue.configure(scrollregion=(0, 0, max(largeur_vue, cw), ch))
        if (w, h) != (self.tk.winfo_width(), self.tk.winfo_height()):
            self.tk.geometry(f"{w}x{h}")
        self._garder_dans_ecran()

    def _molette(self, e):
        if self.barre.winfo_ismapped():
            self.vue.yview_scroll(-1 if e.delta > 0 else 1, "units")

    def _garder_dans_ecran(self):
        """Fenêtre qui déborde de son écran (mode plus détaillé, plus haut) : ramenée dedans, sans
        changer la position retenue (elle revient à sa place dans un mode plus petit)."""
        self.tk.update_idletasks()
        z = self._zone_ecran()
        w, h = self.tk.winfo_width(), self.tk.winfo_height()
        x0, y0 = self.prefs.get("x", 40), self.prefs.get("y", 40)
        x = max(z.left, min(x0, z.right - w))
        y = max(z.top, min(y0, z.bottom - h))
        if (x, y) != (self.tk.winfo_x(), self.tk.winfo_y()):
            self.tk.geometry(f"+{x}+{y}")

    def _basculer_verrou(self):
        self.prefs.set(verrou=not self.verrouille)
        self._dessiner()

    # --- commandes venues des autres fils ------------------------------------------

    def _ecouter(self):
        while True:
            try:
                c = self.commandes.get_nowait()
            except queue.Empty:
                break
            try:
                if c == "quitter":
                    self._arreter_web()
                    self.tk.destroy()
                    return
                self._commande(c)
            except Exception:  # une commande en échec ne doit pas arrêter la boucle
                log.exception("Widget de bureau : commande %r en échec", c)
        try:
            # Vue web fermée ou plantée alors qu'elle devrait être là : relancée (au plus toutes les 30 s).
            if self.visible and self.mode == "L" and (not self.vue_web or self.vue_web.poll() is not None) \
                    and time.time() - self.lancement_web > 30:
                self._synchroniser()
        except Exception:
            log.exception("Widget de bureau : relance de la vue web en échec")
        self.tk.after(300, self._ecouter)

    def _commande(self, c):
        if c == "afficher":
            self._synchroniser()
            self._dessiner()
            self._placer(HWND_BOTTOM)
        elif c == "masquer":
            self.tk.withdraw()
            self._arreter_web()
        elif c == "redessiner":
            self._dessiner(force=False)
        elif c == "reinitialiser":
            self._reinitialiser()
        elif isinstance(c, tuple) and c[0] == "mode" and c[1] != self.mode:  # choix fait dans la vue web
            log.info("Widget de bureau : mode %s choisi dans la vue web", c[1])
            self._choisir_mode(c[1])

    # --- vue web du mode L (vue_web.py, processus à part) ---------------------------

    def etat_web(self):
        return {"mode": self.mode, "verrou": self.verrouille}

    def depuis_web(self, c):
        """Appelée par le serveur web (POST /api/bureau) : mode ou verrou choisi dans la vue web,
        position et taille de sa fenêtre."""
        if isinstance(c.get("geometrie"), dict):
            g = c["geometrie"]
            x, y, w, h = (int(g[k]) for k in ("x", "y", "largeur", "hauteur"))
            self.prefs.set(x=x, y=y, tailles={**(self.prefs.get("tailles") or {}), "L": [w, h]})
        if isinstance(c.get("verrou"), bool):
            self.prefs.set(verrou=c["verrou"])
        if c.get("mode") in MODES:
            self.commandes.put(("mode", c["mode"]))
        return {**self.etat_web(), **({"mode": c["mode"]} if c.get("mode") in MODES else {})}

    def _synchroniser(self):
        """Mode L : la vue web à la place de la fenêtre Tk ; autres modes : l'inverse."""
        if self.visible and self.mode == "L":
            self.tk.withdraw()
            if not self.vue_web or self.vue_web.poll() is not None:
                w, h = self.taille or (1000, 700)
                self.vue_web = subprocess.Popen(
                    [sys.executable, "-m", "statusdots.vue_web", "--url", self.url.rstrip("/"),
                     "--x", str(self.prefs.get("x", 40)), "--y", str(self.prefs.get("y", 40)),
                     "--largeur", str(w), "--hauteur", str(h)],
                    cwd=Path(__file__).resolve().parent.parent, creationflags=subprocess.CREATE_NO_WINDOW)
                self.lancement_web = time.time()
        else:
            self._arreter_web()
            if self.visible:
                self.tk.deiconify()

    def _arreter_web(self):
        if self.vue_web and self.vue_web.poll() is None:
            self.vue_web.terminate()
        self.vue_web = None

    def _rafraichir(self):
        self._dessiner(force=False)
        self.tk.after(15000, self._rafraichir)

    # --- contenu -------------------------------------------------------------------

    def _lignes_vues(self, g):
        """Contrôles d'un groupe affichés sur une ligne à eux (mode M : les 4 premiers pas au vert)."""
        if self.mode == "S":
            return []
        return g["controles"] if self.mode == "L" else [c for c in g["controles"] if c["etat"] != "ok"][:4]

    def _structure(self, e):
        """Ce qui fixe la disposition : si rien n'en change, seuls les textes sont mis à jour."""
        return (self.mode, self.prefs.theme_effectif(), self.verrouille, tuple(self.taille or ()),
                e["global"], tuple((g["nom"], g["etat"], tuple((c["cle"], c["etat"]) for c in self._lignes_vues(g)))
                                   for g in e["groupes"]))

    def _dessiner(self, etat=None, force=True):
        """force=False (actualisation) : rien n'est reconstruit si la disposition n'a pas changé, seuls les
        textes des lignes changent ; sinon le nouveau contenu est construit hors écran, puis remplace
        l'ancien d'un coup (pas de fenêtre vide qui clignote)."""
        if not self.visible or self.en_deplacement or self.mode == "L":  # mode L : la vue web s'affiche
            return
        e = etat or self.moteur.etat()
        structure = self._structure(e)
        if not force and structure == self.structure:
            for g in e["groupes"]:
                for c in self._lignes_vues(g):
                    if c["cle"] in self.textes:
                        l, prefixe = self.textes[c["cle"]]
                        texte = f"{prefixe}{c['titre']} : {c['valeur']}"
                        if l.cget("text") != texte:
                            l.configure(text=texte)
            self._ajuster_taille()  # un texte plus long peut prendre une ligne de plus
            return
        self.structure = structure
        self._fermer_bulle()
        self.p = PALETTES[self.prefs.theme_effectif()]
        self.tk.configure(bg=self.p["fond"])
        self.poignee.configure(bg=self.p["fond"], fg=self.p["discret"])
        self.vue.configure(bg=self.p["fond"])
        ancien = self.cadre
        self.cadre = tk.Frame(self.vue, padx=12, pady=8, bg=self.p["fond"])
        self.textes = {}
        self._remplir(e)
        self.vue.delete(self.id_cadre)
        self.id_cadre = self.vue.create_window(0, 0, window=self.cadre, anchor="nw")
        ancien.destroy()
        if hasattr(self, "hwnd"):
            self._ajuster_taille()
        if self.verrouille:
            self.poignee.place_forget()
        else:
            self.poignee.place(relx=1, rely=1, anchor="se")
            self.poignee.lift()

    def _couleur(self, etat):
        return self.p[etat] if etat in ("attention", "critique") else self.p["discret"]

    def _pastille(self, etat, taille=10, parent=None):
        c = tk.Canvas(parent or self.cadre, width=taille, height=taille, bg=self.p["fond"], highlightthickness=0)
        c.create_oval(1, 1, taille - 1, taille - 1, fill=COULEURS[etat], outline="")
        return c

    def _texte(self, texte, couleur, taille=10, gras=False, replier=False, parent=None):
        l = tk.Label(parent or self.cadre, text=texte, fg=couleur, bg=self.p["fond"], anchor="w", justify="left",
                     font=(POLICE, taille, "bold") if gras else (POLICE, taille),
                     wraplength=self.largeur_texte if replier else 0)
        return l

    def _bouton(self, parent, texte, action, bulle, actif=False, icone=False):
        fond = self.p["actif"] if actif else self.p["fond"]
        b = tk.Label(parent, text=texte, fg=self.p["texte"] if actif else self.p["discret"], bg=fond,
                     font=(ICONES, 9) if icone else (POLICE, 8, "bold"), cursor="hand2", padx=4, pady=1)
        b.bind("<Button-1>", lambda e: (action(), "break")[1])
        b.bind("<ButtonRelease-1>", lambda e: "break")
        b.bind("<Double-Button-1>", lambda e: "break")
        b.bind("<Enter>", lambda e: (b.configure(bg=self.p["survol"]), self._ouvrir_bulle(b, bulle)))
        b.bind("<Leave>", lambda e: (b.configure(bg=fond), self._fermer_bulle()))
        return b

    def _entete(self, e, nb):
        self._pastille(e["global"], 12).grid(row=0, column=0, sticky="w", padx=(0, 8), pady=2)
        if self.mode == "S":
            self._texte("Supervision", self.p["texte"], gras=True).grid(row=0, column=1, sticky="w")
        else:
            titre = tk.Frame(self.cadre, bg=self.p["fond"])
            self._texte("Supervision", self.p["texte"], gras=True, parent=titre).grid(row=0, column=0)
            self._texte("tout va bien" if not nb else f"{nb} à regarder", self._couleur(e["global"]),
                        9, parent=titre).grid(row=0, column=1, padx=(10, 0))
            titre.grid(row=0, column=1, sticky="w")
        boutons = tk.Frame(self.cadre, bg=self.p["fond"])
        for i, m in enumerate(MODES):
            libelle = {"S": "Réduit : pastilles", "M": "Moyen : ce qui n'est pas au vert",
                       "L": "Détaillé : tous les contrôles"}[m]
            self._bouton(boutons, m, lambda m=m: self._choisir_mode(m), libelle,
                         actif=m == self.mode).grid(row=0, column=i)
        self._bouton(boutons, VERROU if self.verrouille else DEVERROU, self._basculer_verrou,
                     "Déverrouiller" if self.verrouille else "Verrouiller (ni déplacement ni redimensionnement)",
                     actif=self.verrouille, icone=True).grid(row=0, column=3, padx=(6, 0))
        self._bouton(boutons, ACTUALISER, self.moteur.relancer, "Relancer les contrôles maintenant",
                     icone=True).grid(row=0, column=4, padx=(2, 0))
        self._bouton(boutons, OUVRIR, lambda: webbrowser.open(self.url), "Ouvrir le tableau de bord",
                     icone=True).grid(row=0, column=5, padx=(2, 0))
        boutons.grid(row=0, column=2, sticky="ne", padx=(12, 0))
        self.cadre.grid_columnconfigure(1, weight=1)

    def _remplir(self, e):
        problemes = [c for g in e["groupes"] for c in g["controles"] if c["etat"] != "ok"]
        self._entete(e, len(problemes))
        # Nombre de colonnes : avec une taille choisie, autant que la largeur en permet ; sans, une seule,
        # sauf si le contenu dépasse la hauteur de l'écran.
        taille = self.taille
        largeur = (taille[0] - 24) if taille else None
        n_max = max(1, (largeur + ECART_COLONNES) // (LARGEUR_COLONNE + ECART_COLONNES)) if largeur else 1
        z = self._zone_ecran() if hasattr(self, "hwnd") else None
        ecran = (z.bottom - z.top - 2 * MARGE) if z else 10 ** 6
        # Hauteur pour les groupes : celle de la fenêtre (au plus celle de l'écran) moins l'en-tête.
        dispo = max(HAUTEUR_MIN, min(taille[1], ecran) - 60) if taille else ecran - 60
        corps = tk.Frame(self.cadre, bg=self.p["fond"])
        corps.grid(row=1, column=0, columnspan=3, sticky="nw")
        self.largeur_texte = ((largeur - (n_max - 1) * ECART_COLONNES) // n_max if largeur else 420) - 40
        blocs = self._blocs(corps, e["groupes"], dispo)
        n = self._ranger(blocs, dispo, n_max if taille else None, compter=True)
        if taille and n < n_max:  # moins de colonnes qu'il n'en tient : les textes s'élargissent d'autant
            for b, _ in blocs:
                b.destroy()
            self.textes = {}
            self.largeur_texte = (largeur - (n - 1) * ECART_COLONNES) // n - 40
            blocs = self._blocs(corps, e["groupes"], dispo)
            n = min(n_max, self._ranger(blocs, dispo, None, compter=True))
        self._ranger(blocs, dispo, n)

    def _blocs(self, corps, groupes, dispo):
        """[(cadre, hauteur)] : un cadre par groupe ; un groupe plus haut que `dispo` est coupé en
        morceaux (« (suite) »), pour qu'aucune colonne ne dépasse."""
        blocs = []
        for g in groupes:
            b = self._groupe(corps, g)
            corps.update_idletasks()
            h, lignes = b.winfo_reqheight(), self._lignes_vues(g)
            if h <= dispo or len(lignes) < 2:
                blocs.append((b, h))
                continue
            b.destroy()
            par = -(-len(lignes) // -(-h // dispo))  # lignes par morceau
            for i in range(0, len(lignes), par):
                b = self._groupe(corps, g, lignes[i:i + par], suite=i > 0)
                corps.update_idletasks()
                blocs.append((b, b.winfo_reqheight()))
        return blocs

    def _ranger(self, blocs, dispo, n, compter=False):
        """Blocs dans l'ordre, colonne après colonne, sans dépasser `dispo` ; avec n colonnes imposées,
        hauteurs à peu près égales. compter=True : seulement le nombre de colonnes nécessaires."""
        hauteurs = [h for _, h in blocs]
        plus_haut, total = max(hauteurs, default=0), sum(hauteurs)
        limite = max(plus_haut, dispo if n is None else min(dispo, max(total / n * 1.08, plus_haut)))
        # Un cadre par colonne (une grille commune alignerait les rangées d'une colonne à l'autre).
        col, cumul, colonnes = 0, 0, []
        for b, h in blocs:
            if cumul and cumul + h > limite and (n is None or col < n - 1):
                col, cumul = col + 1, 0
            if not compter:
                if col == len(colonnes):
                    c = tk.Frame(b.master, bg=self.p["fond"])
                    c.grid(row=0, column=col, sticky="nw", padx=(0 if col == 0 else ECART_COLONNES, 0))
                    colonnes.append(c)
                b.pack(in_=colonnes[col], anchor="w")
                b.lift()  # créé avant le cadre de sa colonne, il serait caché dessous
            cumul += h
        return col + 1

    def _groupe(self, parent, g, lignes=None, suite=False):
        """Un groupe (ou un morceau de groupe : `lignes`, `suite`) dans son propre cadre."""
        f = tk.Frame(parent, bg=self.p["fond"])
        mauvais = [c for c in g["controles"] if c["etat"] != "ok"]
        pastille = self._pastille(g["etat"], parent=f)
        pastille.grid(row=0, column=0, sticky="w", padx=(0, 8), pady=2)
        nom = self._texte(g["nom"] + (" (suite)" if suite else ""), self.p["texte"], gras=self.mode == "L", parent=f)
        nom.grid(row=0, column=1, sticky="w")
        if self.mode == "S":
            # Info-bulle composée au survol, avec les valeurs du moment (le widget n'est pas
            # redessiné tant que les couleurs ne changent pas).
            for w in (pastille, nom):
                w.bind("<Enter>", lambda ev, w=w, n=g["nom"]: self._ouvrir_bulle(w, self._detail_groupe(n)), add="+")
                w.bind("<Leave>", lambda ev: self._fermer_bulle(), add="+")
            return f
        if not suite:
            self._texte("OK" if not mauvais else f"{len(mauvais)} à regarder",
                        self._couleur(g["etat"]), 9, parent=f).grid(row=0, column=2, sticky="w", padx=(12, 0))
        for rangee, c in enumerate(self._lignes_vues(g) if lignes is None else lignes, start=1):
            if self.mode == "L":
                self._pastille(c["etat"], 7, parent=f).grid(row=rangee, column=0, sticky="e", padx=(0, 8))
                prefixe, couleur = "", self._couleur(c["etat"]) if c["etat"] != "ok" else self.p["discret"]
            else:
                prefixe, couleur = "   ", self._couleur(c["etat"])
            l = self._texte(f"{prefixe}{c['titre']} : {c['valeur']}", couleur, 9, replier=True, parent=f)
            l.grid(row=rangee, column=1, columnspan=2, sticky="w")
            self.textes[c["cle"]] = (l, prefixe)
        return f

    def _detail_groupe(self, nom):
        g = next((g for g in self.moteur.etat()["groupes"] if g["nom"] == nom), None)
        return "\n".join(f"{'●' if c['etat'] != 'ok' else '·'} {c['titre']} : {c['valeur']}"
                         for c in g["controles"]) if g else nom

    # --- info-bulles -------------------------------------------------------------

    def _ouvrir_bulle(self, widget, texte):
        self._fermer_bulle()
        self.bulle = tk.Toplevel(self.tk)
        self.bulle.overrideredirect(True)
        self.bulle.attributes("-topmost", True)
        tk.Label(self.bulle, text=texte, justify="left", font=(POLICE, 9), bg=self.p["survol"],
                 fg=self.p["texte"], padx=8, pady=5, wraplength=420).pack()
        # Sous l'élément survolé ; si elle déborde de l'écran : décalée à gauche, ou au-dessus de l'élément.
        self.bulle.update_idletasks()
        z, w, h = self._zone_ecran(), self.bulle.winfo_reqwidth(), self.bulle.winfo_reqheight()
        x, y = widget.winfo_rootx() + 16, widget.winfo_rooty() + widget.winfo_height() + 4
        if y + h > z.bottom:
            y = widget.winfo_rooty() - h - 4
        x, y = max(z.left, min(x, z.right - w)), max(z.top, min(y, z.bottom - h))
        self.bulle.geometry(f"+{x}+{y}")

    def _fermer_bulle(self):
        if self.bulle is not None:
            self.bulle.destroy()
            self.bulle = None
