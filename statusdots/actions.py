"""Actions lancées depuis la page : relancer une sauvegarde, sur le PC ou sur une machine du homelab.

Un contrôle déclare ses actions dans la configuration, par titre de résultat :
    actions = { "Documents (restic)" = { tache = "Sauvegarde des documents", libelle = "Lancer la sauvegarde" } }
ou `action = { … }` pour tous ses résultats. `confirmer` (facultatif) : avertissement affiché avant le
lancement (ex. « WSL va être arrêté »). Plusieurs boutons : une liste, ex.
    actions = { "Documents (restic)" = [
        { tache = "Sauvegarde…", libelle = "Lancer la sauvegarde", sauf = "dépôt verrouillé" },
        { tache = "Sauvegarde…", libelle = "Déverrouiller et relancer", si = "dépôt verrouillé" }] }
`si`, `sauf` (facultatifs) : expressions régulières cherchées (sans tenir compte de la casse) dans la valeur et
le détail du résultat ; le bouton n'est proposé que si `si` s'y trouve et que `sauf` ne s'y trouve pas. Une même
tâche peut ainsi changer de libellé selon la situation.

Deux sortes d'actions, désignées par `tache` (leur nom, le seul que la page transmet) :
- sans `hote` : `tache` est une tâche planifiée Windows, démarrée par Start-ScheduledTask (supervision du PC) ;
- avec `hote` (alias de ~/.ssh/config) : la machine reçoit en SSH le mot « lancer », puis « en_cours »
  toutes les 30 s jusqu'à ce qu'elle réponde « non ». La clé y est limitée par une commande imposée qui ne
  connaît que ces mots : la page ne peut rien faire d'autre.
Seules les actions ainsi déclarées peuvent être lancées (POST /api/action) : la page ne transmet qu'un nom,
jamais une commande. Pendant l'exécution, le résultat porte « en_cours » ; à la fin, les contrôles qui
déclarent l'action sont relancés, pour que la pastille reflète aussitôt le résultat.
"""
import logging
import re
import subprocess
import threading
import time

from .adaptateurs import plateformes
from .systeme import _SANS_FENETRE

log = logging.getLogger(__name__)
DUREE_MAX = 6 * 3600  # au-delà, on cesse de suivre l'action (elle continue de tourner)


def _liste(x):
    return x if isinstance(x, list) else ([x] if x else [])


def actions_du(controle, titre, resultat=None):
    """Actions déclarées pour un résultat (par son titre), dans l'ordre ; avec `resultat`, seulement celles
    dont les conditions `si` et `sauf` sont remplies."""
    declarees = _liste((controle.get("actions") or {}).get(titre) or controle.get("action"))
    if resultat is None:
        return declarees
    texte = f"{resultat.get('valeur', '')}\n{resultat.get('detail', '')}"
    trouve = lambda motif: re.search(motif, texte, re.IGNORECASE) is not None  # noqa: E731
    return [a for a in declarees
            if (not a.get("si") or trouve(a["si"])) and (not a.get("sauf") or not trouve(a["sauf"]))]


def action_du(controle, titre, resultat=None):
    """Première action applicable à un résultat, ou None."""
    return next(iter(actions_du(controle, titre, resultat)), None)


def _declarees(controle):
    return [a for x in [controle.get("action"), *(controle.get("actions") or {}).values()] for a in _liste(x)]


def _ssh(hote, mot):
    """Envoie un mot à la commande imposée de `hote` ; renvoie sa réponse (ValueError si refus ou erreur)."""
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", hote, mot],
                           capture_output=True, timeout=60, creationflags=_SANS_FENETRE)
    except (OSError, subprocess.SubprocessError) as e:
        raise ValueError(f"{hote} : {e}") from e
    if r.returncode != 0:
        raise ValueError(f"{hote} : {r.stderr.decode('utf-8', 'replace').strip() or f'code {r.returncode}'}")
    return r.stdout.decode("utf-8", "replace").strip()


class Actions:
    def __init__(self, moteur, plateforme=None):
        self.moteur = moteur
        self.plateforme = plateforme or plateformes.actuelle()
        self.autorisees = {a["tache"]: a for c in moteur.controles for a in _declarees(c)}
        self.verrou = threading.Lock()

    def lancer(self, tache):
        if tache not in self.autorisees:
            for relais in self.moteur.relais_actions:
                if (reponse := relais(tache)) is not None:
                    return reponse
            raise ValueError("action inconnue")
        a = self.autorisees[tache]
        with self.verrou:
            if tache in self.moteur.actions_en_cours:
                return {"ok": True, "deja": True}
            self.moteur.actions_en_cours[tache] = time.time()
        try:
            if a.get("hote"):
                reponse = _ssh(a["hote"], "lancer")
                if reponse not in ("lance", "deja"):
                    raise ValueError(f"réponse inattendue : {reponse[:100]}")
            else:
                self.plateforme.lancer_tache(tache)
        except Exception as e:
            self.moteur.actions_en_cours.pop(tache, None)
            self.moteur.flux.signaler("etat")
            raise ValueError(f"lancement impossible : {e}") from e
        log.info("Action lancée depuis la page : « %s »%s", tache, f" sur {a['hote']}" if a.get("hote") else "")
        threading.Thread(target=self._suivre, args=(tache, a), daemon=True, name="action").start()
        self.moteur.reveil.set()
        self.moteur.flux.signaler("etat")
        return {"ok": True}

    def _suivre(self, tache, a):
        debut = time.time()
        time.sleep(5)  # la tâche passe à « Running » après un court délai
        fin = "suivi abandonné"
        while time.time() - debut < DUREE_MAX:
            try:
                if a.get("hote"):
                    if _ssh(a["hote"], "en_cours") != "oui":
                        fin = "terminée"
                        break
                    time.sleep(30)
                    continue
                info = self.plateforme.etat_tache(tache)
            except Exception as e:
                log.warning("Suivi de l'action « %s » : %s", tache, e)
                break
            if info.get("etat") != "Running":
                fin = f"terminée (code {info.get('resultat')})"
                break
            time.sleep(10)
        self.moteur.actions_en_cours.pop(tache, None)
        self.moteur.flux.signaler("etat")
        log.info("Action « %s » : %s", tache, fin)
        self.moteur.relancer(lambda c: any(x["tache"] == tache for x in _declarees(c)))
