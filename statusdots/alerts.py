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

from . import tokens

log = logging.getLogger(__name__)
DOT = {"ok": "🟢", "unknown": "⚪", "warning": "🟠", "critical": "🔴"}


def _group(entries):
    """Changements semblables d'un même groupe, réunis : une panne commune à 17 sites tient en une ligne."""
    groups = {}
    for x in entries:
        key = {"alert": lambda: (x["state"], x["value"]), "transient": lambda: (x["outage_value"],), "recovery": tuple}[x["direction"]]()
        groups.setdefault((x["direction"], x["group"], *key), []).append(x)
    return list(groups.values())


def _detail_common(similar):
    """Le détail s'il est le même pour tous, une fois retiré le nom en tête (« site.fr : la box répond à sa place »)."""
    details = {(x["detail"] or "").split(" : ", 1)[-1].strip() for x in similar}
    return details.pop() if len(details) == 1 else ""


def _duration(start, end):
    minutes = round((end - start).total_seconds() / 60)
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d}"


def _rows_group(similar, clock, late):
    x, count, names = similar[0], len(similar), "    " + ", ".join(s["title"] for s in similar)
    if x["direction"] == "transient":
        start, end = min(s["start"] for s in similar), max(s["t"] for s in similar)
        return [f"🔴→🟢 {x['group']} : {x['outage_value']} du {clock(start)} au {clock(end)} ({_duration(start, end)}), "
                f"{count} éléments rétablis", names]
    when = f" [{clock(min(s['t'] for s in similar))}]" if late else ""
    if x["direction"] == "recovery":
        return [f"🟢 {x['group']} : {count} éléments rétablis{when}", names]
    rows = [f"{DOT[x['state']]} {x['group']} : {x['value']}, {count} éléments{when}", names]
    common = _detail_common(similar)
    return rows + (["    " + common] if common else [])


