"""Moteur : lance les contrôles à leur rythme, garde les résultats, détecte les changements d'état."""
import json
import logging
import socket
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from .actions import actions_du
from .flux import Flux
from .modele import Indisponible, age_max, effectif, pire, transitions
from .registre import Registre

log = logging.getLogger(__name__)


def _iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


class Moteur:
    def __init__(self, config, dossier, registre=None):
        self.service = config.get("service", {})
        # actif = false : contrôle prévu mais pas encore pertinent (ex. BitLocker avant Windows Pro) :
        # ni lancé ni affiché.
        self.controles = [c for c in config["controle"] if c.get("actif", True)]
        self.dossier = Path(dossier)
        self.dossier.mkdir(parents=True, exist_ok=True)
        self.fichier_etat = self.dossier / "etat.json"
        self.fichier_historique = self.dossier / "historique.jsonl"
        self.verrou = threading.Lock()
        self.reveil = threading.Event()
        self.ecouteurs = []           # fonctions (cle, ancien, nouveau, controle) appelées à chaque changement
        self.apres_mesure = []        # fonctions sans argument appelées après chaque contrôle (affichages à rafraîchir)
        self.prochain = {i: 0.0 for i in range(len(self.controles))}
        self.en_cours = set()
        self.resultats = {}           # cle → dict ; « source » = indice du contrôle dans la configuration
        self.derniers_etats = {}      # cle → état effectif, pour détecter les changements
        self.actions_en_cours = {}    # tâche planifiée lancée depuis la page → horodatage (actions.py)
        self.sur_relance_complete = []  # fonctions sans argument appelées quand tous les contrôles sont relancés
        self.flux = Flux()            # flux d'événements des pages (flux.py) : signalé après chaque mesure
        self.relais_actions = []      # fonctions(tache) pour une action déclarée ailleurs : réponse, ou None si elle n'est pas la leur
        self._charger()
        self.registre = registre or Registre(config, self)

    # --- persistance -------------------------------------------------------

    def _charger(self):
        try:
            d = json.loads(self.fichier_etat.read_text(encoding="utf-8"))
            self.resultats = d.get("resultats", {})
            self.derniers_etats = d.get("derniers_etats", {})
        except (OSError, ValueError):
            pass
        # Une configuration modifiée peut décaler les indices : on ne garde que ce qui correspond encore.
        self.resultats = {k: r for k, r in self.resultats.items()
                          if 0 <= r.get("source", -1) < len(self.controles)
                          and r.get("type") == self.controles[r["source"]]["type"]}

    def sauver_maintenant(self):
        """Écrit l'état puis cesse d'écrire : appelé juste avant un déplacement des données (le service
        redémarre ensuite sur le nouvel emplacement ; rien ne doit réapparaître dans l'ancien)."""
        with self.verrou:
            self._sauver()
            self.fige = True

    def _sauver(self):
        if getattr(self, "fige", False):
            return
        tmp = self.fichier_etat.with_suffix(".tmp")
        tmp.write_text(json.dumps({"resultats": self.resultats, "derniers_etats": self.derniers_etats},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.fichier_etat)

    # --- exécution ---------------------------------------------------------

    def relancer(self, filtre=None):
        with self.verrou:
            for i in self.prochain:
                if filtre is None or filtre(self.controles[i]):
                    self.prochain[i] = 0.0
        self.reveil.set()
        if filtre is None:
            for f in self.sur_relance_complete:
                f()

    def boucle(self, arret):
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix="controle") as pool:
            while not arret.is_set():
                now = time.time()
                with self.verrou:
                    dus = [i for i, t in self.prochain.items() if t <= now and i not in self.en_cours]
                    self.en_cours.update(dus)
                for i in dus:
                    pool.submit(self._executer, i)
                self._detecter_changements()
                self.reveil.wait(5)
                self.reveil.clear()

    def _executer(self, i):
        c = self.controles[i]
        type_ = c["type"]
        debut = time.time()
        nouveaux, note = None, None
        try:
            controle, ctx = self.registre.controle(type_)
            nouveaux = controle.controler(c, ctx)
        except Indisponible as e:
            note = str(e)
        except Exception as e:  # un contrôle cassé ne doit pas arrêter les autres
            log.exception("Contrôle %s (n° %d) en échec", type_, i)
            note = f"le contrôle a échoué : {type(e).__name__}: {e}"
        duree = time.time() - debut

        with self.verrou:
            anciens = {k: r for k, r in self.resultats.items() if r["source"] == i}
            if nouveaux is not None:
                for k in anciens:
                    del self.resultats[k]
                for rang, r in enumerate(nouveaux):
                    self.resultats[r.cle] = {**asdict(r), "source": i, "rang": rang, "type": type_,
                                             "mesure": debut, "duree": round(duree, 1)}
            elif anciens:
                # On garde les dernières valeurs connues ; elles deviendront grises en vieillissant.
                for r in anciens.values():
                    r["note"] = note
            else:
                cle = f"{type_}/{c.get('nom', i)}"
                self.resultats[cle] = {"cle": cle, "titre": c.get("titre", c.get("nom", type_)),
                                       "etat": "inconnu", "valeur": note, "detail": "", "donnees": {},
                                       "source": i, "type": type_, "mesure": debut, "duree": round(duree, 1)}
            self.prochain[i] = time.time() + c.get("intervalle", 600)
            self.en_cours.discard(i)
            self._sauver()
        self.reveil.set()
        self.flux.signaler("etat")
        for f in self.apres_mesure:
            try:
                f()
            except Exception:
                log.exception("Rafraîchissement après mesure en échec")

    # --- lecture -----------------------------------------------------------

    def _relaie(self, type_):
        """Ce type de contrôle reprend-il les pastilles d'un autre service ?"""
        try:
            return getattr(self.registre.controle(type_)[0], "RELAIE", False)
        except Indisponible:
            return False

    def _effectif(self, r, now):
        return effectif(r, age_max(self.controles[r["source"]]), now)

    def _url_fiche(self, c):
        fiche, base = c.get("fiche"), self.service.get("fiches")
        return base + urllib.parse.quote(fiche) if fiche and base else None

    def etat(self):
        now = time.time()
        with self.verrou:
            resultats = [self._effectif(r, now) for r in self.resultats.values()]
        ordre = list(self.service.get("groupes", []))
        groupes = {}
        for r in sorted(resultats, key=lambda r: (r["source"], r.get("rang", 0))):
            c = self.controles[r["source"]]
            nom = r.get("groupe") or c.get("groupe", "Divers")
            if nom not in ordre:
                ordre.append(nom)
            groupes.setdefault(nom, []).append({
                "cle": r["cle"], "titre": r["titre"], "etat": r["etat"], "valeur": r["valeur"],
                "detail": r.get("detail", ""), "note": r.get("note"), "perime": r["perime"],
                # Pastille relayée du serveur : sa propre fiche ou aucune (pas celle du contrôle qui relaie).
                "mesure": _iso(r["mesure"]), "duree": r.get("duree"),
                "fiche": r.get("fiche") or (None if self._relaie(r["type"]) else self._url_fiche(c)),
                "lien": r.get("lien") or None,
                "ligne": r.get("ligne", ""), "colonne": r.get("colonne", ""),
                "bloc": r.get("bloc") or c.get("bloc", ""), "icone": r.get("icone") or c.get("icones", {}).get(r["titre"]) or c.get("icone", ""),
                "jauges": (r.get("donnees") or {}).get("jauges"),
                "contenu": (r.get("donnees") or {}).get("contenu"),
                "avec_valeur": bool((r.get("donnees") or {}).get("avec_valeur")),
                **({"onglet": False} if c.get("onglet") is False else {}),
                **self.boutons_de(c, r),
            })
        icones = self.service.get("icones_groupes", {})
        liste = [{"nom": n, "etat": pire(x["etat"] for x in groupes[n]), "controles": groupes[n],
                  "icone": icones.get(n, "")} for n in ordre if n in groupes]
        return {"global": pire(g["etat"] for g in liste), "hote": socket.gethostname(),
                "maj": _iso(now), "groupes": liste}

    def boutons_de(self, c, r):
        """Boutons d'un résultat : « actions » (toutes celles dont la condition est remplie, dans l'ordre) et
        « action » (la première : relais vers le PC, vue schéma). Pastille relayée du serveur : son bouton, en
        cours chez lui ou relayé d'ici à l'instant."""
        liste = [{**a, "en_cours": a["tache"] in self.actions_en_cours} for a in actions_du(c, r["titre"], r)]
        if not liste and (a := (r.get("donnees") or {}).get("action_serveur")):
            liste = [{**a, "en_cours": bool(a.get("en_cours")) or a["tache"] in self.actions_en_cours}]
        return {"action": liste[0], "actions": liste} if liste else {}

    def alerte(self, r):
        """Le contrôle de ce résultat prévient-il (notification, e-mail, état envoyé au serveur) ?
        `alerte = false` dans la configuration : pastille seulement."""
        return self.controles[r["source"]].get("alerte", True)

    def resume_local(self):
        """État des contrôles propres à ce service (sans les résultats relayés d'un autre), envoyé au
        serveur avec chaque signe de vie : le serveur peut ainsi prévenir quand le PC a un problème.
        Sans les contrôles `alerte = false` (ex. la connexion du PC : coupée, elle se voit sur le PC même)."""
        now = time.time()
        with self.verrou:
            propres = [self._effectif(r, now) for r in self.resultats.values()
                       if not self._relaie(r["type"]) and self.alerte(r)]
        # detail : de quoi savoir quoi faire depuis le serveur (ex. quels dépôts git), tronqué pour le signe de vie
        problemes = [{"titre": r["titre"], "etat": r["etat"], "valeur": r["valeur"],
                      "groupe": r.get("groupe") or self.controles[r["source"]].get("groupe", "Divers"),
                      "detail": (r.get("detail") or "")[:1200]}
                     for r in propres if r["etat"] != "ok"]
        return {"global": pire(r["etat"] for r in propres), "nombre": len(propres), "problemes": problemes}

    def historique(self, cle=None, limite=50):
        try:
            lignes = self.fichier_historique.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        evts = [json.loads(l) for l in lignes if l.strip()]
        if cle:
            evts = [e for e in evts if e["cle"] == cle]
        return evts[-limite:][::-1]

    # --- changements d'état ------------------------------------------------

    def _detecter_changements(self):
        now = time.time()
        with self.verrou:
            changements = transitions({cle: self._effectif(r, now) for cle, r in self.resultats.items()}, self.derniers_etats)
            for cle, _ancien, e in changements:
                self.derniers_etats[cle] = e["etat"]
            if changements:
                self._sauver()
        if not changements or getattr(self, "fige", False):
            return
        with self.fichier_historique.open("a", encoding="utf-8") as f:
            for cle, ancien, e in changements:
                f.write(json.dumps({"t": _iso(now), "cle": cle, "titre": e["titre"], "de": ancien,
                                    "a": e["etat"], "valeur": e["valeur"]}, ensure_ascii=False) + "\n")
        for cle, ancien, e in changements:
            for f in self.ecouteurs:
                try:
                    f(cle, ancien, e)
                except Exception:
                    log.exception("Écouteur en échec")
