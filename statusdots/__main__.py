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

from . import emplacement, reseau, serveur
from .alertes import Alertes
from .authentification import Authentification, hacher
from .moteur import Moteur
from .preferences import Preferences


def main():
    p = argparse.ArgumentParser(prog="statusdots")
    p.add_argument("--config", default=os.environ.get("STATUSDOTS_CONFIG", "config.toml"))
    p.add_argument("--sans-icone", action="store_true", help="service web seul, sans icône")
    p.add_argument("--attendre-port", action="store_true", help=argparse.SUPPRESS)  # redémarrage par le service
    p.add_argument("--tester-alerte", action="store_true", help="envoie un e-mail d'essai ([alertes]) et s'arrête")
    p.add_argument("--hacher-mot-de-passe", action="store_true",
                   help="demande un mot de passe (sans l'afficher) et écrit son empreinte pour [auth] mot_de_passe")
    a = p.parse_args()
    a.sans_icone = a.sans_icone or sys.platform != "win32"
    if a.hacher_mot_de_passe:
        import getpass
        mdp = getpass.getpass("Mot de passe (12 caractères au moins) : ")
        if mdp != getpass.getpass("Encore une fois : "):
            sys.exit("Les deux saisies diffèrent.")
        if len(mdp) < 12:
            sys.exit("Trop court.")
        print(hacher(mdp))
        return

    config = tomllib.loads(Path(a.config).read_text(encoding="utf-8"))
    svc = config.setdefault("service", {})
    reseau.configurer_box(config.get("reseau", {}).get("box"))
    if config.get("modules", {}).get("chemins"):   # relatifs au fichier de configuration
        config["modules"]["chemins"] = [str(Path(a.config).resolve().parent / c) for c in config["modules"]["chemins"]]
    # Vue « Schéma » du tableau de bord : fichier commun au PC et au serveur (schema.toml à la racine).
    fichier_schema = Path(a.config).parent / svc.get("schema", "schema.toml")
    schema = tomllib.loads(fichier_schema.read_text(encoding="utf-8")) if fichier_schema.exists() else None
    # Vue « Sauvegardes » : matériel, données et flux de copie (sauvegardes.toml, commun lui aussi).
    fichier_sauvegardes = Path(a.config).parent / svc.get("sauvegardes", "sauvegardes.toml")
    sauvegardes = (tomllib.loads(fichier_sauvegardes.read_text(encoding="utf-8"))
                   if fichier_sauvegardes.exists() else None)
    # Journal et emplacement.json : toujours dans %LOCALAPPDATA%\supervision. Données et images : là où
    # emplacement.json l'indique (réglable depuis la page « Nouvel onglet »), sinon selon config.toml.
    emplacement.FIXE.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=emplacement.FIXE / "supervision.log", level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    if sys.stdout:  # absent sous pythonw
        logging.getLogger().addHandler(logging.StreamHandler())
    # Emplacement réglé depuis la page « Nouvel onglet » : seulement pour le service qui a cette page (PC).
    choix = emplacement.lire() if config.get("onglet") is not None else {}
    dossier = Path(os.path.expandvars(choix.get("donnees") or svc.get("donnees") or emplacement.FIXE))
    dossier.mkdir(parents=True, exist_ok=True)
    emplacement.marquer(dossier)
    onglet = config.get("onglet")
    if onglet is not None and choix.get("images"):
        onglet["dossier_images"] = choix["images"]

    port = svc.get("port", 8300)
    url = f"http://127.0.0.1:{port}/"
    moteur = Moteur(config, dossier)
    if "alertes" in config:
        alertes = Alertes(config["alertes"], moteur)
        if a.tester_alerte:
            alertes.tester()
            print("E-mail d'essai envoyé.")
            return
        moteur.ecouteurs.append(alertes.ecouteur)
    prefs = Preferences(dossier / "preferences.json")
    arret = threading.Event()
    redemarrage = threading.Event()

    def redemarrer():
        """Après un changement d'emplacement : arrêt propre, puis relance (voir finally)."""
        redemarrage.set()
        arret.set()

    # Identification des navigateurs ([auth], voir authentification.py) ; secrets lus comme ceux de [service].
    auth = Authentification(config.get("auth", {}), dossier, svc)
    for message in auth.avertissements(svc.get("ecoute", "127.0.0.1")):
        logging.warning(message)
    for essai in range(30 if a.attendre_port else 1):
        try:
            httpd = serveur.creer(moteur, port, prefs, onglet, redemarrer, svc.get("ecoute", "127.0.0.1"),
                                  svc.get("hotes", []),
                                  {"titre": svc.get("titre", "Supervision"), "description": svc.get("description", ""),
                                   "schema": schema, "sauvegardes": sauvegardes, "fiches": svc.get("fiches", ""),
                                   "pages": svc.get("pages", []),
                                   "accueil": svc.get("accueil", "")}, auth)
            break
        except OSError:
            if not a.attendre_port and not a.sans_icone:
                # Déjà lancé (port occupé) : on ouvre le tableau de bord de l'instance existante.
                webbrowser.open(url)
                return
            time.sleep(0.5)  # l'instance précédente libère le port
    else:
        logging.error("Redémarrage : port %d toujours occupé", port)
        return
    logging.info("Démarrage : %s, %d contrôles, données dans %s", url, len(moteur.controles), dossier)

    threading.Thread(target=moteur.boucle, args=(arret,), daemon=True, name="moteur").start()
    threading.Thread(target=httpd.serve_forever, daemon=True, name="web").start()
    moteur.registre.demarrer()
    try:
        if a.sans_icone:
            arret.wait()
        else:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # texte net sur écran haute densité
            from . import icone
            from .bureau import Bureau
            bureau = Bureau(moteur, url, prefs)
            bureau.demarrer()
            httpd.bureau = bureau  # GET / POST /api/bureau : la vue web du mode L (vue_web.py)
            moteur.apres_mesure.append(bureau.redessiner)  # fenêtre à jour dès qu'une mesure se termine
            icone.lancer(moteur, url, arret, prefs, bureau, redemarrer)
    except KeyboardInterrupt:
        pass
    finally:
        arret.set()
        moteur.registre.arreter(redemarrage.is_set())
        httpd.shutdown()
        httpd.server_close()  # libère le port pour l'instance suivante
        logging.info("Arrêt" + (" pour redémarrage" if redemarrage.is_set() else ""))
        if redemarrage.is_set():
            args = [x for x in sys.argv[1:] if x != "--attendre-port"]
            subprocess.Popen([sys.executable, "-m", "statusdots", *args, "--attendre-port"],
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


if __name__ == "__main__":
    main()
