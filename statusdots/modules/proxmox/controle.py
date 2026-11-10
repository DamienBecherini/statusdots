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

from statusdots.modele import Indisponible, Resultat, depuis, jauge, selon_seuils
from datetime import datetime, timezone
from statusdots.reseau import json_api



def _go(octets):
    return f"{octets / 1e9:,.0f} Go".replace(",", " ")


def _pct(utilise, total):
    return 100 * utilise / total if total else 0


class _Api:
    def __init__(self, p, secrets):
        jeton = secrets.lire(p.get("jeton", "PROXMOX_JETON"), p)
        if not jeton:
            raise Indisponible(f"secret {p.get('jeton', 'PROXMOX_JETON')} introuvable")
        self.base = p["url"].rstrip("/") + "/api2/json"
        self.entetes = {"Authorization": f"PVEAPIToken={jeton}"}
        self.empreinte = p.get("empreinte")

    def __call__(self, chemin, **params):
        url = self.base + chemin + ("?" + urllib.parse.urlencode(params) if params else "")
        return json_api(url, self.entetes, empreinte=self.empreinte, timeout=30)["data"]


def controler(p, ctx):
    api, n = _Api(p, ctx.secrets), p["noeud"]
    res = []
    res.append(_hote(n, api(f"/nodes/{n}/status")))
    stockages = api(f"/nodes/{n}/storage")
    res += _stockages(n, stockages, p.get("stockage_pct", [80, 90]))
    res += _thin(n, api(f"/nodes/{n}/disks/lvmthin"), p.get("thin_pct", [80, 90]))
    invites = ([dict(i, genre="lxc") for i in api(f"/nodes/{n}/lxc")]
               + [dict(i, genre="qemu") for i in api(f"/nodes/{n}/qemu")])
    for i in invites:
        conf = api(f"/nodes/{n}/{i['genre']}/{i['vmid']}/config")
        i["onboot"], i["volumes"] = int(conf.get("onboot", 0)), _volumes(conf)
    res += _invites(n, invites, p.get("stockage_pct", [80, 90]))
    res += _disques(n, api, p, _contenus(n, api, p, stockages, invites))
    try:  # la liste des mises à jour demande Sys.Modify, que PVEAuditor n'a pas : sans elle, pas de pastille
        res.append(_mises_a_jour(n, api(f"/nodes/{n}/apt/update"), p.get("maj_orange_j", 14), ctx.dossier))
    except Indisponible as e:
        if "HTTP 403" not in str(e):
            raise
    res += _sauvegardes(n, api, stockages, invites, p.get("sauvegardes", {}))
    # Invités : une rangée par invité (colonnes État et Sauvegarde), dans le groupe groupe_invites.
    noms = {str(i["vmid"]): f"{i['vmid']} {i.get('name', '')}".strip() for i in invites}
    for r in res:
        genre, _, vmid = r.cle.removeprefix(f"proxmox/{n}/").partition("/")
        if genre in ("invite", "vzdump") and vmid in noms:
            r.ligne, r.colonne = noms[vmid], "État" if genre == "invite" else "Sauvegarde"
            r.groupe = p.get("groupe_invites", r.groupe)
    return res


def _hote(n, s):
    mem, swap, cpus = s["memory"], s["swap"], s["cpuinfo"]["cpus"]
    charge = [float(x) for x in s["loadavg"]]
    p_mem, p_swap = _pct(mem["used"], mem["total"]), _pct(swap["used"], swap["total"])
    etat = "critique" if charge[2] > 2 * cpus else "attention" if p_swap > 50 or p_mem > 90 or charge[2] > cpus else "ok"
    jours = s["uptime"] // 86400
    return Resultat(
        f"proxmox/{n}/hote", f"Hôte {n}", etat,
        f"RAM {p_mem:.0f} %, charge {charge[2]:.1f} / {cpus} cœurs",
        f"RAM : {_go(mem['used'])} / {_go(mem['total'])} ; swap : {p_swap:.0f} % ; charge (1, 5, 15 min) : "
        f"{', '.join(s['loadavg'])} pour {cpus} cœurs ; allumé depuis {jours} j ; {s.get('pveversion', '')}.",
        {"ram_pct": p_mem, "swap_pct": p_swap, "charge15": charge[2], "cpus": cpus,
         "jauges": [jauge("RAM", p_mem, mem["total"], [90, 101]),
                    jauge("Charge", 100 * charge[2] / cpus, seuils=[100, 200],
                          texte=f"{charge[2]:.1f} / {cpus} cœurs".replace(".", ","))]},
        bloc="Hôte", icone="serveur")


