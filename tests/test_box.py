"""Router (box) answering instead of the site: the signs come from the configuration."""
import unittest
from unittest import mock

from statusdots import network

CERT_NAME = b"\x30\x82 junk CN=Box.Example junk"
CERT_IP = b"junk \x87\x04\x0a\x00\x00\x01 junk"
CERT_OTHER = b"junk CN=site.example junk"


class Connection:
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
    def set(self, *marks):
        network.configure_box(marks)
        self.addCleanup(network.configure_box, ())

    def test_no_configuration_no_detection(self):
        self.assertFalse(network._is_the_box("site.example", "10.0.0.1", CERT_NAME))

    def test_name_in_certificate(self):
        self.set("box.example")
        self.assertTrue(network._is_the_box("site.example", "203.0.113.5", CERT_NAME))
        self.assertFalse(network._is_the_box("site.example", "203.0.113.5", CERT_OTHER))

    def test_ip_address_that_answers(self):
        self.set("10.0.0.1")
        self.assertTrue(network._is_the_box("site.example", "10.0.0.1"))
        self.assertFalse(network._is_the_box("site.example", "203.0.113.5"))

    def test_ip_address_in_the_certificate(self):
        self.set("10.0.0.1")
        self.assertTrue(network._is_the_box("site.example", "203.0.113.5", CERT_IP))
        self.assertTrue(network._is_the_box("site.example", "203.0.113.5", b"CN=10.0.0.1"))

    def test_the_box_itself_is_not_blocked(self):
        self.set("box.example", "10.0.0.1")
        self.assertFalse(network._is_the_box("10.0.0.1", "10.0.0.1", CERT_NAME))
        self.assertFalse(network._is_the_box("box.example", "10.0.0.1", CERT_NAME))

    def test_intercepted_http_request(self):
        self.set("10.0.0.1")
        with mock.patch.object(network.http.client, "HTTPConnection", Connection):
            with self.assertRaises(network.Blocked):
                network.fetch("http://site.example/")

    def test_normal_http_request(self):
        with mock.patch.object(network.http.client, "HTTPConnection", Connection):
            self.assertEqual(network.fetch("http://site.example/")[0], 200)

    def test_box_named_in_a_message(self):
        self.set("Box.Example")
        self.assertTrue(network.mentions_box("certificate subject name (box.example) does not match"))
        self.assertFalse(network.mentions_box("authentication required"))
