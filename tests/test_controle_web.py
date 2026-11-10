"""Contrôle « http » : un site bloqué par la box ou injoignable, selon qu'Internet répond ou non."""
import unittest
from unittest import mock

from statusdots.modele import Indisponible
from statusdots.modules.systeme import web
from statusdots.reseau import Bloque

SITE, TEMOIN = "https://site.exemple/", "https://temoin.exemple/"
PARAMS = {"elements": [{"nom": "site", "url": SITE}], "internet": [TEMOIN]}


def requete(site, temoin):
    """Faux `requete` : pour chaque adresse, l'exception à lever, ou None pour une réponse normale."""
    def f(url, *_a, **_k):
        erreur = site if url == SITE else temoin
        if erreur:
            raise erreur
        return 200, b"", 0.1
    return f


class Blocage(unittest.TestCase):
    def mesurer(self, site, temoin):
        with mock.patch.object(web, "requete", requete(site, temoin)):
            return web.controler(PARAMS, None)[0]

    def test_internet_entier_bloque_par_la_box_site_gris(self):
        r = self.mesurer(Bloque("box"), Bloque("box"))
        self.assertEqual((r.etat, r.valeur), ("inconnu", "non vérifiable : Internet coupé"))

    def test_site_seul_bloque_reste_rouge(self):
        r = self.mesurer(Bloque("box"), None)
        self.assertEqual((r.etat, r.valeur), ("critique", "bloqué par la box"))

    def test_site_injoignable_internet_coupe_gris(self):
        self.assertEqual(self.mesurer(Indisponible("x"), Indisponible("x")).etat, "inconnu")

    def test_site_injoignable_internet_present_rouge(self):
        self.assertEqual(self.mesurer(Indisponible("x"), None).etat, "critique")