def _stockages(n, stockages, seuils):
    res = []
    for s in sorted(stockages, key=lambda s: s["storage"]):
        cle, nom = f"proxmox/{n}/stockage/{s['storage']}", s["storage"]
        if not s.get("enabled", 1):
            continue
        if not s.get("active"):
            res.append(Resultat(cle, nom, "critique", "inactif (disque absent ou non monté ?)",
                                f"Type {s.get('type')} ; contenu {s.get('content')}.", bloc="Stockages", icone="stockage"))
            continue
        pct = _pct(s.get("used", 0), s.get("total", 0))
        if s.get("type") == "lvm":  # LVM classique : « used » = place attribuée aux disques, rien à surveiller
            continue
        res.append(Resultat(cle, nom, selon_seuils(pct, *seuils), f"{pct:.0f} % rempli",
                            f"{_go(s.get('used', 0))} / {_go(s.get('total', 0))} ; type {s.get('type')} ; "
                            f"contenu {s.get('content')} ; seuils {seuils[0]} % / {seuils[1]} %.",
                            {"pct": pct, "jauges": [jauge("", pct, s.get("total"), seuils)]},
                            bloc="Stockages", icone="stockage"))
    return res


def _thin(n, volumes, seuils):
    res = []
    for v in volumes:
        donnees = _pct(v.get("used", 0), v.get("lv_size", 0))
        meta = _pct(v.get("metadata_used", 0), v.get("metadata_size", 0))
        etat = max(selon_seuils(donnees, *seuils), selon_seuils(meta, *seuils),
                   key=("ok", "attention", "critique").index)
        res.append(Resultat(
            f"proxmox/{n}/thin/{v.get('vg')}/{v['lv']}", f"LVM-thin {v.get('vg')}/{v['lv']}", etat,
            f"données {donnees:.0f} %, métadonnées {meta:.0f} %",
            f"Données : {_go(v.get('used', 0))} / {_go(v.get('lv_size', 0))}. Métadonnées : {meta:.1f} % "
            "(pleines, elles figent tous les conteneurs du volume). "
            f"Seuils {seuils[0]} % / {seuils[1]} %.",
            {"donnees_pct": donnees, "meta_pct": meta,
             "jauges": [jauge("Données", donnees, v.get("lv_size"), seuils),
                        jauge("Métadonnées", meta, v.get("metadata_size"), seuils)]},
            bloc="Stockages", icone="stockage"))
    return res


def _invites(n, invites, seuils):
    res = []
    for i in sorted(invites, key=lambda i: i["vmid"]):
        nom = f"{i['vmid']} {i.get('name', '')}".strip()
        cle = f"proxmox/{n}/invite/{i['vmid']}"
        if i["status"] != "running":
            etat = "critique" if i["onboot"] else "ok"
            res.append(Resultat(cle, nom, etat, "arrêté" + (" (démarrage au boot coché)" if i["onboot"] else ""),
                                f"{'Conteneur' if i['genre'] == 'lxc' else 'Machine virtuelle'} {nom} : {i['status']}.",
                                icone="ct" if i["genre"] == "lxc" else "vm"))
            continue
        p_mem = _pct(i.get("mem", 0), i.get("maxmem", 0))
        p_disque = _pct(i.get("disk", 0), i.get("maxdisk", 0)) if i["genre"] == "lxc" else None
        etat = selon_seuils(p_disque or 0, *seuils)
        if p_mem > 90 and etat == "ok":
            etat = "attention"
        valeur = f"RAM {p_mem:.0f} %" + (f", disque {p_disque:.0f} %" if p_disque is not None else "")
        res.append(Resultat(cle, nom, etat, valeur,
                            f"En marche depuis {i.get('uptime', 0) // 86400} j ; RAM {_go(i.get('mem', 0))} / "
                            f"{_go(i.get('maxmem', 0))}" + (f" ; disque racine {_go(i.get('disk', 0))} / "
                                                         f"{_go(i.get('maxdisk', 0))}" if p_disque is not None else "")
                            + f" ; seuils disque {seuils[0]} % / {seuils[1]} %.",
                            {"ram_pct": p_mem, "disque_pct": p_disque,
                             "jauges": [jauge("RAM", p_mem, i.get("maxmem"), [90, 101])]
                             + ([jauge("Disque", p_disque, i.get("maxdisk"), seuils)] if p_disque is not None else [])},
                            icone="ct" if i["genre"] == "lxc" else "vm"))
    return res


