"""Alertes par e-mail (section [alertes] de la configuration), surtout pour le service du serveur.

Un e-mail quand une pastille passe dans un des `etats` (défaut : critique), et, si `retour = true`,
quand elle en sort (vert, ou orange en chemin vers le vert). Un e-mail retardé (serveur SMTP
injoignable) dit l'heure de chaque changement, et une panne déjà terminée y tient sur une ligne. Les changements survenus pendant `delai_s` secondes partent dans un même
e-mail. Une seule fois par changement, jamais en boucle : une pastille qui reste rouge ne renvoie rien.
La première mesure d'une pastille (ancien état inconnu du moteur) n'alerte pas.

Par contrôle : `alerter = [états]` remplace `etats` (ex. ["attention", "critique"] pour qu'une pastille orange
prévienne aussi), `retour = false` coupe l'e-mail de retour à la normale.

Paramètres : smtp, port (465, SSL), utilisateur, expediteur, destinataires, mot_de_passe (nom du secret,
défaut SMTP_MOT_DE_PASSE, voir jetons.py), adresse (lien vers le tableau de bord, dans l'e-mail),
E-mail impossible à envoyer (Internet coupé, hébergeur injoignable…) : nouvel essai toutes les 2 minutes,
jusqu'à ce que l'envoi refonctionne, même après un redémarrage du service (file gardée dans
alertes-attente.json) ; alors un seul e-mail, avec l'heure de chaque changement. Une fois le serveur SMTP
de nouveau joignable, 90 s d'attente encore : une coupure d'Internet tient ainsi dans un seul e-mail,
« coupé du … au … (durée) ».
"""
import logging
import smtplib
import socket
import json
import threading
from datetime import datetime
from email.message import EmailMessage

from . import jetons

log = logging.getLogger(__name__)
PASTILLE = {"ok": "🟢", "inconnu": "⚪", "attention": "🟠", "critique": "🔴"}


def _regrouper(entrees):
    """Changements semblables d'un même groupe, réunis : une panne commune à 17 sites tient en une ligne."""
    groupes = {}
    for x in entrees:
        cle = {"alerte": lambda: (x["etat"], x["valeur"]), "passager": lambda: (x["valeur_panne"],), "retour": tuple}[x["sens"]]()
        groupes.setdefault((x["sens"], x["groupe"], *cle), []).append(x)
    return list(groupes.values())


def _detail_commun(semblables):
    """Le détail s'il est le même pour tous, une fois retiré le nom en tête (« site.fr : la box répond à sa place »)."""
    details = {(x["detail"] or "").split(" : ", 1)[-1].strip() for x in semblables}
    return details.pop() if len(details) == 1 else ""


def _duree(debut, fin):
    minutes = round((fin - debut).total_seconds() / 60)
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d}"


def _lignes_groupe(semblables, heure, retard):
    x, nombre, noms = semblables[0], len(semblables), "    " + ", ".join(s["titre"] for s in semblables)
    if x["sens"] == "passager":
        debut, fin = min(s["debut"] for s in semblables), max(s["t"] for s in semblables)
        return [f"🔴→🟢 {x['groupe']} : {x['valeur_panne']} du {heure(debut)} au {heure(fin)} ({_duree(debut, fin)}), "
                f"{nombre} éléments rétablis", noms]
    quand = f" [{heure(min(s['t'] for s in semblables))}]" if retard else ""
    if x["sens"] == "retour":
        return [f"🟢 {x['groupe']} : {nombre} éléments rétablis{quand}", noms]
    lignes = [f"{PASTILLE[x['etat']]} {x['groupe']} : {x['valeur']}, {nombre} éléments{quand}", noms]
    commun = _detail_commun(semblables)
    return lignes + (["    " + commun] if commun else [])


