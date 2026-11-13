"""E-mail alerts ([alerts] section of the configuration), mostly for the service of the server.

An e-mail when a dot enters one of the `states` (default: critical), and, when `recovery = true`, when it leaves
it (green, or orange on the way to green). A delayed e-mail (SMTP server unreachable) gives the time of each
change, and an outage already over fits on one line. The changes that happen within `timeout_s` seconds go in
the same e-mail. Once per change, never in a loop: a dot that stays red sends nothing more.
The first measurement of a dot (old state unknown to the engine) does not alert.

Per check: `alert_on = [states]` replaces `states` (for example ["warning", "critical"] so that an orange dot
also notifies), `recovery = false` turns off the back-to-normal e-mail.

Parameters: smtp, port (465, SSL), user, sender, recipients, password (name of the secret, default
SMTP_MOT_DE_PASSE, see tokens.py), address (link to the dashboard, in the e-mail).
E-mail that cannot be sent (Internet down, provider unreachable…): new attempt every 2 minutes, until sending
works again, even after a restart of the service (queue kept in alerts-waiting.json); then a single e-mail, with
the time of each change. Once the SMTP server is reachable again, 90 s more of waiting: an Internet outage thus
fits in a single e-mail, « coupé du … au … (durée) ».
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
    """Similar changes of the same group, put together: an outage shared by 17 sites fits on one line."""
    groups = {}
    for x in entries:
        key = {"alert": lambda: (x["state"], x["value"]), "transient": lambda: (x["outage_value"],), "recovery": tuple}[x["direction"]]()
        groups.setdefault((x["direction"], x["group"], *key), []).append(x)
    return list(groups.values())


def _detail_common(similar):
    """The detail when it is the same for all, once the leading name is removed (« site.fr : la box répond à sa place »)."""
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
        # E-mails still waiting before a restart: taken back, and an attempt in 2 minutes.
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
        """Writes the queue (call with self.lock held); empty: file deleted."""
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
        # A check can notify at other states (`alert_on = ["warning", "critical"]`: a watch item to handle)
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
        """Puts the batch back in the queue, with what was added meanwhile, and an attempt in `delay` s."""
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
        # Previous sending impossible (Internet down) and SMTP server reachable again: 90 s more
        # of waiting, the time for the Internet dot to turn green again (measured every minute). The e-mail
        # then gives on one line the time of the outage and of the recovery, instead of two e-mails.
        if self.failure:
            try:
                socket.create_connection((self.conf["smtp"], self.conf.get("port", 465)), timeout=10).close()
            except OSError:
                return self._snooze(batch, 120)
            self.failure = False
            return self._snooze(batch, 90)
        # A dot that turned red then came back before the sending (delayed e-mail): a single line,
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
            # New attempt in 2 minutes, with what will have been added meanwhile.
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
        """Sends a test e-mail right away (python -m statusdots --test-alert)."""
        self._smtp("[Supervision] E-mail d'essai", f"Les alertes du service sur {socket.gethostname()} arrivent bien.")
