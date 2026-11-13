"""Données collectées avec des droits administrateur (admin/collecte-admin.ps1, tâche planifiée SYSTEM).

Deux types de contrôle lisent le même fichier JSON :
  smart      un résultat par disque : santé, température, usure, erreurs (comme CrystalDiskInfo)
  bitlocker  protection des volumes

Paramètres communs : fichier (défaut C:\\ProgramData\\supervision\\admin.json),
age_collecte_min (90) : au-delà, la collecte est considérée comme arrêtée.
smart : temp_c [60, 70], usure_pct [80, 95].   bitlocker : proteges ["C:"].
"""
import json
import re
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from statusdots.model import Result, since, local_time, now, worst, by_thresholds

FILE = r"C:\ProgramData\supervision\admin.json"
INSTALL = r"admin\install-collect-admin.ps1 (PowerShell administrateur)"

# Journal SMART/santé NVMe : (champ smartctl, ID affiché par CrystalDiskInfo, libellé)
ATTRIBUTES_NVME = [
    ("critical_warning", 0x01, "Avertissement critique"),
    ("temperature", 0x02, "Température composite (°C)"),
    ("available_spare", 0x03, "Cellules de rechange disponibles (%)"),
    ("available_spare_threshold", 0x04, "Seuil de cellules de rechange (%)"),
    ("percentage_used", 0x05, "Pourcentage d'usure"),
    ("data_units_read", 0x06, "Unités de données lues"),
    ("data_units_written", 0x07, "Unités de données écrites"),
    ("host_reads", 0x08, "Commandes de lecture de l'hôte"),
    ("host_writes", 0x09, "Commandes d'écriture de l'hôte"),
    ("controller_busy_time", 0x0A, "Temps occupé du contrôleur (min)"),
    ("power_cycles", 0x0B, "Cycles d'alimentation"),
    ("power_on_hours", 0x0C, "Heures de fonctionnement"),
    ("unsafe_shutdowns", 0x0D, "Arrêts brutaux"),
    ("media_errors", 0x0E, "Erreurs d'intégrité des données"),
    ("num_err_log_entries", 0x0F, "Entrées du journal d'erreurs"),
]
# Attributs ATA (SATA) qui annoncent une panne : réallouées, en attente, irrécupérables.
ATA_WATCHED = {5, 187, 197, 198}


# TRANSITION(english-v1): remove in wave 3 (admin.json written in French by a collector installed before the
# English version: until admin/install-collect-admin.ps1 is run again from an administrator PowerShell)
_V1_KEYS = {"collecte": "collect", "disques": "drives", "erreurs": "errors"}
_V1_BITLOCKER = {"etat": "state", "pourcentage": "percentage"}


def _upgrade(data):
    """admin.json with the English keys (an old French file is translated)."""
    for old, new in _V1_KEYS.items():   # TRANSITION(english-v1): remove in wave 3
        if old in data and new not in data:
            data[new] = data.pop(old)
    if isinstance(data.get("bitlocker"), list):
        data["bitlocker"] = [{_V1_BITLOCKER.get(k, k): v for k, v in b.items()} if isinstance(b, dict) else b
                             for b in data["bitlocker"]]
    return data


class _Collect:
    def __init__(self, p):
        self.path = Path(p.get("file", FILE))
        self.max_age = p.get("collect_age_min", 90)
        self.data, self.problem, self.date = None, None, None
        try:
            self.data = _upgrade(json.loads(self.path.read_text(encoding="utf-8-sig")))
        except FileNotFoundError:
            self.problem = f"collecte non installée : lancer {INSTALL}"
            return
        except (OSError, ValueError) as e:
            self.problem = f"fichier illisible : {e}"
            return
        self.date = datetime.fromisoformat(self.data["collect"].replace("Z", "+00:00"))
        if (now() - self.date).total_seconds() > self.max_age * 60:
            self.problem = (f"dernière collecte {since(self.date)} : tâche « Supervision - collecte admin » "
                             "arrêtée ?")

    def result_missing(self, key, title):
        return Result(key, title, "unknown", self.problem, f"Fichier : {self.path}")

    def footer(self):
        rows = [f"Collecte du {local_time(self.date)} ({self.path})."]
        rows += [f"Erreur de collecte : {e}" for e in self.data.get("errors", [])]
        return "\n".join(rows)