class Alertes:
    def __init__(self, conf, moteur):
        self.conf, self.moteur = conf, moteur
        self.etats = set(conf.get("etats", ["critique"]))
        self.attente, self.verrou, self.minuterie = [], threading.Lock(), None
        # E-mails restés en attente avant un redémarrage : repris, et un essai dans 2 minutes.
        self.fichier = moteur.dossier / "alertes-attente.json"
        try:
            self.attente = [dict(x, t=datetime.fromisoformat(x["t"])) for x in json.loads(self.fichier.read_text(encoding="utf-8"))]
        except (OSError, ValueError, KeyError):
            self.attente = []
        self.echec = bool(self.attente)
        if self.attente:
            self.minuterie = threading.Timer(120, self.envoyer)
            self.minuterie.daemon = True
            self.minuterie.start()

    def _garder(self):
        """Écrit la file d'attente (à appeler sous self.verrou) ; vide : fichier supprimé."""
        try:
            if self.attente:
                self.fichier.write_text(json.dumps([dict(x, t=x["t"].isoformat()) for x in self.attente],
                                                   ensure_ascii=False), encoding="utf-8")
            else:
                self.fichier.unlink(missing_ok=True)
        except OSError as e:
            log.warning("File d'attente des alertes non enregistrée : %s", e)

    def ecouteur(self, cle, ancien, e):
        if ancien is None or not self.moteur.alerte(e):
            return
        c = self.moteur.controles[e["source"]]
        # Un contrôle peut prévenir à d'autres états (`alerter = ["attention", "critique"]` : une veille à traiter)
        etats = set(c.get("alerter", self.etats))
        if e["etat"] in etats and ancien not in etats:
            sens = "alerte"
        elif ancien in etats and e["etat"] not in etats and e["etat"] != "inconnu" \
                and c.get("retour", self.conf.get("retour", True)):
            sens = "retour"
        else:
            return
        with self.verrou:
            self.attente.append({"sens": sens, "cle": cle, "t": datetime.now(),
                                 "groupe": e.get("groupe") or c.get("groupe", "Divers"),
                                 "titre": e["titre"], "etat": e["etat"], "valeur": e["valeur"],
                                 "detail": e.get("detail", "")})
            self._garder()
            if not self.minuterie:
                self.minuterie = threading.Timer(self.conf.get("delai_s", 120), self.envoyer)
                self.minuterie.daemon = True
                self.minuterie.start()

    def _reporter(self, lot, delai):
        """Remet le lot en file, avec ce qui s'y est ajouté entre-temps, et un essai dans `delai` s."""
        with self.verrou:
            self.attente = lot + self.attente
            self._garder()
            if not self.minuterie:
                self.minuterie = threading.Timer(delai, self.envoyer)
                self.minuterie.daemon = True
                self.minuterie.start()

    def envoyer(self):
        with self.verrou:
            lot, self.attente, self.minuterie = self.attente, [], None
        if not lot:
            return
        # Envoi précédent impossible (Internet coupé) et serveur SMTP de nouveau joignable : encore 90 s
        # d'attente, le temps que la pastille Internet repasse au vert (mesurée chaque minute). L'e-mail
        # dit alors en une ligne l'heure de la coupure et celle du retour, au lieu de deux e-mails.
        if self.echec:
            try:
                socket.create_connection((self.conf["smtp"], self.conf.get("port", 465)), timeout=10).close()
            except OSError:
                return self._reporter(lot, 120)
            self.echec = False
            return self._reporter(lot, 90)
        # Une pastille passée au rouge puis revenue avant l'envoi (e-mail retardé) : une seule ligne,
        # « panne passagère de … à … ».
        par_cle = {}
        for x in lot:
            par_cle.setdefault(x["cle"], []).append(x)
        entrees = []
        for suite in par_cle.values():
            debut, fin = suite[0], suite[-1]
            if debut["sens"] == "alerte" and fin["sens"] == "retour":
                entrees.append(dict(fin, sens="passager", debut=debut["t"], valeur_panne=debut["valeur"]))
            else:
                entrees.extend(suite)
        retard = (datetime.now() - min(x["t"] for x in lot)).total_seconds() > 900
        heure = lambda t: t.strftime("%d/%m %H:%M")
        alertes = [x for x in entrees if x["sens"] == "alerte"]
        if alertes:
            premier = next(g for g in _regrouper(entrees) if g[0]["sens"] == "alerte")
            quoi = premier[0]["titre"] if len(premier) == 1 else f"{len(premier)} éléments"
            sujet = f"{PASTILLE[premier[0]['etat']]} {premier[0]['groupe']} : {quoi} — {premier[0]['valeur']}"
            if len(_regrouper(entrees)) > 1:
                sujet += f" (+{len(_regrouper(entrees)) - 1})"
        elif len(entrees) == 1 and entrees[0]["sens"] == "passager":
            x = entrees[0]
            sujet = f"🟢 {x['titre']} rétabli : {x['valeur_panne']} du {heure(x['debut'])} au {x['t']:%H:%M}"
        elif any(x["sens"] == "passager" for x in entrees):
            sujet = f"🟢 Panne passagère, rétablie : {', '.join(x['titre'] for x in entrees[:3])}" + ("…" if len(entrees) > 3 else "")
        else:
            sujet = f"🟢 Rétabli : {', '.join(x['titre'] for x in entrees[:3])}" + ("…" if len(entrees) > 3 else "")
        lignes = []
        if retard:
            lignes += ["E-mail retardé : le serveur d'envoi était injoignable. Heure de chaque changement entre crochets.", ""]
        for semblables in _regrouper(entrees):
            if len(semblables) > 1:
                lignes += _lignes_groupe(semblables, heure, retard)
                continue
            x = semblables[0]
            quand = f" [{heure(x['t'])}]" if retard else ""
            if x["sens"] == "passager":
                minutes = round((x["t"] - x["debut"]).total_seconds() / 60)
                duree = f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d}"
                lignes.append(f"🔴→{PASTILLE[x['etat']]} {x['groupe']} / {x['titre']} : {x['valeur_panne']} du "
                              f"{heure(x['debut'])} au {heure(x['t'])} ({duree}), rétabli ({x['valeur']})")
                continue
            lignes.append(f"{PASTILLE[x['etat']]} {x['groupe']} / {x['titre']} : {x['valeur']}"
                          + (" (rétabli)" if x["sens"] == "retour" else "") + quand)
            if x["detail"] and x["sens"] == "alerte":
                lignes += ["    " + l for l in x["detail"].splitlines()[:15]]
        lignes += ["", f"État global : {self.moteur.etat()['global']}."]
        if self.conf.get("adresse"):
            lignes.append(f"Tableau de bord : {self.conf['adresse']}")
        lignes.append(f"— service de supervision sur {socket.gethostname()}")
        try:
            self._smtp(f"[Supervision] {sujet}", "\n".join(lignes))
            log.info("Alerte envoyée : %s", sujet)
            with self.verrou:
                self._garder()
        except (OSError, smtplib.SMTPException) as e:
            # Nouvel essai dans 2 minutes, avec ce qui se sera ajouté entre-temps.
            log.error("Envoi de l'alerte impossible (%s) : %s", e, sujet)
            self.echec = True
            self._reporter(lot, 120)

    def _smtp(self, sujet, texte):
        c = self.conf
        mot_de_passe = jetons.lire(c.get("mot_de_passe", "SMTP_MOT_DE_PASSE"), c)
        if not mot_de_passe:
            raise OSError(f"secret {c.get('mot_de_passe', 'SMTP_MOT_DE_PASSE')} introuvable")
        m = EmailMessage()
        m["Subject"], m["From"], m["To"] = sujet, c.get("expediteur", c["utilisateur"]), ", ".join(c["destinataires"])
        m.set_content(texte)
        with smtplib.SMTP_SSL(c["smtp"], c.get("port", 465), timeout=20) as s:
            s.login(c["utilisateur"], mot_de_passe)
            s.send_message(m)

    def tester(self):
        """Envoi immédiat d'un e-mail d'essai (python -m statusdots --tester-alerte)."""
        self._smtp("[Supervision] E-mail d'essai", f"Les alertes du service sur {socket.gethostname()} arrivent bien.")
