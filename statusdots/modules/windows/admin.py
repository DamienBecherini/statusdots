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

from statusdots.modele import Resultat, depuis, heure_locale, maintenant, pire, selon_seuils

FICHIER = r"C:\ProgramData\supervision\admin.json"
INSTALLER = r"admin\installer-collecte-admin.ps1 (PowerShell administrateur)"

# Journal SMART/santé NVMe : (champ smartctl, ID affiché par CrystalDiskInfo, libellé)
ATTRIBUTS_NVME = [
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
ATA_SURVEILLES = {5, 187, 197, 198}


class _Collecte:
    def __init__(self, p):
        self.chemin = Path(p.get("fichier", FICHIER))
        self.age_max = p.get("age_collecte_min", 90)
        self.donnees, self.probleme, self.date = None, None, None
        try:
            self.donnees = json.loads(self.chemin.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            self.probleme = f"collecte non installée : lancer {INSTALLER}"
            return
        except (OSError, ValueError) as e:
            self.probleme = f"fichier illisible : {e}"
            return
        self.date = datetime.fromisoformat(self.donnees["collecte"].replace("Z", "+00:00"))
        if (maintenant() - self.date).total_seconds() > self.age_max * 60:
            self.probleme = (f"dernière collecte {depuis(self.date)} : tâche « Supervision - collecte admin » "
                             "arrêtée ?")

    def resultat_absent(self, cle, titre):
        return Resultat(cle, titre, "inconnu", self.probleme, f"Fichier : {self.chemin}")

    def pied(self):
        lignes = [f"Collecte du {heure_locale(self.date)} ({self.chemin})."]
        lignes += [f"Erreur de collecte : {e}" for e in self.donnees.get("erreurs", [])]
        return "\n".join(lignes)


def _to(octets):
    return f"{octets / 1e12:.1f} To".replace(".", ",") if octets >= 1e12 else f"{octets / 1e9:.0f} Go"


def _nb(n):
    return f"{n:,}".replace(",", " ")


def _disque(d, p):
    """Un résultat pour la sortie smartctl -j d'un disque."""
    modele = d.get("model_name") or d.get("model_family") or d.get("device", {}).get("name", "?")
    serie = d.get("serial_number", "")
    cle = f"smart/{serie or modele}"
    titre = f"SSD {modele}" if d.get("device", {}).get("type") == "nvme" or d.get("rotation_rate") == 0 else modele
    t_o, t_r = p.get("temp_c", [60, 70])
    u_o, u_r = p.get("usure_pct", [80, 95])

    etats, alertes = ["ok"], []
    if d.get("sante_cdi"):
        etats.append("critique" if d["sante_cdi"].startswith(("Bad", "Mauvais")) else "attention")
        alertes.append(f"CrystalDiskInfo : {d['sante_cdi']}")
    if d.get("smart_status", {}).get("passed") is False:
        etats.append("critique")
        alertes.append("le disque déclare son propre état SMART en ÉCHEC")
    temp = d.get("temperature", {}).get("current")
    if temp is not None:
        e = selon_seuils(temp, t_o, t_r)
        etats.append(e)
        if e != "ok":
            alertes.append(f"température {temp} °C (seuils {t_o} / {t_r} °C)")

    nv = d.get("nvme_smart_health_information_log")
    lignes_attr = []
    usure = None
    if nv:
        usure = nv.get("percentage_used")
        if nv.get("critical_warning"):
            etats.append("critique")
            alertes.append(f"avertissement critique NVMe (code {nv['critical_warning']})")
        if nv.get("available_spare", 100) <= nv.get("available_spare_threshold", 0):
            etats.append("critique")
            alertes.append("cellules de rechange sous le seuil")
        if nv.get("media_errors"):
            etats.append("attention")
            alertes.append(f"{nv['media_errors']} erreur(s) d'intégrité des données")
        for champ, ident, libelle in ATTRIBUTS_NVME:
            if champ in nv:
                lignes_attr.append(f" {ident:02X}  {libelle:<42} {_nb(nv[champ]):>16}")
        lus, ecrits = nv.get("data_units_read", 0) * 512000, nv.get("data_units_written", 0) * 512000
    else:
        lus = ecrits = None
        for a in d.get("ata_smart_attributes", {}).get("table", []):
            brut = a.get("raw", {}).get("value", 0)
            if a.get("when_failed"):
                etats.append("critique")
                alertes.append(f"attribut {a['id']} {a['name']} sous son seuil ({a['when_failed']})")
            elif a["id"] in ATA_SURVEILLES and brut:
                etats.append("attention")
                alertes.append(f"{a['name']} = {brut}")
            if a["id"] in (177, 231, 233) and usure is None:  # indicateurs d'usure courants des SSD SATA
                usure = 100 - a.get("value", 100)
            lignes_attr.append(f" {a['id']:02X}  {a['name']:<42} {a.get('raw', {}).get('string', brut):>16}")
    if usure is not None:
        e = selon_seuils(usure, u_o, u_r)
        etats.append(e)
        if e != "ok":
            alertes.append(f"usure {usure} % (seuils {u_o} / {u_r} %)")

    etat = pire(etats)
    sante = {"ok": "Bon", "attention": "Prudence", "critique": "Mauvais"}[etat]
    morceaux = [sante + (f", {100 - usure} %" if usure is not None else "")]
    if temp is not None:
        morceaux.append(f"{temp} °C")
    valeur = ", ".join(morceaux) + (f" : {alertes[0]}" if alertes else "")

    heures = d.get("power_on_time", {}).get("hours")
    allumages = d.get("power_cycle_count")
    version = d.get("nvme_version", {}).get("string")
    detail = [
        f"{modele} — {_to(d.get('user_capacity', {}).get('bytes', 0))}",
        " · ".join(x for x in [f"Firmware {d.get('firmware_version', '?')}", f"n° de série {serie}" if serie else "",
                               f"NVMe {version}" if version else d.get("interface_speed", {}).get("current", {}).get("string", "")] if x),
        "",
        f"État de santé   : {sante}" + (f" ({100 - usure} %)" if usure is not None else ""),
        f"Température     : {temp} °C" if temp is not None else "Température     : —",
    ]
    if lus is not None:
        detail.append(f"Lectures hôte   : {_to(lus)}      Écritures hôte : {_to(ecrits)}")
    if heures is not None:
        detail.append(f"Fonctionnement  : {_nb(heures)} h      Allumages : {_nb(allumages or 0)}")
    if alertes:
        detail += ["", "À surveiller :"] + [f" - {a}" for a in alertes]
    if lignes_attr:
        detail += ["", " ID  Attribut" + " " * 34 + "Valeur brute"] + lignes_attr
    donnees = {"temperature": temp, "usure": usure, "heures": heures,
               "erreurs": (nv or {}).get("media_errors"), "arrets_brutaux": (nv or {}).get("unsafe_shutdowns")}
    return Resultat(cle, titre, etat, valeur, "\n".join(detail), donnees)


_NVME_PAR_ID = {ident: champ for champ, ident, _ in ATTRIBUTS_NVME}


def lire_crystaldiskinfo(texte):
    """Rapport DiskInfo.txt de CrystalDiskInfo (/CopyExit) → disques au format de smartctl -j.

    Format : un bloc par disque, ouvert par « (n) Modèle » entre deux lignes de tirets, puis des
    lignes « Clé : valeur » et une table « -- S.M.A.R.T. » (NVMe : « ID Valeur_brute Nom » ;
    ATA : « ID Cur Wor Thr Valeur_brute Nom »).
    """
    lignes = texte.replace("\r", "").split("\n")
    debuts = [i for i, l in enumerate(lignes[:-1])
              if re.match(r"^\s*\(\d+\)\s+\S", l) and lignes[i + 1].startswith("----") and ":" not in l]
    disques = []
    for n, i in enumerate(debuts):
        bloc = lignes[i:debuts[n + 1] if n + 1 < len(debuts) else len(lignes)]
        cles, attrs = {}, []
        for l in bloc:
            m = re.match(r"^\s*([A-Za-z][A-Za-z .()]*?)\s+:\s+(.*)$", l)
            if m:
                cles.setdefault(m.group(1).strip(), m.group(2).strip())
            m = re.match(r"^([0-9A-F]{2})\s+(\d+)\s+(\d+)\s+(\d+)\s+([0-9A-F]{6,})\s+(.+)$", l)
            if m:
                attrs.append({"id": int(m.group(1), 16), "value": int(m.group(2)), "thresh": int(m.group(4)),
                              "raw": int(m.group(5), 16), "name": m.group(6).strip()})
                continue
            m = re.match(r"^([0-9A-F]{2})\s+([0-9A-F]{6,})\s+(.+)$", l)
            if m:
                attrs.append({"id": int(m.group(1), 16), "raw": int(m.group(2), 16), "name": m.group(3).strip()})
        nombre = lambda cle: int(m.group(1)) if (m := re.search(r"(\d+)", cles.get(cle, ""))) else None
        d = {"model_name": cles.get("Model", "?"), "serial_number": cles.get("Serial Number", ""),
             "firmware_version": cles.get("Firmware", "?"), "source": "CrystalDiskInfo"}
        taille = re.search(r"([\d.,]+)\s*GB", cles.get("Disk Size", ""))
        if taille:
            d["user_capacity"] = {"bytes": int(float(taille.group(1).replace(",", ".")) * 1e9)}
        if (t := nombre("Temperature")) is not None:
            d["temperature"] = {"current": t}
        if (h := nombre("Power On Hours")) is not None:
            d["power_on_time"] = {"hours": h}
        if (a := nombre("Power On Count")) is not None:
            d["power_cycle_count"] = a
        version = cles.get("Major Version") or cles.get("Standard", "")
        if (s := re.search(r"([\d.]+)", version)) and "NVM" in cles.get("Interface", ""):
            d["nvme_version"] = {"string": s.group(1)}
        if "NVM" in cles.get("Interface", ""):
            d["device"] = {"type": "nvme"}
            log = {_NVME_PAR_ID[a["id"]]: a["raw"] for a in attrs if a["id"] in _NVME_PAR_ID}
            if "temperature" in log:
                log["temperature"] -= 273  # valeur brute en kelvins
            d["nvme_smart_health_information_log"] = log
        elif attrs:
            d["ata_smart_attributes"] = {"table": [
                {"id": a["id"], "name": a["name"], "value": a.get("value", 100),
                 "when_failed": "now" if a.get("thresh") and a.get("value", 255) <= a["thresh"] else "",
                 "raw": {"value": a["raw"], "string": str(a["raw"])}} for a in attrs]}
        # État global de CrystalDiskInfo, dans la langue de son interface (« Good » ou « Bon »…).
        sante = cles.get("Health Status", "")
        if sante.startswith(("Caution", "Prudence", "Bad", "Mauvais")):
            d["sante_cdi"] = sante
        disques.append(d)
    return disques


def controler_smart(p, _ctx):
    c = _Collecte(p)
    if c.probleme:
        return [c.resultat_absent("smart/collecte", "SMART des disques")]
    # Les disques que smartctl a réellement lus (attributs complets), puis ceux que seul CrystalDiskInfo
    # donne (il passe les contrôleurs Intel RST/VMD, que smartctl ne sait pas lire sous Windows).
    cdi = c.donnees.get("crystaldiskinfo") or ""
    if isinstance(cdi, dict):  # anciennes collectes : Get-Content -Raw sérialisé avec ses propriétés PS
        cdi = cdi.get("value", "")
    disques = [d for d in c.donnees.get("disques", [])
               if d.get("nvme_smart_health_information_log") or d.get("ata_smart_attributes")]
    vus = {d.get("serial_number") for d in disques}
    disques += [d for d in lire_crystaldiskinfo(cdi) if d.get("serial_number") not in vus]
    if not disques:
        msgs = [m.get("string", "") for d in c.donnees.get("disques", [])
                for m in d.get("smartctl", {}).get("messages", [])]
        return [Resultat("smart/collecte", "SMART des disques", "inconnu", "aucun disque lisible",
                         "\n".join(msgs + ["", c.pied()]))]
    resultats = []
    for d in disques:
        r = _disque(d, p)
        r.detail += "\n\n" + c.pied()
        resultats.append(r)
    return resultats


def controler_bitlocker(p, _ctx):
    c = _Collecte(p)
    if c.probleme:
        return [c.resultat_absent("bitlocker", "BitLocker")]
    volumes = c.donnees.get("bitlocker")
    if volumes is None:
        return [Resultat("bitlocker", "BitLocker", "inconnu", "état illisible", c.pied())]
    if isinstance(volumes, dict):
        volumes = [volumes]
    proteges = p.get("proteges", ["C:"])
    etats, lignes, manquants = [], [], []
    for v in volumes:
        actif = v["protection"] == "On"
        lignes.append(f"{v['volume']:<4} {'protégé' if actif else 'NON protégé'} "
                      f"({v['etat']}, chiffré à {v['pourcentage']} %)")
        if v["volume"] in proteges and not actif:
            etats.append("critique")
            manquants.append(v["volume"])
    absents = [x for x in proteges if x not in {v["volume"] for v in volumes}]
    if absents:
        etats.append("inconnu")
    etat = pire(etats or ["ok"])
    valeur = (f"protection désactivée sur {', '.join(manquants)}" if manquants
              else f"{', '.join(proteges)} protégé(s)")
    detail = "\n".join(lignes) + f"\n\nVolumes qui doivent être protégés : {', '.join(proteges)}.\n" + c.pied()
    return [Resultat("bitlocker", "BitLocker", etat, valeur, detail)]


# Deux types de contrôle dans un même module : chacun a son objet « controler ».
smart = SimpleNamespace(controler=controler_smart)
bitlocker = SimpleNamespace(controler=controler_bitlocker)