def _attribut(attributs, *noms):
    """Valeur brute (premier nombre) d'un attribut SMART, cherché par nom."""
    for a in attributs or []:
        if a.get("name") in noms:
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


def _contenus(n, api, p, stockages, invites):
    """Pour chaque disque physique : ce qu'il contient (système, stockages, invités) et son remplissage
    (réel pour un stockage « dir », sinon place attribuée par LVM, en gris)."""
    config = {s["storage"]: s for s in api("/storage")}
    etats = {s["storage"]: s for s in stockages}
    par_stockage = {}
    for i in sorted(invites, key=lambda i: i["vmid"]):
        for st, mp in i.get("volumes", []):
            libelle = f"{'CT' if i['genre'] == 'lxc' else 'VM'}{i['vmid']} {i.get('name', '')}".strip()
            libelle += f" ({mp})" if mp else ""
            if libelle not in par_stockage.setdefault(st, []):
                par_stockage[st].append(libelle)

    def decrire(st):
        c = config.get(st, {})
        if par_stockage.get(st):
            return f"{st} : {', '.join(par_stockage[st])}"
        return f"{st} : sauvegardes vzdump" if "backup" in str(c.get("content", "")) else st

    contenus = {}
    for vg in api(f"/nodes/{n}/disks/lvm").get("children", []):
        lies = [s for s, c in config.items() if c.get("vgname") == vg["name"]]
        for pv in vg.get("children", []):
            disque = re.sub(r"(?<=\d)p\d+$|(?<=[a-z])\d+$", "", pv["name"])  # /dev/sda3 → /dev/sda
            c = contenus.setdefault(disque, {"lignes": [], "attribue": 0, "taille": 0, "jauge": None})
            c["attribue"] += pv["size"] - pv["free"]
            c["taille"] += pv["size"]
            if vg["name"] == "pve":
                c["lignes"].insert(0, "Système Proxmox")
            c["lignes"] += [decrire(s) for s in lies]
    for disque, noms in p.get("disques_contenu", {}).items():
        c = contenus.setdefault(disque, {"lignes": [], "attribue": 0, "taille": 0, "jauge": None})
        for st in noms:
            c["lignes"].append(decrire(st))
            e = etats.get(st)
            if e and e.get("total"):
                c["jauge"] = jauge("", _pct(e.get("used", 0), e["total"]), e["total"], p.get("stockage_pct", [80, 90]))
    for c in contenus.values():
        if not c["jauge"] and c["taille"]:
            pct = 100 * c["attribue"] / c["taille"]
            c["jauge"] = jauge("", pct, c["taille"], neutre=True, texte=f"{pct:.0f} % attribué")
    return contenus