class Alerts:
    def __init__(self, conf, engine):
        self.conf, self.engine = conf, engine
        self.states = set(conf.get("states", ["critical"]))
        self.waiting, self.lock, self.timer = [], threading.Lock(), None
        # E-mails restés en attente avant un redémarrage : repris, et un essai dans 2 minutes.
        self.file = engine.folder / "alerts-waiting.json"
        try:
            self.waiting = [dict(x, t=datetime.fromisoformat(x["t"])) for x in json.loads(self.file.read_text(encoding="utf-8"))]
        except (OSError, ValueError, KeyError):
            self.waiting = []
        self.failure = bool(self.waiting)
        if self.waiting:
            self.timer = threading.Timer(120, self.send)
            self.timer.daemon = True
            self.timer.start()

    def _keep(self):
        """Écrit la file d'attente (à appeler sous self.verrou) ; vide : fichier supprimé."""
        try:
            if self.waiting:
                self.file.write_text(json.dumps([dict(x, t=x["t"].isoformat()) for x in self.waiting],
                                                   ensure_ascii=False), encoding="utf-8")
            else:
                self.file.unlink(missing_ok=True)
        except OSError as e:
            log.warning("File d'attente des alertes non enregistrée : %s", e)

    def listener(self, key, old, e):
        if old is None or not self.engine.alert(e):
            return
        c = self.engine.checks[e["source"]]
        # Un contrôle peut prévenir à d'autres états (`alerter = ["attention", "critique"]` : une veille à traiter)
        states = set(c.get("alert_on", self.states))
        if e["state"] in states and old not in states:
            direction = "alert"
        elif old in states and e["state"] not in states and e["state"] != "unknown" \
                and c.get("recovery", self.conf.get("recovery", True)):
            direction = "recovery"
        else:
            return
        with self.lock:
            self.waiting.append({"direction": direction, "key": key, "t": datetime.now(),
                                 "group": e.get("group") or c.get("group", "Divers"),
                                 "title": e["title"], "state": e["state"], "value": e["value"],
                                 "detail": e.get("detail", "")})
            self._keep()
            if not self.timer:
                self.timer = threading.Timer(self.conf.get("timeout_s", 120), self.send)
                self.timer.daemon = True
                self.timer.start()

    def _snooze(self, batch, delay):
        """Remet le lot en file, avec ce qui s'y est ajouté entre-temps, et un essai dans `delai` s."""
        with self.lock:
            self.waiting = batch + self.waiting
            self._keep()
            if not self.timer:
                self.timer = threading.Timer(delay, self.send)
                self.timer.daemon = True
                self.timer.start()

    def send(self):
        with self.lock:
            batch, self.waiting, self.timer = self.waiting, [], None
        if not batch:
            return
        # Envoi précédent impossible (Internet coupé) et serveur SMTP de nouveau joignable : encore 90 s
        # d'attente, le temps que la pastille Internet repasse au vert (mesurée chaque minute). L'e-mail
        # dit alors en une ligne l'heure de la coupure et celle du retour, au lieu de deux e-mails.
        if self.failure:
            try:
                socket.create_connection((self.conf["smtp"], self.conf.get("port", 465)), timeout=10).close()
            except OSError:
                return self._snooze(batch, 120)
            self.failure = False
            return self._snooze(batch, 90)
        # Une pastille passée au rouge puis revenue avant l'envoi (e-mail retardé) : une seule ligne,
        # « panne passagère de … à … ».
        by_key = {}
        for x in batch:
            by_key.setdefault(x["key"], []).append(x)
        entries = []
        for following in by_key.values():
            start, end = following[0], following[-1]
            if start["direction"] == "alert" and end["direction"] == "recovery":
                entries.append(dict(end, direction="transient", start=start["t"], outage_value=start["value"]))
            else:
                entries.extend(following)
        late = (datetime.now() - min(x["t"] for x in batch)).total_seconds() > 900
        clock = lambda t: t.strftime("%d/%m %H:%M")
        alerts = [x for x in entries if x["direction"] == "alert"]
        if alerts:
            first = next(g for g in _group(entries) if g[0]["direction"] == "alert")
            what = first[0]["title"] if len(first) == 1 else f"{len(first)} éléments"
            topic = f"{DOT[first[0]['state']]} {first[0]['group']} : {what} — {first[0]['value']}"
            if len(_group(entries)) > 1:
                topic += f" (+{len(_group(entries)) - 1})"
        elif len(entries) == 1 and entries[0]["direction"] == "transient":
            x = entries[0]
            topic = f"🟢 {x['title']} rétabli : {x['outage_value']} du {clock(x['start'])} au {x['t']:%H:%M}"
        elif any(x["direction"] == "transient" for x in entries):
            topic = f"🟢 Panne passagère, rétablie : {', '.join(x['title'] for x in entries[:3])}" + ("…" if len(entries) > 3 else "")
        else:
            topic = f"🟢 Rétabli : {', '.join(x['title'] for x in entries[:3])}" + ("…" if len(entries) > 3 else "")
        rows = []
        if late:
            rows += ["E-mail retardé : le serveur d'envoi était injoignable. Heure de chaque changement entre crochets.", ""]
        for similar in _group(entries):
            if len(similar) > 1:
                rows += _rows_group(similar, clock, late)
                continue
            x = similar[0]
            when = f" [{clock(x['t'])}]" if late else ""
            if x["direction"] == "transient":
                minutes = round((x["t"] - x["start"]).total_seconds() / 60)
                duration = f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d}"
                rows.append(f"🔴→{DOT[x['state']]} {x['group']} / {x['title']} : {x['outage_value']} du "
                              f"{clock(x['start'])} au {clock(x['t'])} ({duration}), rétabli ({x['value']})")
                continue
            rows.append(f"{DOT[x['state']]} {x['group']} / {x['title']} : {x['value']}"
                          + (" (rétabli)" if x["direction"] == "recovery" else "") + when)
            if x["detail"] and x["direction"] == "alert":
                rows += ["    " + l for l in x["detail"].splitlines()[:15]]
        rows += ["", f"État global : {self.engine.state()['global']}."]
        if self.conf.get("address"):
            rows.append(f"Tableau de bord : {self.conf['address']}")
        rows.append(f"— service de supervision sur {socket.gethostname()}")
        try:
            self._smtp(f"[Supervision] {topic}", "\n".join(rows))
            log.info("Alerte envoyée : %s", topic)
            with self.lock:
                self._keep()
        except (OSError, smtplib.SMTPException) as e:
            # Nouvel essai dans 2 minutes, avec ce qui se sera ajouté entre-temps.
            log.error("Envoi de l'alerte impossible (%s) : %s", e, topic)
            self.failure = True
            self._snooze(batch, 120)

    def _smtp(self, topic, text):
        c = self.conf
        password = tokens.read(c.get("password", "SMTP_MOT_DE_PASSE"), c)
        if not password:
            raise OSError(f"secret {c.get('password', 'SMTP_MOT_DE_PASSE')} introuvable")
        m = EmailMessage()
        m["Subject"], m["From"], m["To"] = topic, c.get("sender", c["user"]), ", ".join(c["recipients"])
        m.set_content(text)
        with smtplib.SMTP_SSL(c["smtp"], c.get("port", 465), timeout=20) as s:
            s.login(c["user"], password)
            s.send_message(m)

    def test(self):
        """Envoi immédiat d'un e-mail d'essai (python -m statusdots --tester-alerte)."""
        self._smtp("[Supervision] E-mail d'essai", f"Les alertes du service sur {socket.gethostname()} arrivent bien.")
