"""Starts the demo dashboard (docs/demo/config.toml) on http://127.0.0.1:8399/ with throwaway data.

    python docs/demo/lancer.py

The service keeps its log and the location of its data in a fixed folder (%LOCALAPPDATA%\\supervision on
Windows, ~/.local/state/supervision on Linux). The demo points that folder to a temporary directory, so a
statusdots already running on this machine and its data are left alone. The host name shown under the title
is replaced by a neutral one.
"""
import json
import os
import runpy
import socket
import sys
import tempfile
from pathlib import Path

ICI = Path(__file__).resolve().parent
RACINE = ICI.parent.parent

temp = Path(tempfile.mkdtemp(prefix="statusdots-demo-"))
os.environ["LOCALAPPDATA"] = str(temp)                      # before statusdots is imported
os.environ["STATE_DIRECTORY"] = str(temp / "supervision")
socket.gethostname = lambda: "poste-de-travail"
# A few tasks for the new tab page.
(temp / "supervision").mkdir()
(temp / "supervision" / "taches.json").write_text(json.dumps([
    {"id": "demo1", "texte": "Agrandir le stockage des sauvegardes", "fait": False},
    {"id": "demo2", "texte": "Renouveler le certificat de la boutique", "fait": False},
    {"id": "demo3", "texte": "Tester une restauration de Nextcloud", "fait": True},
], ensure_ascii=False), encoding="utf-8")
sys.path.insert(0, str(RACINE))
sys.argv = ["statusdots", "--config", str(ICI / "config.toml"), "--sans-icone"]
print(f"Demo: http://127.0.0.1:8399/  (data in {temp}; Ctrl+C to stop)", flush=True)
try:
    runpy.run_module("statusdots", run_name="__main__", alter_sys=True)
except KeyboardInterrupt:
    pass