def _disques(n, api, p, contenus=None):
    usure_s, temp_s = p.get("usure_pct", [80, 95]), p.get("temp_c", [55, 65])
    ignores = set(p.get("disques_ignores", []))
    res = []
    for d in api(f"/nodes/{n}/disks/list"):
        chemin = d["devpath"]
        if chemin in ignores:
            continue
        nom = f"{chemin.removeprefix('/dev/')} · {d.get('model', '?')}"
        contenu = (contenus or {}).get(chemin, {})
        habillage = {"contenu": " · ".join(contenu.get("lignes", [])), "avec_valeur": True,
                     "jauges": [contenu["jauge"]] if contenu.get("jauge") else []}
        cle = f"proxmox/{n}/disque/{d.get('serial') or chemin}"
        sante = str(d.get("health", "UNKNOWN")).upper()
        if sante in ("UNKNOWN", ""):
            res.append(Resultat(cle, nom, "inconnu", "santé SMART non lisible",
                                "Proxmox ne lit pas le SMART de ce disque (boîtier USB ?). L'ajouter à "
                                "disques_ignores dans la configuration si c'est normal.", habillage,
                                bloc="Disques physiques", icone="disque"))
            continue
        try:
            smart = api(f"/nodes/{n}/disks/smart", disk=chemin)
        except Indisponible:
            smart = {}
        attributs = smart.get("attributes") or []
        temp = _attribut(attributs, "Temperature_Celsius", "Airflow_Temperature_Cel", "Temperature")
        if temp is None:
            m = re.search(r"Temperature:\s+(\d+)", smart.get("text") or "")  # NVMe : sortie texte
            temp = int(m.group(1)) if m else None
        realloues = _attribut(attributs, "Reallocated_Sector_Ct") or 0
        attente = _attribut(attributs, "Current_Pending_Sector") or 0
        usure = d.get("wearout")
        usure = 100 - usure if isinstance(usure, (int, float)) else None  # l'API donne la vie restante
        etats = ["critique" if sante not in ("PASSED", "OK") else "ok",
                 "attention" if realloues or attente else "ok"]
        if temp is not None:
            etats.append(selon_seuils(temp, *temp_s))
        if usure is not None:
            etats.append(selon_seuils(usure, *usure_s))
        etat = max(etats, key=("ok", "attention", "critique").index)
        morceaux = [sante] + ([f"{temp} °C"] if temp is not None else []) + ([f"usure {usure} %"] if usure is not None else [])
        res.append(Resultat(cle, nom, etat, ", ".join(morceaux),
                            f"{chemin}, {d.get('model')}, n° {d.get('serial')}, {_go(d.get('size', 0))}. "
                            f"Secteurs réalloués : {realloues} ; en attente : {attente}. "
                            f"Seuils température {temp_s[0]} / {temp_s[1]} °C, usure {usure_s[0]} / {usure_s[1]} %.",
                            {"temp": temp, "usure": usure, "realloues": realloues, "attente": attente, **habillage},
                            bloc="Disques physiques", icone="ssd" if d.get("type") in ("ssd", "nvme") else "disque"))
    return res


