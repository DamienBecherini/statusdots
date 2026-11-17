"""Administrator collect (admin.json) of the Windows module: the file is read as written by the collector."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from statusdots.modules.windows import admin


class Collect(unittest.TestCase):
    def collect(self, content, **p):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        f = Path(d.name) / "admin.json"
        if content is not None:
            f.write_text(content, encoding="utf-8-sig")
        return admin._Collect({"file": str(f), **p})

    def test_recent_file_read(self):
        when = datetime.now(timezone.utc).isoformat(timespec="seconds")
        c = self.collect(json.dumps({"collect": when, "drives": [], "bitlocker": [], "errors": []}))
        self.assertIsNone(c.problem)
        self.assertEqual(c.data["drives"], [])

    def test_old_file_reported(self):
        when = (datetime.now(timezone.utc) - timedelta(hours=5)).isoformat(timespec="seconds")
        c = self.collect(json.dumps({"collect": when}), collect_age_min=90)
        self.assertIn("dernière collecte", c.problem)

    def test_missing_or_unreadable_file(self):
        self.assertIn("collecte non installée", self.collect(None).problem)
        self.assertIn("fichier illisible", self.collect("{").problem)


if __name__ == "__main__":
    unittest.main()
