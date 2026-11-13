"""Starts the demo dashboard (docs/demo/config.toml) on http://127.0.0.1:8399/ with throwaway data.

    python docs/demo/launch.py
    UNSPLASH_ACCESS_KEY=... python docs/demo/launch.py     # new tab page with an Unsplash photo and its credit
    python docs/demo/launch.py --private-modules <folder>   # also load modules kept outside this repository

The service keeps its log and the location of its data in a fixed folder (%LOCALAPPDATA%\\supervision on
Windows, ~/.local/state/supervision on Linux). The demo points that folder to a temporary directory, so a
statusdots already running on this machine and its data are left alone. The host name shown under the title
is replaced by a neutral one.

--private-modules: the README screenshot of the new tab page also shows a « IA locale » module (start a local
LLM, GPU temperature) that is not published yet. With this option, the modules of that folder are loaded, and
the module is given a port where nothing runs, so it cannot drive a real server.
"""
import argparse
import json
import os
import runpy
import socket
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent

a = argparse.ArgumentParser()
a.add_argument("--private-modules", help="folder of extra modules (local_ai) to load as well")
a = a.parse_args()

temp = Path(tempfile.mkdtemp(prefix="statusdots-demo-"))
data = temp / "supervision"
data.mkdir()
os.environ["LOCALAPPDATA"] = str(temp)                      # before statusdots is imported
os.environ["STATE_DIRECTORY"] = str(data)
socket.gethostname = lambda: "workstation"

# Configuration copied next to the data: absolute paths for the modules and the two view files.
text = (HERE / "config.toml").read_text(encoding="utf-8")
paths = [str(HERE / "modules")] + ([str(Path(a.private_modules).resolve())] if a.private_modules else [])
text = text.replace('[modules]\npaths = ["modules"]', "[modules]\npaths = " + json.dumps(paths))
text = text.replace("[service]\n", "[service]\nschema = " + json.dumps(str(HERE / "schema.toml"))
                    + "\nbackups = " + json.dumps(str(HERE / "backups.toml")) + "\n", 1)
if a.private_modules:
    text += ('\n[local_ai]\nserver = "absent"\nport = 8099\nname = "llama.cpp · Qwen3.6, vision (rapide)"\n'
             'open_webui = "https://ai.example.com/"\n'
             '[local_ai.inferssd]\nname = "InferSSD · Qwen3.8 Flash Next (105 Gio, lent)"\nprogram = "absent"\n')
config = temp / "config.toml"
config.write_text(text, encoding="utf-8")

# New tab page: layout of docs/demo/tab.json, a few tasks.
tab = json.loads((HERE / "tab.json").read_text(encoding="utf-8"))
if not os.environ.get("UNSPLASH_ACCESS_KEY"):
    tab["background"]["source"] = "none"
if not a.private_modules:
    tab["modules"] = [m for m in tab["modules"] if m["type"] != "ai"]
(data / "tab.json").write_text(json.dumps(tab, ensure_ascii=False), encoding="utf-8")
(data / "tasks.json").write_text(json.dumps([
    {"id": "demo1", "text": "Agrandir le disque", "done": False},    # short: the clock and the tasks stay centred
    {"id": "demo2", "text": "Certificat boutique", "done": False},
    {"id": "demo3", "text": "Tester une restauration", "done": True},
], ensure_ascii=False), encoding="utf-8")

sys.path.insert(0, str(ROOT))
sys.argv = ["statusdots", "--config", str(config), "--no-icon"]
print(f"Demo: http://127.0.0.1:8399/  (data in {temp}; Ctrl+C to stop)", flush=True)
try:
    runpy.run_module("statusdots", run_name="__main__", alter_sys=True)
except KeyboardInterrupt:
    pass
