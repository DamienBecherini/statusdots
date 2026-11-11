"""Services locaux (ex. tableau de bord d'une application) lancés, arrêtés et ouverts depuis la page « Nouvel onglet »
(module « Service local »).

Exception au principe « lecture seule », comme l'IA locale : seules les commandes déclarées dans la configuration
peuvent être lancées ; la page n'envoie qu'un identifiant.

    [[service_local]]
    id = "mon-service"                      # identifiant (réglage du module)
    nom = "Mon service"                     # titre affiché
    commande = ["node", "bin/mon-service.js", "serve"]   # 1er élément cherché dans le PATH
    dossier = "/chemin/vers/mon-service"    # dossier courant de la commande
    port = 4410                             # port d'écoute : sert aussi à arrêter un serveur lancé ailleurs
    url = "http://127.0.0.1:4410/"          # bouton « Ouvrir »
    sante = "http://127.0.0.1:4410/api/sante"   # répond 2xx = prêt (défaut : url)

État : « pret » si `sante` répond, « demarrage » si le processus lancé d'ici tourne sans répondre encore,
« erreur » s'il s'est arrêté tout seul avec un code d'échec (fin du journal affichée), sinon « arrete » (un code 0
est une fin normale, par exemple après inactivité). Un serveur lancé à la main dans un terminal est vu « pret » et
peut être arrêté (processus qui écoute sur `port`). Journal : <dossier des données>/service-<id>.log. Le service
n'est pas arrêté avec la supervision.

Contrat commun (santé, occupé ou non, arrêt sur inactivité) : docs/service-local.md. Un service qui ne le suit pas
encore reste « prêt » dès que `sante` répond 2xx, sans notion d'occupation.
"""
import http.client
import json
import logging
import shutil
import socket
import subprocess
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

from statusdots.adaptateurs import plateformes
from statusdots.ports import ServiceGere
from statusdots.systeme import _SANS_FENETRE

log = logging.getLogger(__name__)

# Sous Windows, une connexion vers un port local fermé n'échoue qu'au bout d'environ 2 s (le système réessaie) :
# un service arrêté faisait attendre toute la page. Un service qui écoute accepte la connexion en moins d'1 ms.
CONNEXION_S = 0.3


def ecoute(adresse: str) -> bool:
    """Quelque chose écoute-t-il sur l'hôte et le port de cette adresse ? (réponse en CONNEXION_S au plus)"""
    u = urlsplit(adresse)
    try:
        port = u.port or (443 if u.scheme == "https" else 80)
        socket.create_connection((u.hostname or "127.0.0.1", port), timeout=CONNEXION_S).close()
        return True
    except (OSError, ValueError):
        return False


class ServiceLocal:
    def __init__(self, p, dossier, plateforme=None):
        self.p = p
        self.plateforme = plateforme or plateformes.actuelle()
        self.id = p["id"]
        self.journal = Path(dossier) / f"service-{self.id}.log"
        self.processus = None
        self.message = ""

    def _sante(self):
        """Réponse de l'adresse de santé : dict ({} si ce n'est pas un objet JSON), ou None si elle ne répond pas."""
        adresse = self.p.get("sante") or self.p["url"]
        if not ecoute(adresse):
            return None
        try:
            with urllib.request.urlopen(adresse, timeout=2) as r:
                if not 200 <= r.status < 300:
                    return None
                try:
                    d = json.loads(r.read(65536))
                except ValueError:
                    return {}
                return d if isinstance(d, dict) else {}
        except (OSError, http.client.HTTPException):
            return None

    def _fin_journal(self, n=6):
        try:
            return "\n".join(self.journal.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
        except OSError:
            return ""

    def etat(self):
        lance_ici = self.processus is not None and self.processus.poll() is None
        sante = self._sante()
        if sante is not None:
            e = "demarrage" if sante.get("etat") == "chargement" else "pret"
        elif lance_ici:
            e = "demarrage"
        elif self.processus is not None and self.processus.returncode != 0:
            e = "erreur"
            self.message = f"arrêté tout seul (code {self.processus.returncode})"
        else:
            e = "arrete"  # jamais lancé d'ici, ou fin normale (code 0 : arrêt après inactivité)
        suit_le_contrat = bool(sante and sante.get("contrat"))
        return {"id": self.id, "nom": self.p.get("nom", self.id), "etat": e, "url": self.p["url"],
                "message": self.message if e == "erreur" else "",
                "journal": self._fin_journal() if e == "erreur" else "",
                "occupe": bool(sante.get("occupe")) if suit_le_contrat else None,  # None : le service ne le dit pas
                "activite": str(sante.get("activite") or "")[:120] if suit_le_contrat else "",
                "reste_travail_s": sante.get("reste_travail_s") if suit_le_contrat else None,
                "inactivite": sante.get("inactivite") if suit_le_contrat else None}

    def demarrer(self):
        if self._sante() is not None or (self.processus and self.processus.poll() is None):
            raise ValueError("le service tourne déjà")
        commande = list(self.p["commande"])
        programme = shutil.which(commande[0])
        if not programme:
            raise ValueError(f"« {commande[0]} » introuvable dans le PATH")
        self.journal.parent.mkdir(parents=True, exist_ok=True)
        with open(self.journal, "ab") as sortie:
            sortie.write(f"\n===== {time.strftime('%d/%m/%Y %H:%M:%S')} démarrage =====\n".encode())
            sortie.flush()
            self.processus = subprocess.Popen([programme, *commande[1:]], stdout=sortie, stderr=subprocess.STDOUT,
                                              stdin=subprocess.DEVNULL, cwd=self.p.get("dossier"),
                                              creationflags=_SANS_FENETRE)
        self.message = ""
        log.info("Service %s lancé (pid %d)", self.id, self.processus.pid)
        return self.etat()

    def arreter(self):
        pids = set()
        if self.processus and self.processus.poll() is None:
            pids.add(self.processus.pid)
        if self.p.get("port"):  # aussi un serveur lancé ailleurs (terminal)
            pids.update(int(e["pid"]) for e in self.plateforme.ecouteurs(self.p["port"]))
        for pid in pids:
            self.plateforme.terminer_arbre(pid)
        if self.processus:
            try:
                self.processus.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
        self.processus = None
        log.info("Service %s arrêté (pid %s)", self.id, ", ".join(map(str, sorted(pids))) or "aucun")
        return self.etat()


def etats(services) -> list[dict]:
    """États de plusieurs services, vérifiés en même temps (ordre gardé)."""
    services = list(services)
    if len(services) < 2:
        return [s.etat() for s in services]
    with ThreadPoolExecutor(max_workers=min(16, len(services))) as ex:
        return list(ex.map(lambda s: s.etat(), services))


def creer(config, dossier) -> dict[str, ServiceGere]:
    """{id: ServiceLocal} pour les sections [[service_local]] de la configuration."""
    return {p["id"]: ServiceLocal(p, dossier) for p in config.get("service_local", [])}
