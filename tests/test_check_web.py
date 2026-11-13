"""Contrôle « http » : un site bloqué par la box ou injoignable, selon qu'Internet répond ou non."""
import unittest
from unittest import mock

from statusdots.model import Unavailable
from statusdots.modules.system import web
from statusdots.network import Blocked

SITE, SENTINEL = "https://site.exemple/", "https://temoin.exemple/"
PARAMS = {"elements": [{"name": "site", "url": SITE}], "internet": [SENTINEL]}


def fetch(site, sentinel):
    """Faux `requete` : pour chaque adresse, l'exception à lever, ou None pour une réponse normale."""
    def f(url, *_a, **_k):
        error = site if url == SITE else sentinel
        if error:
            raise error
        return 200, b"", 0.1
    return f


class Blocking(unittest.TestCase):
    def measure(self, site, sentinel):
        with mock.patch.object(web, "fetch", fetch(site, sentinel)):
            return web.check(PARAMS, None)[0]

    def test_internet_whole_blocked_by_box_site_grey(self):
        r = self.measure(Blocked("box"), Blocked("box"))
        self.assertEqual((r.state, r.value), ("unknown", "non vérifiable : Internet coupé"))

    def test_site_only_blocked_remaining_red(self):
        r = self.measure(Blocked("box"), None)
        self.assertEqual((r.state, r.value), ("critical", "bloqué par la box"))

    def test_site_unreachable_internet_cut_grey(self):
        self.assertEqual(self.measure(Unavailable("x"), Unavailable("x")).state, "unknown")

    def test_site_unreachable_internet_present_red(self):
        self.assertEqual(self.measure(Unavailable("x"), None).state, "critical")
