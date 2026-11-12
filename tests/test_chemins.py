"""Chemins des contrôles de fichiers : ~ et variables d'environnement acceptés (comme dans `git`)."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from statusdots.modules.systeme import espace, fichiers, fraicheur


class Chemins(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())
        (self.dossier / "a.bak").write_bytes(b"x" * 10)

    def test_espace_accepte_tilde_et_variable(self):
        with mock.patch.dict(os.environ, {"HOME": str(self.dossier), "USERPROFILE": str(self.dossier),
                                          "STATUSDOTS_ESSAI": str(self.dossier)}):
            r = espace.controler({"volumes": [{"chemin": "~", "nom": "a"},
                                              {"chemin": "$STATUSDOTS_ESSAI", "nom": "b"}]}, None)
        self.assertEqual([x.etat for x in r], ["ok", "ok"])

    def test_fichiers_accepte_une_variable(self):
        with mock.patch.dict(os.environ, {"STATUSDOTS_ESSAI": str(self.dossier)}):
            r = fichiers.controler({"fichiers": [{"chemin": "$STATUSDOTS_ESSAI/a.bak", "nom": "a"}]}, None)
        self.assertEqual(r[0].etat, "ok")

    def test_fraicheur_accepte_une_variable(self):
        with mock.patch.dict(os.environ, {"STATUSDOTS_ESSAI": str(self.dossier)}):
            r = fraicheur.controler({"elements": [{"nom": "a", "dossier": "$STATUSDOTS_ESSAI", "motif": "*.bak",
                                                   "orange_h": 24, "rouge_h": 48}]}, None)
        self.assertEqual(r[0].etat, "ok", r[0].valeur)


if __name__ == "__main__":
    unittest.main()