def _mises_a_jour(n, paquets, orange_j, dossier):
    """Mises à jour disponibles ; on retient depuis quand il y en a (fichier proxmox-maj.json)."""
    fichier = dossier / "proxmox-maj.json"
    try:
        vues = json.loads(fichier.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        vues = {}
    if paquets:
        vues.setdefault(n, time.time())
    else:
        vues.pop(n, None)
    fichier.write_text(json.dumps(vues), encoding="utf-8")
    cle, nom = f"proxmox/{n}/maj", f"Mises à jour {n}"
    if not paquets:
        return Resultat(cle, nom, "ok", "à jour")
    age_j = (time.time() - vues[n]) / 86400
    liste = ", ".join(sorted(x["Package"] for x in paquets)[:30])
    return Resultat(cle, nom, "attention" if age_j > orange_j else "ok",
                    f"{len(paquets)} disponibles depuis {age_j:.0f} j",
                    f"{liste}{'…' if len(paquets) > 30 else ''}. Orange au-delà de {orange_j} jours. "
                    "Voir la fiche « 12 - Mise à jour globale et maintenance ».", {"nombre": len(paquets)})


def _prevus(jobs, invites):
    """vmid des invités couverts par au moins une tâche de sauvegarde active."""
    tous = {i["vmid"] for i in invites}
    prevus = set()
    for j in jobs:
        if not j.get("enabled", 1):
            continue
        if j.get("all"):
            exclus = {int(x) for x in str(j.get("exclude") or "").split(",") if x.strip().isdigit()}
            prevus |= tous - exclus
        else:
            prevus |= {int(x) for x in str(j.get("vmid") or "").split(",") if x.strip().isdigit()}
    return prevus


def _selon_taches(n, api, cherches, nb=15):
    """Dernière sauvegarde réussie de chaque vmid de `cherches`, lue dans le journal des dernières tâches vzdump."""
    trouves = {}
    for t in api(f"/nodes/{n}/tasks", typefilter="vzdump", limit=nb, source="all"):
        if t.get("status") in (None, "running"):
            continue
        for ligne in api(f"/nodes/{n}/tasks/{t['upid']}/log", limit=5000):
            m = re.search(r"Finished Backup of VM (\d+)", ligne.get("t", ""))
            if m and int(m.group(1)) in cherches and int(m.group(1)) not in trouves:
                trouves[int(m.group(1))] = {"ctime": t.get("endtime", t["starttime"]),
                                            "volid": f"tâche vzdump du {datetime.fromtimestamp(t['starttime']).strftime('%d/%m %H:%M')}"}
        if len(trouves) == len(cherches):
            break
    return trouves


def _sauvegardes(n, api, stockages, invites, s):
    orange, rouge, groupe = s.get("orange_j", 8), s.get("rouge_j", 15), s.get("groupe", "Sauvegardes")
    jobs = api("/cluster/backup")
    if not jobs:
        return [Resultat(f"proxmox/{n}/vzdump", "Sauvegardes Proxmox", "attention",
                         "aucune tâche de sauvegarde planifiée", groupe=groupe)]
    dernieres = {}
    for st in stockages:
        if st.get("active") and "backup" in str(st.get("content", "")):
            for f in api(f"/nodes/{n}/storage/{st['storage']}/content", content="backup"):
                v = f.get("vmid")
                if v is not None and f.get("ctime", 0) > dernieres.get(v, {}).get("ctime", 0):
                    dernieres[v] = dict(f, storage=st["storage"])
    prevus = _prevus(jobs, invites)
    if prevus - set(dernieres):
        for v, f in _selon_taches(n, api, prevus - set(dernieres)).items():
            dernieres[v] = f
    noms = {i["vmid"]: f"{i['vmid']} {i.get('name', '')}".strip() for i in invites}
    res = []
    for vmid in sorted(prevus):
        nom, cle = f"Sauvegarde {noms.get(vmid, vmid)}", f"proxmox/{n}/vzdump/{vmid}"
        f = dernieres.get(vmid)
        if not f:
            res.append(Resultat(cle, nom, "critique", "aucune sauvegarde trouvée",
                                "Prévu par une tâche de sauvegarde, mais ni fichier visible ni sauvegarde réussie "
                                "dans les dernières tâches vzdump (un invité tout neuf attend la prochaine).",
                                groupe=groupe))
            continue
        date = datetime.fromtimestamp(f["ctime"], timezone.utc)
        age_j = (time.time() - f["ctime"]) / 86400
        taille = f" ({_go(f['size'])})" if f.get("size") else ""
        res.append(Resultat(cle, nom, selon_seuils(age_j, orange, rouge), f"dernière sauvegarde {depuis(date)}",
                            f"{f['volid']}{taille}. Seuils {orange} / {rouge} jours.",
                            {"age_j": age_j}, groupe=groupe))
    # La dernière tâche vzdump a-t-elle réussi ? (une sauvegarde partielle laisse des fichiers récents)
    # Dernière tâche vzdump : toujours une pastille (verte si réussie ou en cours), pour que le retour
    # au vert d'un échec se voie et soit signalé.
    taches = api(f"/nodes/{n}/tasks", typefilter="vzdump", limit=1, source="all")
    if taches:
        t = taches[0]
        statut = str(t.get("status") or "running")
        date = datetime.fromtimestamp(t.get("starttime", 0)).strftime("%d/%m %H:%M")
        en_cours = statut.lower() == "running"
        etat = "ok" if en_cours or statut == "OK" else "critique"
        res.append(Resultat(f"proxmox/{n}/vzdump/tache", "Dernière tâche vzdump", etat,
                            "en cours" if en_cours else "réussie" if etat == "ok" else f"en échec : {statut}",
                            f"Tâche {t.get('upid')} du {date}.", groupe=groupe, bloc="Hôte", icone="sauvegarde"))
    return res