def _to(bytes):
    return f"{bytes / 1e12:.1f} To".replace(".", ",") if bytes >= 1e12 else f"{bytes / 1e9:.0f} Go"


def _num(n):
    return f"{n:,}".replace(",", " ")


def _drive(d, p):
    """Un résultat pour la sortie smartctl -j d'un disque."""
    model = d.get("model_name") or d.get("model_family") or d.get("device", {}).get("name", "?")
    series = d.get("serial_number", "")
    key = f"smart/{series or model}"
    title = f"SSD {model}" if d.get("device", {}).get("type") == "nvme" or d.get("rotation_rate") == 0 else model
    t_o, t_r = p.get("temp_c", [60, 70])
    u_o, u_r = p.get("wear_pct", [80, 95])

    states, alerts = ["ok"], []
    if d.get("cdi_health"):
        states.append("critical" if d["cdi_health"].startswith(("Bad", "Mauvais")) else "warning")
        alerts.append(f"CrystalDiskInfo : {d['cdi_health']}")
    if d.get("smart_status", {}).get("passed") is False:
        states.append("critical")
        alerts.append("le disque déclare son propre état SMART en ÉCHEC")
    temp = d.get("temperature", {}).get("current")
    if temp is not None:
        e = by_thresholds(temp, t_o, t_r)
        states.append(e)
        if e != "ok":
            alerts.append(f"température {temp} °C (seuils {t_o} / {t_r} °C)")

    nv = d.get("nvme_smart_health_information_log")
    rows_attr = []
    wear = None
    if nv:
        wear = nv.get("percentage_used")
        if nv.get("critical_warning"):
            states.append("critical")
            alerts.append(f"avertissement critique NVMe (code {nv['critical_warning']})")
        if nv.get("available_spare", 100) <= nv.get("available_spare_threshold", 0):
            states.append("critical")
            alerts.append("cellules de rechange sous le seuil")
        if nv.get("media_errors"):
            states.append("warning")
            alerts.append(f"{nv['media_errors']} erreur(s) d'intégrité des données")
        for field, ident, label in ATTRIBUTES_NVME:
            if field in nv:
                rows_attr.append(f" {ident:02X}  {label:<42} {_num(nv[field]):>16}")
        read, written = nv.get("data_units_read", 0) * 512000, nv.get("data_units_written", 0) * 512000
    else:
        read = written = None
        for a in d.get("ata_smart_attributes", {}).get("table", []):
            raw = a.get("raw", {}).get("value", 0)
            if a.get("when_failed"):
                states.append("critical")
                alerts.append(f"attribut {a['id']} {a['name']} sous son seuil ({a['when_failed']})")
            elif a["id"] in ATA_WATCHED and raw:
                states.append("warning")
                alerts.append(f"{a['name']} = {raw}")
            if a["id"] in (177, 231, 233) and wear is None:  # indicateurs d'usure courants des SSD SATA
                wear = 100 - a.get("value", 100)
            rows_attr.append(f" {a['id']:02X}  {a['name']:<42} {a.get('raw', {}).get('string', raw):>16}")
    if wear is not None:
        e = by_thresholds(wear, u_o, u_r)
        states.append(e)
        if e != "ok":
            alerts.append(f"usure {wear} % (seuils {u_o} / {u_r} %)")

    state = worst(states)
    health = {"ok": "Bon", "warning": "Prudence", "critical": "Mauvais"}[state]
    chunks = [health + (f", {100 - wear} %" if wear is not None else "")]
    if temp is not None:
        chunks.append(f"{temp} °C")
    value = ", ".join(chunks) + (f" : {alerts[0]}" if alerts else "")

    hours = d.get("power_on_time", {}).get("hours")
    powerOns = d.get("power_cycle_count")
    version = d.get("nvme_version", {}).get("string")
    detail = [
        f"{model} — {_to(d.get('user_capacity', {}).get('bytes', 0))}",
        " · ".join(x for x in [f"Firmware {d.get('firmware_version', '?')}", f"n° de série {series}" if series else "",
                               f"NVMe {version}" if version else d.get("interface_speed", {}).get("current", {}).get("string", "")] if x),
        "",
        f"État de santé   : {health}" + (f" ({100 - wear} %)" if wear is not None else ""),
        f"Température     : {temp} °C" if temp is not None else "Température     : —",
    ]
    if read is not None:
        detail.append(f"Lectures hôte   : {_to(read)}      Écritures hôte : {_to(written)}")
    if hours is not None:
        detail.append(f"Fonctionnement  : {_num(hours)} h      Allumages : {_num(powerOns or 0)}")
    if alerts:
        detail += ["", "À surveiller :"] + [f" - {a}" for a in alerts]
    if rows_attr:
        detail += ["", " ID  Attribut" + " " * 34 + "Valeur brute"] + rows_attr
    data = {"temperature": temp, "wear": wear, "hours": hours,
               "errors": (nv or {}).get("media_errors"), "unsafe_shutdowns": (nv or {}).get("unsafe_shutdowns")}
    return Result(key, title, state, value, "\n".join(detail), data)


