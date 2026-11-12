"""Starts the demo dashboard (docs/demo/config.toml) on http://127.0.0.1:8399/ with throwaway data.

    python docs/demo/lancer.py
    UNSPLASH_ACCESS_KEY=... python docs/demo/lancer.py     # new tab page with an Unsplash photo and its credit
    python docs/demo/lancer.py --modules-prives <folder>   # also load modules kept outside this repository

The service keeps its log and the location of its data in a fixed folder (%LOCALAPPDATA%\\supervision on
Windows, ~/.local/state/supervision on Linux). The demo points that folder to a temporary directory, so a
statusdots already running on this machine and its data are left alone. The host name shown under the title
is replaced by a neutral one.

--modules-prives: the README screenshot of the new tab page also shows a « IA locale » module (start a local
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

ICI = Path(__file__).resolve().parent
RACINE = ICI.parent.parent

a = argparse.ArgumentParser()
a.add_argument("--modules-prives", help="folder of extra modules (ia_locale) to load as well")
a = a.parse_args()

temp = Path(tempfile.mkdtemp(prefix="statusdots-demo-"))
donnees = temp / "supervision"
donnees.mkdir()
os.environ["LOCALAPPDATA"] = str(temp)                      # before statusdots is imported
os.environ["STATE_DIRECTORY"] = str(donnees)
socket.gethostname = lambda: "poste-de-travail"

# Configuration copied next to the data: absolute paths for the modules and the two view files.
texte = (ICI / "config.toml").read_text(encoding="utf-8")
chemins = [str(ICI / "modules")] + ([str(Path(a.modules_prives).resolve())] if a.modules_prives else [])
texte = texte.replace('[modules]\nchemins = ["modules"]', "[modules]\nchemins = " + json.dumps(chemins))
texte = texte.replace("[service]\n", "[service]\nschema = " + json.dumps(str(ICI / "schema.toml"))
                      + "\nsauvegardes = " + json.dumps(str(ICI / "sauvegardes.toml")) + "\n", 1)
if a.modules_prives:
    texte += ('\n[ia_locale]\nserveur = "absent"\nport = 8099\nnom = "llama.cpp · Qwen3.6, vision (rapide)"\n'
              'open_webui = "https://ai.example.com/"\n'
              '[ia_locale.inferssd]\nnom = "InferSSD · Qwen3.8 Flash Next (105 Gio, lent)"\nprogramme = "absent"\n')
config = temp / "config.toml"
config.write_text(texte, encoding="utf-8")

# New tab page: layout of docs/demo/onglet.json, a few tasks.
onglet = json.loads((ICI / "onglet.json").read_text(encoding="utf-8"))
if not os.environ.get("UNSPLASH_ACCESS_KEY"):
    onglet["fond"]["source"] = "aucun"
if not a.modules_prives:
    onglet["modules"] = [m for m in onglet["modules"] if m["type"] != "ia"]
(donnees / "onglet.json").write_text(json.dumps(onglet, ensure_ascii=False), encoding="utf-8")
(donnees / "taches.json").write_text(json.dumps([
    {"id": "demo1", "texte": "Agrandir le stockage des sauvegardes", "fait": False},
    {"id": "demo2", "texte": "Renouveler le certificat de la boutique", "fait": False},
    {"id": "demo3", "texte": "Tester une restauration de Nextcloud", "fait": True},
], ensure_ascii=False), encoding="utf-8")

sys.path.insert(0, str(RACINE))
sys.argv = ["statusdots", "--config", str(config), "--sans-icone"]
print(f"Demo: http://127.0.0.1:8399/  (data in {temp}; Ctrl+C to stop)", flush=True)
try:
    runpy.run_module("statusdots", run_name="__main__", alter_sys=True)
except KeyboardInterrupt:
    pass
