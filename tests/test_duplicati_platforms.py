"""Contrôle Duplicati hors de Windows : dossier par défaut et détection du processus."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from statusdots import system
from statusdots.modules.duplicati import check


class DefaultFolder(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "chemins POSIX")
    def test_first_folder_that_contains_base(self):
        home = Path(tempfile.mkdtemp())
        (home / ".config" / "Duplicati").mkdir(parents=True)
        (home / ".config" / "Duplicati" / "Duplicati-server.sqlite").write_bytes(b"")
        with mock.patch.dict(os.environ, {"HOME": str(home)}):
            self.assertEqual(check.default_folder(), home / ".config" / "Duplicati")

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_windows(self):
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": "X"}):
            self.assertEqual(check.default_folder(), Path("X") / "Duplicati")


class ProcessPosix(unittest.TestCase):
    def active(self, output_ps, pattern="Duplicati"):
        with mock.patch.object(system.sys, "platform", "linux"), \
                mock.patch.object(system, "launch", return_value=(0, output_ps.encode(), b"")):
            return system.active_process(pattern)

    def test_program_native(self):
        self.assertTrue(self.active("/usr/lib/duplicati/duplicati-server --webservice-port=8200\n"))

    def test_launched_by_a_interpreter(self):
        self.assertTrue(self.active("mono /usr/lib/duplicati/Duplicati.Server.exe\n"))

    def test_absent(self):
        self.assertFalse(self.active("/usr/bin/python3 -m statusdots\nbash\n"))

    def test_word_in_a_argument_distant_ignore(self):
        self.assertFalse(self.active("grep -r something /home/x/duplicati-notes\n"))


if __name__ == "__main__":
    unittest.main()
