"""Chemins des contrôles de fichiers : ~ et variables d'environnement acceptés (comme dans `git`)."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from statusdots.modules.system import space, files, freshness


class Paths(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        (self.folder / "a.bak").write_bytes(b"x" * 10)

    def test_space_accepted_tilde_and_variable(self):
        with mock.patch.dict(os.environ, {"HOME": str(self.folder), "USERPROFILE": str(self.folder),
                                          "STATUSDOTS_TRIAL": str(self.folder)}):
            r = space.check({"volumes": [{"path": "~", "name": "a"},
                                              {"path": "$STATUSDOTS_TRIAL", "name": "b"}]}, None)
        self.assertEqual([x.state for x in r], ["ok", "ok"])

    def test_files_accepted_a_variable(self):
        with mock.patch.dict(os.environ, {"STATUSDOTS_TRIAL": str(self.folder)}):
            r = files.check({"files": [{"path": "$STATUSDOTS_TRIAL/a.bak", "name": "a"}]}, None)
        self.assertEqual(r[0].state, "ok")

    def test_freshness_accepted_a_variable(self):
        with mock.patch.dict(os.environ, {"STATUSDOTS_TRIAL": str(self.folder)}):
            r = freshness.check({"elements": [{"name": "a", "folder": "$STATUSDOTS_TRIAL", "pattern": "*.bak",
                                                   "orange_h": 24, "red_h": 48}]}, None)
        self.assertEqual(r[0].state, "ok", r[0].value)


if __name__ == "__main__":
    unittest.main()
