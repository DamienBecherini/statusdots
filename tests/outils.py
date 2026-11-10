"""Outils communs aux tests : contrôle programmable, moteur sur dossier temporaire, service web réel sur un port libre.

Bibliothèque standard seulement, pour tourner aussi bien sur le PC que dans le conteneur du serveur :
    python -m unittest discover -s tests -t .
"""
import http.client
import json
import logging
import socket
import tempfile
import threading
import unittest
from pathlib import Path

from statusdots import serveur
from statusdots.modele import Indisponible, Resultat
from statusdots.moteur import Moteur

logging.disable(logging.CRITICAL)  # les échecs provoqués exprès par les tests ne doivent pas encombrer la sortie


class ControleEssai:
    """Se comporte comme un module de contrôle ; le test choisit ce qu'il renvoie ou l'exception qu'il lève."""

    def __init__(self):
        self.resultats, self.erreur = [], None

    def controler(self, _parametres, _ctx):
        if self.erreur:
            raise self.erreur
        return list(self.resultats)


def resultat(etat="ok", cle="essai/un", titre="Un", valeur="valeur", **autres):
    return Resultat(cle, titre, etat, valeur, **autres)


def port_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def appeler(port, methode, chemin, corps=None, entetes=None):
    """Requête HTTP réelle ; renvoie (code, JSON décodé ou octets bruts)."""
    connexion = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    donnees = None if corps is None else json.dumps(corps).encode("utf-8")
    connexion.request(methode, chemin, body=donnees, headers=entetes or {})
    reponse = connexion.getresponse()
    brut = reponse.read()
    connexion.close()
    try:
        return reponse.status, json.loads(brut)
    except ValueError:
        return reponse.status, brut


class RegistreEssai:
    """Remplace les modules réels par les contrôles programmables du test."""

    def __init__(self, types, routes):
        self.types, self._routes = types, routes

    def controle(self, type_):
        if type_ not in self.types:
            raise Indisponible(f"type inconnu : {type_}")
        return self.types[type_], None

    def routes(self):
        return list(self._routes)

    def pages(self):
        return []

    def page_fichier(self, _ident, _nom):
        return None


class CasEssai(unittest.TestCase):
    def setUp(self):
        temporaire = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temporaire.cleanup)
        self.dossier = Path(temporaire.name)
        self.controle = ControleEssai()
        self.autre_controle = ControleEssai()
        self.routes = []                # routes des modules, à compléter avant servir()

    def moteur(self, *controles, service=None):
        return Moteur({"service": service or {}, "controle": list(controles)}, self.dossier,
                      RegistreEssai({"essai": self.controle, "autre": self.autre_controle}, self.routes))

    def controle_simple(self, **autres):
        return {"type": "essai", "groupe": "Groupe", "intervalle": 10, **autres}

    def servir(self, moteur, **options):
        """Lance le vrai service web sur un port libre ; renvoie le port."""
        port = port_libre()
        httpd = serveur.creer(moteur, port, **options)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return port
