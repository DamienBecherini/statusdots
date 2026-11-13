"""Contrôle Duplicati hors de Windows : dossier par défaut et détection du processus."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from statusdots import systeme
from statusdots.modules.duplicati import controle


class DossierParDefaut(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "chemins POSIX")
    def test_premier_dossier_qui_contient_la_base(self):
        maison = Path(tempfile.mkdtemp())
        (maison / ".config" / "Duplicati").mkdir(parents=True)
        (maison / ".config" / "Duplicati" / "Duplicati-server.sqlite").write_bytes(b"")
        with mock.patch.dict(os.environ, {"HOME": str(maison)}):
            self.assertEqual(controle.dossier_par_defaut(), maison / ".config" / "Duplicati")

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_windows(self):
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": "X"}):
            self.assertEqual(controle.dossier_par_defaut(), Path("X") / "Duplicati")


class ProcessusPosix(unittest.TestCase):
    def actif(self, sortie_ps, motif="Duplicati"):
        with mock.patch.object(systeme.sys, "platform", "linux"), \
                mock.patch.object(systeme, "lancer", return_value=(0, sortie_ps.encode(), b"")):
            return systeme.processus_actif(motif)

    def test_programme_natif(self):
        self.assertTrue(self.actif("/usr/lib/duplicati/duplicati-server --webservice-port=8200\n"))

    def test_lance_par_un_interpreteur(self):
        self.assertTrue(self.actif("mono /usr/lib/duplicati/Duplicati.Server.exe\n"))

    def test_absent(self):
        self.assertFalse(self.actif("/usr/bin/python3 -m statusdots\nbash\n"))

    def test_mot_dans_un_argument_lointain_ignore(self):
        self.assertFalse(self.actif("grep -r something /home/x/duplicati-notes\n"))


if __name__ == "__main__":
    unittest.main()
