"""Point d'entrée : python -m statusdots [--config fichier.toml] [--sans-icone] [--tester-alerte]
                  python -m statusdots --hacher-mot-de-passe   (empreinte pour [auth] mot_de_passe)

Sous Linux (service du serveur), jamais d'icône. Sans section [onglet] dans la configuration, pas de
page « Nouvel onglet ».
"""
import argparse
import logging
import os
import subprocess
import sys
import threading
import time
import tomllib
import webbrowser
from pathlib import Path

from . import location, network, server
from .alerts import Alerts
from .authentication import Authentication, make_hash
from .engine import Engine
from .preferences import Preferences


def main():
    p = argparse.ArgumentParser(prog="statusdots")
    p.add_argument("--config", default=os.environ.get("STATUSDOTS_CONFIG", "config.toml"))
    p.add_argument("--no-icon", action="store_true", help="service web seul, sans icône")
    # TRANSITION(english-v1): remove in wave 3 (old option, still used by deployed service units and shortcuts)
    p.add_argument("--sans-icone", dest="no_icon", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--wait-port", action="store_true", help=argparse.SUPPRESS)  # restart by the service itself
    p.add_argument("--test-alert", action="store_true", help="envoie un e-mail d'essai ([alerts]) et s'arrête")
    p.add_argument("--hash-password", action="store_true",
                   help="demande un mot de passe (sans l'afficher) et écrit son empreinte pour [auth] password")
    a = p.parse_args()
    a.no_icon = a.no_icon or sys.platform != "win32"
    if a.hash_password:
        import getpass
        password = getpass.getpass("Mot de passe (12 caractères au moins) : ")
        if password != getpass.getpass("Encore une fois : "):
            sys.exit("Les deux saisies diffèrent.")
        if len(password) < 12:
            sys.exit("Trop court.")
        print(make_hash(password))
        return

    config = tomllib.loads(Path(a.config).read_text(encoding="utf-8"))
    svc = config.setdefault("service", {})
    network.configure_box(config.get("network", {}).get("box"))
    if config.get("modules", {}).get("paths"):   # relatifs au fichier de configuration
        config["modules"]["paths"] = [str(Path(a.config).resolve().parent / c) for c in config["modules"]["paths"]]
    # Vue « Schéma » du tableau de bord : fichier commun au PC et au serveur (schema.toml à la racine).
    file_schema = Path(a.config).parent / svc.get("schema", "schema.toml")
    schema = tomllib.loads(file_schema.read_text(encoding="utf-8")) if file_schema.exists() else None
    # Vue « Sauvegardes » : matériel, données et flux de copie (sauvegardes.toml, commun lui aussi).
    file_backups = Path(a.config).parent / svc.get("backups", "backups.toml")
    backups = (tomllib.loads(file_backups.read_text(encoding="utf-8"))
                   if file_backups.exists() else None)
    # Journal et emplacement.json : toujours dans %LOCALAPPDATA%\supervision. Données et images : là où
    # emplacement.json l'indique (réglable depuis la page « Nouvel onglet »), sinon selon config.toml.
    location.FIXED.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=location.FIXED / "supervision.log", level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    if sys.stdout:  # absent sous pythonw
        logging.getLogger().addHandler(logging.StreamHandler())
    # Emplacement réglé depuis la page « Nouvel onglet » : seulement pour le service qui a cette page (PC).
    choice = location.read() if config.get("tab") is not None else {}
    folder = Path(os.path.expanduser(os.path.expandvars(str(choice.get("data") or svc.get("data")
                                                          or location.FIXED))))
    folder.mkdir(parents=True, exist_ok=True)
    location.mark(folder)
    tab = config.get("tab")
    if tab is not None and choice.get("images"):
        tab["images_folder"] = choice["images"]

    port = svc.get("port", 8300)
    url = f"http://127.0.0.1:{port}/"
    engine = Engine(config, folder)
    if "alerts" in config:
        alerts = Alerts(config["alerts"], engine)
        if a.test_alert:
            alerts.test()
            print("E-mail d'essai envoyé.")
            return
        engine.listeners.append(alerts.listener)
    prefs = Preferences(folder / "preferences.json")
    halt = threading.Event()
    restarting = threading.Event()

    def restart():
        """Après un changement d'emplacement : arrêt propre, puis relance (voir finally)."""
        restarting.set()
        halt.set()

    # Identification des navigateurs ([auth], voir authentification.py) ; secrets lus comme ceux de [service].
    auth = Authentication(config.get("auth", {}), folder, svc)
    for message in auth.warnings(svc.get("listen", "127.0.0.1")):
        logging.warning(message)
    for trial in range(30 if a.wait_port else 1):
        try:
            httpd = server.create(engine, port, prefs, tab, restart, svc.get("listen", "127.0.0.1"),
                                  svc.get("hosts", []),
                                  {"title": svc.get("title", "Supervision"), "description": svc.get("description", ""),
                                   "schema": schema, "backups": backups, "runbooks": svc.get("runbooks", ""),
                                   "pages": svc.get("pages", []),
                                   "home": svc.get("home", "")}, auth)
            break
        except OSError:
            if not a.wait_port and not a.no_icon:
                # Déjà lancé (port occupé) : on ouvre le tableau de bord de l'instance existante.
                webbrowser.open(url)
                return
            time.sleep(0.5)  # l'instance précédente libère le port
    else:
        logging.error("Port %d occupé (une autre instance, ou un autre programme) : choisir un autre `port` dans "
                      "[service] ou arrêter ce qui l'occupe", port)
        return
    logging.info("Démarrage : %s, %d contrôles, données dans %s", url, len(engine.checks), folder)

    threading.Thread(target=engine.loop, args=(halt,), daemon=True, name="engine").start()
    threading.Thread(target=httpd.serve_forever, daemon=True, name="web").start()
    engine.registry.start()
    try:
        if a.no_icon:
            halt.wait()
        else:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # texte net sur écran haute densité
            from . import icon
            icon.launch(engine, url, halt, restart)
    except KeyboardInterrupt:
        pass
    finally:
        halt.set()
        engine.registry.stop(restarting.is_set())
        httpd.shutdown()
        httpd.server_close()  # libère le port pour l'instance suivante
        logging.info("Arrêt" + (" pour redémarrage" if restarting.is_set() else ""))
        if restarting.is_set():
            args = [x for x in sys.argv[1:] if x != "--wait-port"]
            subprocess.Popen([sys.executable, "-m", "statusdots", *args, "--wait-port"],
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


if __name__ == "__main__":
    main()
