"""Hôte Proxmox par son API, avec un jeton en lecture seule (rôle PVEAuditor).

Paramètres :
  url                    https://adresse-du-noeud:8006
  noeud                  nom du nœud (ex. pve)
  jeton                  nom du secret « utilisateur@royaume!id=valeur » (défaut PROXMOX_JETON), voir jetons.py
  empreinte              SHA-256 du certificat (facultatif, voir reseau.py)
  stockage_pct           [orange, rouge] en % rempli (défaut [80, 90]) ; aussi pour les disques des conteneurs
  thin_pct               [orange, rouge] pour LVM-thin, données et métadonnées (défaut [80, 90])
  usure_pct, temp_c      seuils des disques (défaut [80, 95] et [55, 65])
  disques_ignores        chemins (/dev/sdc) dont la santé n'est pas lisible (certains boîtiers USB)
  sauvegardes            {orange_j, rouge_j, groupe} : âge de la dernière sauvegarde vzdump de chaque
                         invité prévu par une tâche de sauvegarde (défaut 8 et 15 jours, groupe « Sauvegardes »)
  groupe_invites         groupe des invités (une rangée par invité : État, Sauvegarde)
  disques_contenu        stockages « dir » par disque, que l'API ne relie pas à leur disque
                         (ex. { "/dev/sdd" = ["USB-Backup"] }) ; les stockages LVM sont reliés seuls
  maj_orange_j           mises à jour disponibles depuis plus de N jours → orange (défaut 14) ; il faut
                         Sys.Modify sur /nodes (pas dans PVEAuditor) : sinon, pastille absente

Un invité dont « démarrage au boot » (onboot) est coché doit tourner : arrêté → rouge.
"""
import json
import re
import time
import urllib.parse

from statusdots.model import Unavailable, Result, since, gauge, by_thresholds
from datetime import datetime, timezone
from statusdots.network import json_api



def _gb(bytes):
    return f"{bytes / 1e9:,.0f} Go".replace(",", " ")


def _pct(uses, total):
    return 100 * uses / total if total else 0


class _Api:
    def __init__(self, p, secrets):
        token = secrets.read(p.get("token", "PROXMOX_JETON"), p)
        if not token:
            raise Unavailable(f"secret {p.get('token', 'PROXMOX_JETON')} introuvable")
        self.base = p["url"].rstrip("/") + "/api2/json"
        self.headers = {"Authorization": f"PVEAPIToken={token}"}
        self.fingerprint = p.get("fingerprint")

    def __call__(self, path, **params):
        url = self.base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        return json_api(url, self.headers, fingerprint=self.fingerprint, timeout=30)["data"]


def check(p, ctx):
    api, n = _Api(p, ctx.secrets), p["node"]
    res = []
    res.append(_host(n, api(f"/nodes/{n}/status")))
    storages = api(f"/nodes/{n}/storage")
    res += _storages(n, storages, p.get("storage_pct", [80, 90]))
    res += _thin(n, api(f"/nodes/{n}/disks/lvmthin"), p.get("thin_pct", [80, 90]))
    guests = ([dict(i, kind="lxc") for i in api(f"/nodes/{n}/lxc")]
               + [dict(i, kind="qemu") for i in api(f"/nodes/{n}/qemu")])
    for i in guests:
        conf = api(f"/nodes/{n}/{i['kind']}/{i['vmid']}/config")
        i["onboot"], i["volumes"] = int(conf.get("onboot", 0)), _volumes(conf)
    res += _guests(n, guests, p.get("storage_pct", [80, 90]))
    res += _drives(n, api, p, _contentList(n, api, p, storages, guests))
    try:  # la liste des mises à jour demande Sys.Modify, que PVEAuditor n'a pas : sans elle, pas de pastille
        res.append(_updates(n, api(f"/nodes/{n}/apt/update"), p.get("update_orange_d", 14), ctx.folder))
    except Unavailable as e:
        if "HTTP 403" not in str(e):
            raise
    res += _backups(n, api, storages, guests, p.get("backups", {}))
    # Invités : une rangée par invité (colonnes État et Sauvegarde), dans le groupe groupe_invites.
    names = {str(i["vmid"]): f"{i['vmid']} {i.get('name', '')}".strip() for i in guests}
    for r in res:
        kind, _, vmid = r.key.removeprefix(f"proxmox/{n}/").partition("/")
        if kind in ("guest", "vzdump") and vmid in names:
            r.row, r.column = names[vmid], "État" if kind == "guest" else "Sauvegarde"
            r.group = p.get("guests_group", r.group)
    return res