_NVME_BY_ID = {ident: field for field, ident, _ in ATTRIBUTES_NVME}


def read_crystaldiskinfo(text):
    """Rapport DiskInfo.txt de CrystalDiskInfo (/CopyExit) → disques au format de smartctl -j.

    Format : un bloc par disque, ouvert par « (n) Modèle » entre deux lignes de tirets, puis des
    lignes « Clé : valeur » et une table « -- S.M.A.R.T. » (NVMe : « ID Valeur_brute Nom » ;
    ATA : « ID Cur Wor Thr Valeur_brute Nom »).
    """
    rows = text.replace("\r", "").split("\n")
    starts = [i for i, l in enumerate(rows[:-1])
              if re.match(r"^\s*\(\d+\)\s+\S", l) and rows[i + 1].startswith("----") and ":" not in l]
    drives = []
    for n, i in enumerate(starts):
        block = rows[i:starts[n + 1] if n + 1 < len(starts) else len(rows)]
        keys, attrs = {}, []
        for l in block:
            m = re.match(r"^\s*([A-Za-z][A-Za-z .()]*?)\s+:\s+(.*)$", l)
            if m:
                keys.setdefault(m.group(1).strip(), m.group(2).strip())
            m = re.match(r"^([0-9A-F]{2})\s+(\d+)\s+(\d+)\s+(\d+)\s+([0-9A-F]{6,})\s+(.+)$", l)
            if m:
                attrs.append({"id": int(m.group(1), 16), "value": int(m.group(2)), "thresh": int(m.group(4)),
                              "raw": int(m.group(5), 16), "name": m.group(6).strip()})
                continue
            m = re.match(r"^([0-9A-F]{2})\s+([0-9A-F]{6,})\s+(.+)$", l)
            if m:
                attrs.append({"id": int(m.group(1), 16), "raw": int(m.group(2), 16), "name": m.group(3).strip()})
        count = lambda key: int(m.group(1)) if (m := re.search(r"(\d+)", keys.get(key, ""))) else None
        d = {"model_name": keys.get("Model", "?"), "serial_number": keys.get("Serial Number", ""),
             "firmware_version": keys.get("Firmware", "?"), "source": "CrystalDiskInfo"}
        size = re.search(r"([\d.,]+)\s*GB", keys.get("Disk Size", ""))
        if size:
            d["user_capacity"] = {"bytes": int(float(size.group(1).replace(",", ".")) * 1e9)}
        if (t := count("Temperature")) is not None:
            d["temperature"] = {"current": t}
        if (h := count("Power On Hours")) is not None:
            d["power_on_time"] = {"hours": h}
        if (a := count("Power On Count")) is not None:
            d["power_cycle_count"] = a
        version = keys.get("Major Version") or keys.get("Standard", "")
        if (s := re.search(r"([\d.]+)", version)) and "NVM" in keys.get("Interface", ""):
            d["nvme_version"] = {"string": s.group(1)}
        if "NVM" in keys.get("Interface", ""):
            d["device"] = {"type": "nvme"}
            log = {_NVME_BY_ID[a["id"]]: a["raw"] for a in attrs if a["id"] in _NVME_BY_ID}
            if "temperature" in log:
                log["temperature"] -= 273  # valeur brute en kelvins
            d["nvme_smart_health_information_log"] = log
        elif attrs:
            d["ata_smart_attributes"] = {"table": [
                {"id": a["id"], "name": a["name"], "value": a.get("value", 100),
                 "when_failed": "now" if a.get("thresh") and a.get("value", 255) <= a["thresh"] else "",
                 "raw": {"value": a["raw"], "string": str(a["raw"])}} for a in attrs]}
        # État global de CrystalDiskInfo, dans la langue de son interface (« Good » ou « Bon »…).
        health = keys.get("Health Status", "")
        if health.startswith(("Caution", "Prudence", "Bad", "Mauvais")):
            d["cdi_health"] = health
        drives.append(d)
    return drives


