"""Menu de l'icône de barre des tâches (ignoré si pystray n'est pas installé)."""
import threading
import unittest
from unittest import mock

try:
    import pystray
except Exception:  # pystray absent, ou sans interface graphique (serveur)
    pystray = None


class IconeFactice:
    def __init__(self, *_):
        self.menu, self.icon, self.title = None, None, None

    def run(self):
        pass

    def stop(self):
        pass


@unittest.skipUnless(pystray, "pystray absent")
class Menu(unittest.TestCase):
    def libelles_et_menu(self, **options):
        from statusdots import icone
        arret = threading.Event()
        self.addCleanup(arret.set)
        moteur = mock.MagicMock()
        moteur.etat.return_value = {"global": "ok", "groupes": []}
        cree = []

        def fabriquer(*a):
            cree.append(IconeFactice(*a))
            return cree[-1]

        with mock.patch.object(icone.pystray, "Icon", fabriquer):
            icone.lancer(moteur, "http://x/", arret, mock.MagicMock(), **options)
        return {str(i.text): i for i in cree[0].menu.items}, cree[0]

    def test_redemarrer_demande_la_relance(self):
        redemarrer = mock.MagicMock()
        items, ic = self.libelles_et_menu(redemarrer=redemarrer)
        items["Redémarrer la supervision"](ic)
        redemarrer.assert_called_once()

    def test_absent_sans_fonction_de_relance(self):
        items, _ = self.libelles_et_menu()
        self.assertFalse(items["Redémarrer la supervision"].visible)
