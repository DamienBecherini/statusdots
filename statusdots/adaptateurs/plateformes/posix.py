"""Linux et macOS : ss ou lsof pour les ports, signaux pour l'arrêt. Une capacité sans outil lève CapaciteAbsente."""
import os
import re
import shutil
import signal
import subprocess
import sys
import time

from ...ports import CapaciteAbsente

DELAI_ARRET_S = 5


def _sortie(*commande, timeout=30):
    return subprocess.run(commande, capture_output=True, text=True, errors="replace", timeout=timeout).stdout


def _par_ss(port):
    resultat = []
    for ligne in _sortie("ss", "-H", "-l", "-t", "-n", "-p", "sport", "=", f":{int(port)}").splitlines():
        champs = ligne.split()
        if len(champs) < 4:
            continue
        adresse = champs[3].rsplit(":", 1)[0].strip("[]")
        for nom, pid in re.findall(r'\("([^"]+)",pid=(\d+)', ligne):
            resultat.append({"pid": int(pid), "adresse": adresse, "nom": nom})
    return resultat


def _par_lsof(port):
    resultat, pid, nom = [], None, ""
    for ligne in _sortie("lsof", "-nP", f"-iTCP:{int(port)}", "-sTCP:LISTEN", "-Fpcn").splitlines():
        champ, valeur = ligne[:1], ligne[1:]
        if champ == "p":
            pid = int(valeur)
        elif champ == "c":
            nom = valeur
        elif champ == "n":
            resultat.append({"pid": pid, "adresse": valeur.rsplit(":", 1)[0].strip("[]"), "nom": nom})
    return resultat


def _enfants(pid):
    return [int(x) for x in _sortie("pgrep", "-P", str(pid)).split()]


def _descendants(pid):
    return [d for e in _enfants(pid) for d in (e, *_descendants(e))]


def _vivant(pid):
    etat = _sortie("ps", "-o", "stat=", "-p", str(pid)).strip()
    return bool(etat) and not etat.startswith("Z")         # zombie : terminé, seul son parent doit encore le relever


def _signaler(pids, sig):
    for pid in pids:
        try:
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError):
            pass


class Posix:
    def ecouteurs(self, port):
        if shutil.which("ss"):
            return _par_ss(port)
        if shutil.which("lsof"):
            return _par_lsof(port)
        raise CapaciteAbsente("ni ss ni lsof : impossible de trouver le processus qui écoute sur le port")

    def terminer_arbre(self, pid):
        pids = [pid, *_descendants(pid)]
        _signaler(reversed(pids), signal.SIGTERM)
        limite = time.monotonic() + DELAI_ARRET_S
        while time.monotonic() < limite and any(_vivant(p) for p in pids):
            time.sleep(0.1)
        _signaler([p for p in pids if _vivant(p)], signal.SIGKILL)

    def choisir_dossier(self, depart=""):
        if sys.platform == "darwin":
            commande = ["osascript", "-e", "POSIX path of (choose folder)"]
        elif shutil.which("zenity"):
            commande = ["zenity", "--file-selection", "--directory", f"--filename={depart}/"]
        elif shutil.which("kdialog"):
            commande = ["kdialog", "--getexistingdirectory", str(depart)]
        else:
            raise CapaciteAbsente("aucun sélecteur de dossier (zenity ou kdialog) : saisir le chemin")
        r = subprocess.run(commande, capture_output=True, text=True, errors="replace", timeout=600)
        return (r.stdout.strip() or None) if r.returncode == 0 else None

    def ouvrir_dossier(self, chemin):
        programme = "open" if sys.platform == "darwin" else "xdg-open"
        if not shutil.which(programme):
            raise CapaciteAbsente(f"« {programme} » introuvable : ouverture du dossier impossible")
        subprocess.Popen([programme, str(chemin)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def corbeille(self, chemins):
        if shutil.which("gio"):
            commande = ["gio", "trash", *chemins]
        elif shutil.which("trash"):
            commande = ["trash", *chemins]
        else:
            raise CapaciteAbsente("ni gio ni trash : mise à la corbeille impossible, rien n'est supprimé")
        r = subprocess.run(commande, capture_output=True, text=True, errors="replace", timeout=60)
        if r.returncode:
            raise OSError(f"mise à la corbeille impossible : {r.stderr.strip()[:200]}")

    def lancer_tache(self, nom):
        raise CapaciteAbsente("tâches planifiées : Windows seulement")

    def etat_tache(self, nom):
        raise CapaciteAbsente("tâches planifiées : Windows seulement")
