"""The "http" check: a site blocked by the box or unreachable, depending on whether Internet answers."""
import unittest
from unittest import mock

from statusdots.model import Unavailable
from statusdots.modules.system import web
from statusdots.network import Blocked

SITE, SENTINEL = "https://site.exemple/", "https://temoin.exemple/"
PARAMS = {"elements": [{"name": "site", "url": SITE}], "internet": [SENTINEL]}


def fetch(site, sentinel):
    """Fake `fetch`: for each address, the exception to raise, or None for a normal response."""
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

    def test_internet_fully_blocked_by_the_box_gives_grey(self):
        r = self.measure(Blocked("box"), Blocked("box"))
        self.assertEqual((r.state, r.value), ("unknown", "non vérifiable : Internet coupé"))

    def test_only_the_site_blocked_stays_red(self):
        r = self.measure(Blocked("box"), None)
        self.assertEqual((r.state, r.value), ("critical", "bloqué par la box"))

    def test_site_unreachable_with_internet_down_is_grey(self):
        self.assertEqual(self.measure(Unavailable("x"), Unavailable("x")).state, "unknown")

    def test_site_unreachable_with_internet_up_is_red(self):
        self.assertEqual(self.measure(Unavailable("x"), None).state, "critical")
