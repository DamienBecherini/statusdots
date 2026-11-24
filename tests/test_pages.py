"""The scripts of the pages stay syntactically valid (skipped when Node.js is not installed)."""
import shutil
import subprocess
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent / "statusdots"
SCRIPTS = sorted([*(PACKAGE / "web").glob("*.js"), *(PACKAGE / "modules").glob("*/page.js")])

# The waiting page that the Open button of a stopped local service shows is a document written inside page.js: its
# own script is not seen by `node --check` of the file. It is built here as the browser builds it, then parsed.
WAITING_PAGE = r"""
const fs = require("fs"), vm = require("vm");
const source = fs.readFileSync(process.argv[1], "utf8").replace(/\r\n/g, "\n");
const start = source.indexOf("function waitingPage"), end = source.indexOf("async function openStarting", start);
if (start < 0 || end < 0) throw new Error("waitingPage, followed by openStarting, not found");
let html = "";
vm.runInNewContext(source.slice(start, end) + '\nwaitingPage({ id: "a/b", name: "Ser</script>vice" });', {
  location: { origin: "http://127.0.0.1:8300" }, encodeURIComponent, JSON, setTimeout() {},
  URL: { createObjectURL(blob) { html = blob.text; return "blob:test"; }, revokeObjectURL() {} },
  Blob: function (parts) { this.text = parts.join(""); },
});
const scripts = html.split("<script>");
if (scripts.length !== 2 || html.split("</script>").length !== 2) throw new Error("a name must not close the script");
const script = scripts[1].split("</script>")[0];
new vm.Script(script);
if (!script.includes('"api":"http://127.0.0.1:8300/api/services/a%2Fb"')) throw new Error("address of the state missing");
"""


@unittest.skipUnless(shutil.which("node"), "Node.js absent")
class Syntax(unittest.TestCase):
    def node(self, *args):
        return subprocess.run([shutil.which("node"), *args], capture_output=True, text=True, encoding="utf-8")

    def test_scripts_parse(self):
        self.assertIn("tab.js", [f.name for f in SCRIPTS])             # the scripts are really found
        self.assertIn("local_service", [f.parent.name for f in SCRIPTS])
        for f in SCRIPTS:
            r = self.node("--check", str(f))
            self.assertEqual(r.returncode, 0, f"{f.name} : {r.stderr[:500]}")

    def test_waiting_page_of_a_local_service(self):
        r = self.node("-e", WAITING_PAGE, str(PACKAGE / "modules" / "local_service" / "page.js"))
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
