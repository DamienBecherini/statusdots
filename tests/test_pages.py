"""The scripts of the pages stay syntactically valid (skipped when Node.js is not installed)."""
import shutil
import subprocess
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "supervision" / "web"


@unittest.skipUnless(shutil.which("node"), "Node.js absent")
class Syntax(unittest.TestCase):
    def test_scripts_parse(self):
        for f in sorted(WEB.glob("*.js")):
            r = subprocess.run([shutil.which("node"), "--check", str(f)], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, f"{f.name} : {r.stderr[:500]}")