def _host(n, s):
    mem, swap, cpus = s["memory"], s["swap"], s["cpuinfo"]["cpus"]
    load = [float(x) for x in s["loadavg"]]
    p_mem, p_swap = _pct(mem["used"], mem["total"]), _pct(swap["used"], swap["total"])
    state = "critical" if load[2] > 2 * cpus else "warning" if p_swap > 50 or p_mem > 90 or load[2] > cpus else "ok"
    days = s["uptime"] // 86400
    return Result(
        f"proxmox/{n}/host", f"Hôte {n}", state,
        f"RAM {p_mem:.0f} %, charge {load[2]:.1f} / {cpus} cœurs",
        f"RAM : {_gb(mem['used'])} / {_gb(mem['total'])} ; swap : {p_swap:.0f} % ; charge (1, 5, 15 min) : "
        f"{', '.join(s['loadavg'])} pour {cpus} cœurs ; allumé depuis {days} j ; {s.get('pveversion', '')}.",
        {"ram_pct": p_mem, "swap_pct": p_swap, "load15": load[2], "cpus": cpus,
         "gauges": [gauge("RAM", p_mem, mem["total"], [90, 101]),
                    gauge("Charge", 100 * load[2] / cpus, thresholds=[100, 200],
                          text=f"{load[2]:.1f} / {cpus} cœurs".replace(".", ","))]},
        block="Hôte", icon="server")


def _storages(n, storages, thresholds):
    res = []
    for s in sorted(storages, key=lambda s: s["storage"]):
        key, name = f"proxmox/{n}/storage/{s['storage']}", s["storage"]
        if not s.get("enabled", 1):
            continue
        if not s.get("active"):
            res.append(Result(key, name, "critical", "inactif (disque absent ou non monté ?)",
                                f"Type {s.get('type')} ; contenu {s.get('content')}.", block="Stockages", icon="storage"))
            continue
        pct = _pct(s.get("used", 0), s.get("total", 0))
        if s.get("type") == "lvm":  # LVM classique : « used » = place attribuée aux disques, rien à surveiller
            continue
        res.append(Result(key, name, by_thresholds(pct, *thresholds), f"{pct:.0f} % rempli",
                            f"{_gb(s.get('used', 0))} / {_gb(s.get('total', 0))} ; type {s.get('type')} ; "
                            f"contenu {s.get('content')} ; seuils {thresholds[0]} % / {thresholds[1]} %.",
                            {"pct": pct, "gauges": [gauge("", pct, s.get("total"), thresholds)]},
                            block="Stockages", icon="storage"))
    return res


def _thin(n, volumes, thresholds):
    res = []
    for v in volumes:
        data = _pct(v.get("used", 0), v.get("lv_size", 0))
        meta = _pct(v.get("metadata_used", 0), v.get("metadata_size", 0))
        state = max(by_thresholds(data, *thresholds), by_thresholds(meta, *thresholds),
                   key=("ok", "warning", "critical").index)
        res.append(Result(
            f"proxmox/{n}/thin/{v.get('vg')}/{v['lv']}", f"LVM-thin {v.get('vg')}/{v['lv']}", state,
            f"données {data:.0f} %, métadonnées {meta:.0f} %",
            f"Données : {_gb(v.get('used', 0))} / {_gb(v.get('lv_size', 0))}. Métadonnées : {meta:.1f} % "
            "(pleines, elles figent tous les conteneurs du volume). "
            f"Seuils {thresholds[0]} % / {thresholds[1]} %.",
            {"data_pct": data, "meta_pct": meta,
             "gauges": [gauge("Données", data, v.get("lv_size"), thresholds),
                        gauge("Métadonnées", meta, v.get("metadata_size"), thresholds)]},
            block="Stockages", icon="storage"))
    return res


