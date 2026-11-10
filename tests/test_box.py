"""Box qui répond à la place du site : les signes viennent de la configuration."""
import unittest
from unittest import mock

from statusdots import reseau

CERT_NOM = b"\x30\x82 junk CN=Box.Example junk"
CERT_IP = b"junk \x87\x04\x0a\x00\x00\x01 junk"
CERT_AUTRE = b"junk CN=site.example junk"


class Connexion:
    def __init__(self, *_a, **_k):
        self.sock = mock.Mock()
        self.sock.getpeername.return_value = ("10.0.0.1", 80)

    def connect(self):
        pass

    def close(self):
        pass

    def request(self, *_a, **_k):
        pass

    def getresponse(self):
        return mock.Mock(status=200, read=lambda: b"ok", getheaders=lambda: [])


class Box(unittest.TestCase):
    def regler(self, *marques):
        reseau.configurer_box(marques)
        self.addCleanup(reseau.configurer_box, ())

    def test_sans_configuration_aucune_detection(self):
        self.assertFalse(reseau._est_la_box("site.example", "10.0.0.1", CERT_NOM))

    def test_nom_dans_le_certificat(self):
        self.regler("box.example")
        self.assertTrue(reseau._est_la_box("site.example", "203.0.113.5", CERT_NOM))
        self.assertFalse(reseau._est_la_box("site.example", "203.0.113.5", CERT_AUTRE))

    def test_adresse_ip_qui_repond(self):
        self.regler("10.0.0.1")
        self.assertTrue(reseau._est_la_box("site.example", "10.0.0.1"))
        self.assertFalse(reseau._est_la_box("site.example", "203.0.113.5"))

    def test_adresse_ip_dans_le_certificat(self):
        self.regler("10.0.0.1")
        self.assertTrue(reseau._est_la_box("site.example", "203.0.113.5", CERT_IP))
        self.assertTrue(reseau._est_la_box("site.example", "203.0.113.5", b"CN=10.0.0.1"))

    def test_la_box_elle_meme_n_est_pas_bloquee(self):
        self.regler("box.example", "10.0.0.1")
        self.assertFalse(reseau._est_la_box("10.0.0.1", "10.0.0.1", CERT_NOM))
        self.assertFalse(reseau._est_la_box("box.example", "10.0.0.1", CERT_NOM))

    def test_requete_http_interceptee(self):
        self.regler("10.0.0.1")
        with mock.patch.object(reseau.http.client, "HTTPConnection", Connexion):
            with self.assertRaises(reseau.Bloque):
                reseau.requete("http://site.example/")

    def test_requete_http_normale(self):
        with mock.patch.object(reseau.http.client, "HTTPConnection", Connexion):
            self.assertEqual(reseau.requete("http://site.example/")[0], 200)

    def test_mention_dans_un_message(self):
        self.regler("Box.Example")
        self.assertTrue(reseau.mentionne_box("certificate subject name (box.example) does not match"))
        self.assertFalse(reseau.mentionne_box("authentication required"))