def check_smart(p, _ctx):
    c = _Collect(p)
    if c.problem:
        return [c.result_missing("smart/collect", "SMART des disques")]
    # Les disques que smartctl a réellement lus (attributs complets), puis ceux que seul CrystalDiskInfo
    # donne (il passe les contrôleurs Intel RST/VMD, que smartctl ne sait pas lire sous Windows).
    cdi = c.data.get("crystaldiskinfo") or ""
    if isinstance(cdi, dict):  # anciennes collectes : Get-Content -Raw sérialisé avec ses propriétés PS
        cdi = cdi.get("value", "")
    drives = [d for d in c.data.get("drives", [])
               if d.get("nvme_smart_health_information_log") or d.get("ata_smart_attributes")]
    seen = {d.get("serial_number") for d in drives}
    drives += [d for d in read_crystaldiskinfo(cdi) if d.get("serial_number") not in seen]
    if not drives:
        msgs = [m.get("string", "") for d in c.data.get("drives", [])
                for m in d.get("smartctl", {}).get("messages", [])]
        return [Result("smart/collect", "SMART des disques", "unknown", "aucun disque lisible",
                         "\n".join(msgs + ["", c.footer()]))]
    results = []
    for d in drives:
        r = _drive(d, p)
        r.detail += "\n\n" + c.footer()
        results.append(r)
    return results


def check_bitlocker(p, _ctx):
    c = _Collect(p)
    if c.problem:
        return [c.result_missing("bitlocker", "BitLocker")]
    volumes = c.data.get("bitlocker")
    if volumes is None:
        return [Result("bitlocker", "BitLocker", "unknown", "état illisible", c.footer())]
    if isinstance(volumes, dict):
        volumes = [volumes]
    protected = p.get("protected", ["C:"])
    states, rows, missing = [], [], []
    for v in volumes:
        active = v["protection"] == "On"
        rows.append(f"{v['volume']:<4} {'protégé' if active else 'NON protégé'} "
                      f"({v['state']}, chiffré à {v['percentage']} %)")
        if v["volume"] in protected and not active:
            states.append("critical")
            missing.append(v["volume"])
    absents = [x for x in protected if x not in {v["volume"] for v in volumes}]
    if absents:
        states.append("unknown")
    state = worst(states or ["ok"])
    value = (f"protection désactivée sur {', '.join(missing)}" if missing
              else f"{', '.join(protected)} protégé(s)")
    detail = "\n".join(rows) + f"\n\nVolumes qui doivent être protégés : {', '.join(protected)}.\n" + c.footer()
    return [Result("bitlocker", "BitLocker", state, value, detail)]


# Deux types de contrôle dans un même module : chacun a son objet « controler ».
smart = SimpleNamespace(check=check_smart)
bitlocker = SimpleNamespace(check=check_bitlocker)