def _guests(n, guests, thresholds):
    res = []
    for i in sorted(guests, key=lambda i: i["vmid"]):
        name = f"{i['vmid']} {i.get('name', '')}".strip()
        key = f"proxmox/{n}/guest/{i['vmid']}"
        if i["status"] != "running":
            state = "critical" if i["onboot"] else "ok"
            res.append(Result(key, name, state, "arrêté" + (" (démarrage au boot coché)" if i["onboot"] else ""),
                                f"{'Conteneur' if i['kind'] == 'lxc' else 'Machine virtuelle'} {name} : {i['status']}.",
                                icon="ct" if i["kind"] == "lxc" else "vm"))
            continue
        p_mem = _pct(i.get("mem", 0), i.get("maxmem", 0))
        p_drive = _pct(i.get("disk", 0), i.get("maxdisk", 0)) if i["kind"] == "lxc" else None
        state = by_thresholds(p_drive or 0, *thresholds)
        if p_mem > 90 and state == "ok":
            state = "warning"
        value = f"RAM {p_mem:.0f} %" + (f", disque {p_drive:.0f} %" if p_drive is not None else "")
        res.append(Result(key, name, state, value,
                            f"En marche depuis {i.get('uptime', 0) // 86400} j ; RAM {_gb(i.get('mem', 0))} / "
                            f"{_gb(i.get('maxmem', 0))}" + (f" ; disque racine {_gb(i.get('disk', 0))} / "
                                                         f"{_gb(i.get('maxdisk', 0))}" if p_drive is not None else "")
                            + f" ; seuils disque {thresholds[0]} % / {thresholds[1]} %.",
                            {"ram_pct": p_mem, "drive_pct": p_drive,
                             "gauges": [gauge("RAM", p_mem, i.get("maxmem"), [90, 101])]
                             + ([gauge("Disque", p_drive, i.get("maxdisk"), thresholds)] if p_drive is not None else [])},
                            icon="ct" if i["kind"] == "lxc" else "vm"))
    return res


def _attribute(attributes, *names):
    """Valeur brute (premier nombre) d'un attribut SMART, cherché par nom."""
    for a in attributes or []:
        if a.get("name") in names:
            m = re.match(r"\s*(\d+)", str(a.get("raw", "")))
            if m:
                return int(m.group(1))
    return None


def _volumes(conf):
    """(stockage, point de montage) de chaque disque d'un invité, d'après sa configuration."""
    vols = []
    for k, v in conf.items():
        v = str(v)
        if re.fullmatch(r"rootfs|mp\d+|scsi\d+|virtio\d+|sata\d+|ide\d+|efidisk\d+|tpmstate\d+", k) \
                and "media=cdrom" not in v and ":" in v.split(",")[0]:
            mp = re.search(r"(?:^|,)mp=([^,]+)", v)
            vols.append((v.split(":")[0], mp.group(1) if mp else ""))
    return vols


def _contentList(n, api, p, storages, guests):
    """Pour chaque disque physique : ce qu'il contient (système, stockages, invités) et son remplissage
    (réel pour un stockage « dir », sinon place attribuée par LVM, en gris)."""
    config = {s["storage"]: s for s in api("/storage")}
    states = {s["storage"]: s for s in storages}
    by_storage = {}
    for i in sorted(guests, key=lambda i: i["vmid"]):
        for st, mp in i.get("volumes", []):
            label = f"{'CT' if i['kind'] == 'lxc' else 'VM'}{i['vmid']} {i.get('name', '')}".strip()
            label += f" ({mp})" if mp else ""
            if label not in by_storage.setdefault(st, []):
                by_storage[st].append(label)

    def describe(st):
        c = config.get(st, {})
        if by_storage.get(st):
            return f"{st} : {', '.join(by_storage[st])}"
        return f"{st} : sauvegardes vzdump" if "backup" in str(c.get("content", "")) else st

    contentList = {}
    for vg in api(f"/nodes/{n}/disks/lvm").get("children", []):
        linked = [s for s, c in config.items() if c.get("vgname") == vg["name"]]
        for pv in vg.get("children", []):
            drive = re.sub(r"(?<=\d)p\d+$|(?<=[a-z])\d+$", "", pv["name"])  # /dev/sda3 → /dev/sda
            c = contentList.setdefault(drive, {"rows": [], "assigned": 0, "size": 0, "gauge": None})
            c["assigned"] += pv["size"] - pv["free"]
            c["size"] += pv["size"]
            if vg["name"] == "pve":
                c["rows"].insert(0, "Système Proxmox")
            c["rows"] += [describe(s) for s in linked]
    for drive, names in p.get("disks_content", {}).items():
        c = contentList.setdefault(drive, {"rows": [], "assigned": 0, "size": 0, "gauge": None})
        for st in names:
            c["rows"].append(describe(st))
            e = states.get(st)
            if e and e.get("total"):
                c["gauge"] = gauge("", _pct(e.get("used", 0), e["total"]), e["total"], p.get("storage_pct", [80, 90]))
    for c in contentList.values():
        if not c["gauge"] and c["size"]:
            pct = 100 * c["assigned"] / c["size"]
            c["gauge"] = gauge("", pct, c["size"], neutral=True, text=f"{pct:.0f} % attribué")
    return contentList


