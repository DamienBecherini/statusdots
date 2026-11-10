"""Préférences de l'utilisateur (thème, fenêtre du bureau), partagées par l'icône, la fenêtre et la page web."""
import json
import threading

THEMES = {"auto": "Automatique (comme Windows)", "clair": "Clair", "sombre": "Sombre"}


class Preferences:
    def __init__(self, fichier):
        self.fichier = fichier
        self.verrou = threading.Lock()
        try:
            self.valeurs = json.loads(fichier.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.valeurs = {}

    def get(self, cle, defaut=None):
        with self.verrou:
            return self.valeurs.get(cle, defaut)

    def set(self, **valeurs):
        with self.verrou:
            self.valeurs.update(valeurs)
            self.fichier.write_text(json.dumps(self.valeurs, ensure_ascii=False), encoding="utf-8")

    @property
    def theme(self):
        return self.get("theme", "auto")

    def theme_effectif(self):
        """« clair » ou « sombre » : le choix de l'utilisateur, ou celui de Windows en automatique."""
        if self.theme != "auto":
            return self.theme
        try:
            import winreg  # Windows seulement
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
                return "clair" if winreg.QueryValueEx(k, "AppsUseLightTheme")[0] else "sombre"
        except (OSError, ImportError):
            return "sombre"