def _drives(n, api, p, contentList=None):
    wear_s, temp_s = p.get("wear_pct", [80, 95]), p.get("temp_c", [55, 65])
    ignored = set(p.get("ignored_disks", []))
    res = []
    for d in api(f"/nodes/{n}/disks/list"):
        path = d["devpath"]
        if path in ignored:
            continue
        name = f"{path.removeprefix('/dev/')} · {d.get('model', '?')}"
        content = (contentList or {}).get(path, {})
        styling = {"content": " · ".join(content.get("rows", [])), "with_value": True,
                     "gauges": [content["gauge"]] if content.get("gauge") else []}
        key = f"proxmox/{n}/drive/{d.get('serial') or path}"
        health = str(d.get("health", "UNKNOWN")).upper()
        if health in ("UNKNOWN", ""):
            res.append(Result(key, name, "unknown", "santé SMART non lisible",
                                "Proxmox ne lit pas le SMART de ce disque (boîtier USB ?). L'ajouter à "
                                "disques_ignores dans la configuration si c'est normal.", styling,
                                block="Disques physiques", icon="drive"))
            continue
        try:
            smart = api(f"/nodes/{n}/disks/smart", disk=path)
        except Unavailable:
            smart = {}
        attributes = smart.get("attributes") or []
        temp = _attribute(attributes, "Temperature_Celsius", "Airflow_Temperature_Cel", "Temperature")
        if temp is None:
            m = re.search(r"Temperature:\s+(\d+)", smart.get("text") or "")  # NVMe : sortie texte
            temp = int(m.group(1)) if m else None
        reallocated = _attribute(attributes, "Reallocated_Sector_Ct") or 0
        waiting = _attribute(attributes, "Current_Pending_Sector") or 0
        wear = d.get("wearout")
        wear = 100 - wear if isinstance(wear, (int, float)) else None  # l'API donne la vie restante
        states = ["critical" if health not in ("PASSED", "OK") else "ok",
                 "warning" if reallocated or waiting else "ok"]
        if temp is not None:
            states.append(by_thresholds(temp, *temp_s))
        if wear is not None:
            states.append(by_thresholds(wear, *wear_s))
        state = max(states, key=("ok", "warning", "critical").index)
        chunks = [health] + ([f"{temp} °C"] if temp is not None else []) + ([f"usure {wear} %"] if wear is not None else [])
        res.append(Result(key, name, state, ", ".join(chunks),
                            f"{path}, {d.get('model')}, n° {d.get('serial')}, {_gb(d.get('size', 0))}. "
                            f"Secteurs réalloués : {reallocated} ; en attente : {waiting}. "
                            f"Seuils température {temp_s[0]} / {temp_s[1]} °C, usure {wear_s[0]} / {wear_s[1]} %.",
                            {"temp": temp, "wear": wear, "reallocated": reallocated, "waiting": waiting, **styling},
                            block="Disques physiques", icon="ssd" if d.get("type") in ("ssd", "nvme") else "drive"))
    return res


def _updates(n, packages, orange_d, folder):
    """Mises à jour disponibles ; on retient depuis quand il y en a (fichier proxmox-maj.json)."""
    file = folder / "proxmox-update.json"
    try:
        views = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        views = {}
    if packages:
        views.setdefault(n, time.time())
    else:
        views.pop(n, None)
    file.write_text(json.dumps(views), encoding="utf-8")
    key, name = f"proxmox/{n}/updates", f"Mises à jour {n}"
    if not packages:
        return Result(key, name, "ok", "à jour")
    age_d = (time.time() - views[n]) / 86400
    items = ", ".join(sorted(x["Package"] for x in packages)[:30])
    return Result(key, name, "warning" if age_d > orange_d else "ok",
                    f"{len(packages)} disponibles depuis {age_d:.0f} j",
                    f"{items}{'…' if len(packages) > 30 else ''}. Orange au-delà de {orange_d} jours. "
                    "Voir la fiche « 12 - Mise à jour globale et maintenance ».", {"count": len(packages)})


def _planned(jobs, guests):
    """vmid des invités couverts par au moins une tâche de sauvegarde active."""
    all = {i["vmid"] for i in guests}
    planned = set()
    for j in jobs:
        if not j.get("enabled", 1):
            continue
        if j.get("all"):
            excluded = {int(x) for x in str(j.get("exclude") or "").split(",") if x.strip().isdigit()}
            planned |= all - excluded
        else:
            planned |= {int(x) for x in str(j.get("vmid") or "").split(",") if x.strip().isdigit()}
    return planned


def _by_tasks(n, api, searched, num=15):
    """Dernière sauvegarde réussie de chaque vmid de `cherches`, lue dans le journal des dernières tâches vzdump."""
    found = {}
    for t in api(f"/nodes/{n}/tasks", typefilter="vzdump", limit=num, source="all"):
        if t.get("status") in (None, "running"):
            continue
        for row in api(f"/nodes/{n}/tasks/{t['upid']}/log", limit=5000):
            m = re.search(r"Finished Backup of VM (\d+)", row.get("t", ""))
            if m and int(m.group(1)) in searched and int(m.group(1)) not in found:
                found[int(m.group(1))] = {"ctime": t.get("endtime", t["starttime"]),
                                            "volid": f"tâche vzdump du {datetime.fromtimestamp(t['starttime']).strftime('%d/%m %H:%M')}"}
        if len(found) == len(searched):
            break
    return found


def _backups(n, api, storages, guests, s):
    orange, red, group = s.get("orange_d", 8), s.get("red_d", 15), s.get("group", "Sauvegardes")
    jobs = api("/cluster/backup")
    if not jobs:
        return [Result(f"proxmox/{n}/vzdump", "Sauvegardes Proxmox", "warning",
                         "aucune tâche de sauvegarde planifiée", group=group)]
    last = {}
    for st in storages:
        if st.get("active") and "backup" in str(st.get("content", "")):
            for f in api(f"/nodes/{n}/storage/{st['storage']}/content", content="backup"):
                v = f.get("vmid")
                if v is not None and f.get("ctime", 0) > last.get(v, {}).get("ctime", 0):
                    last[v] = dict(f, storage=st["storage"])
    planned = _planned(jobs, guests)
    if planned - set(last):
        for v, f in _by_tasks(n, api, planned - set(last)).items():
            last[v] = f
    names = {i["vmid"]: f"{i['vmid']} {i.get('name', '')}".strip() for i in guests}
    res = []
    for vmid in sorted(planned):
        name, key = f"Sauvegarde {names.get(vmid, vmid)}", f"proxmox/{n}/vzdump/{vmid}"
        f = last.get(vmid)
        if not f:
            res.append(Result(key, name, "critical", "aucune sauvegarde trouvée",
                                "Prévu par une tâche de sauvegarde, mais ni fichier visible ni sauvegarde réussie "
                                "dans les dernières tâches vzdump (un invité tout neuf attend la prochaine).",
                                group=group))
            continue
        date = datetime.fromtimestamp(f["ctime"], timezone.utc)
        age_d = (time.time() - f["ctime"]) / 86400
        size = f" ({_gb(f['size'])})" if f.get("size") else ""
        res.append(Result(key, name, by_thresholds(age_d, orange, red), f"dernière sauvegarde {since(date)}",
                            f"{f['volid']}{size}. Seuils {orange} / {red} jours.",
                            {"age_d": age_d}, group=group))
    # La dernière tâche vzdump a-t-elle réussi ? (une sauvegarde partielle laisse des fichiers récents)
    # Dernière tâche vzdump : toujours une pastille (verte si réussie ou en cours), pour que le retour
    # au vert d'un échec se voie et soit signalé.
    tasks = api(f"/nodes/{n}/tasks", typefilter="vzdump", limit=1, source="all")
    if tasks:
        t = tasks[0]
        status = str(t.get("status") or "running")
        date = datetime.fromtimestamp(t.get("starttime", 0)).strftime("%d/%m %H:%M")
        running = status.lower() == "running"
        state = "ok" if running or status == "OK" else "critical"
        res.append(Result(f"proxmox/{n}/vzdump/task", "Dernière tâche vzdump", state,
                            "en cours" if running else "réussie" if state == "ok" else f"en échec : {status}",
                            f"Tâche {t.get('upid')} du {date}.", group=group, block="Hôte", icon="backup"))
    return res
