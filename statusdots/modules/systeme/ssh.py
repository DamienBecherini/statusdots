"""Mesures par SSH sur une machine du homelab, en lecture seule (df, du, find).

Paramètres : elements = [{nom, hote, mesure, chemin, …}], où mesure vaut :
  espace    % libre du système de fichiers de `chemin` ; orange_pct, rouge_pct en % libre (défaut 20, 10)
  taille    taille de `chemin` (du) ; orange_go, rouge_go
  conflits  fichiers en conflit de Syncthing (*.sync-conflict-*) sous `chemin` : orange dès un conflit,
            rouge si l'un concerne un fichier dont l'extension est dans `sensibles` (défaut [".kdbx"])
  maj       paquets à mettre à jour (apt list --upgradable, sans `chemin`) : orange dès qu'il y en a,
            rouge à partir de rouge_nb (défaut 100) ; le cache d'apt est rafraîchi par la machine elle-même
  temoin    fichier témoin d'une tâche, une ligne « OK|<epoch>|résumé » ou « ECHEC|<epoch>|détail » :
            rouge si ECHEC ; orange après orange_h heures sans passage (défaut 30), rouge après rouge_h (54)
`hote` : nom d'hôte ou alias de ~/.ssh/config ; la clé de l'utilisateur du service doit y être autorisée.
Chaque élément peut aussi avoir `bloc` et `icone` (affichage).
"""
import shlex
import subprocess
import time

from statusdots.modele import Indisponible, Resultat, jauge, selon_seuils


def _go(octets):
    return f"{octets / 1e9:,.1f} Go".replace(",", " ").replace(".", ",")


def _ssh(hote, commande, timeout=120):
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", hote, commande],
                           capture_output=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as e:
        raise Indisponible(f"{hote} : {e}") from e
    if r.returncode == 255:  # erreur de SSH lui-même (hôte injoignable, clé refusée)
        raise Indisponible(f"{hote} : {r.stderr.decode('utf-8', 'replace').strip()}")
    return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")


def controler(p, ctx):
    res = []
    for e in p["elements"]:
        nom, cle, chemin = e["nom"], f"ssh/{e['hote']}/{e['nom']}", shlex.quote(e.get("chemin", ""))
        try:
            r = _MESURES[e["mesure"]](e, nom, cle, chemin)
            r.bloc, r.icone = e.get("bloc", r.bloc), e.get("icone", r.icone)
            res.append(r)
        except Indisponible as x:
            res.append(Resultat(cle, nom, "critique", "injoignable", str(x)))
        except (ValueError, IndexError) as x:
            res.append(Resultat(cle, nom, "inconnu", "réponse illisible", str(x)))
    return res


def _espace(e, nom, cle, chemin):
    code, out, err = _ssh(e["hote"], f"df -B1 --output=size,avail {chemin} | tail -1")
    total, libre = (int(x) for x in out.split())
    pct = 100 * libre / total
    orange, rouge = e.get("orange_pct", 20), e.get("rouge_pct", 10)
    etat = "critique" if pct < rouge else "attention" if pct < orange else "ok"
    return Resultat(cle, nom, etat, f"{pct:.0f} % libre ({_go(libre)})",
                    f"{e['hote']}:{e['chemin']} : {_go(libre)} libres sur {_go(total)} ; "
                    f"seuils {orange} % / {rouge} % libres.",
                    {"libre": libre, "total": total, "jauges": [jauge("", 100 - pct, total, [100 - orange, 100 - rouge])]})


def _taille(e, nom, cle, chemin):
    code, out, err = _ssh(e["hote"], f"du -sb {chemin}")
    if not out.strip():
        raise ValueError(err.strip() or "du n'a rien renvoyé")
    octets = int(out.split()[0])
    orange, rouge = e.get("orange_go"), e.get("rouge_go")
    return Resultat(cle, nom, selon_seuils(octets / 1e9, orange, rouge), _go(octets),
                    f"{e['hote']}:{e['chemin']}" + (f" ; seuils {orange} / {rouge} Go." if orange else ".")
                    + (f"\n{err.strip()}" if err.strip() else ""), {"octets": octets})


def _conflits(e, nom, cle, chemin):
    code, out, err = _ssh(e["hote"], f"find {chemin} -name '*.sync-conflict-*' 2>/dev/null | head -200")
    fichiers = [l for l in out.splitlines() if l.strip()]
    sensibles = tuple(x.lower() for x in e.get("sensibles", [".kdbx"]))
    graves = [f for f in fichiers if f.lower().endswith(sensibles)]
    etat = "critique" if graves else "attention" if fichiers else "ok"
    valeur = "aucun" if not fichiers else f"{len(fichiers)} fichier{'s' if len(fichiers) > 1 else ''} en conflit"
    return Resultat(cle, nom, etat, valeur, "\n".join(graves + [f for f in fichiers if f not in graves]),
                    {"nombre": len(fichiers), "sensibles": len(graves)}, icone="alerte")


def _maj(e, nom, cle, chemin):
    code, out, err = _ssh(e["hote"], "apt list --upgradable 2>/dev/null")
    paquets = [l for l in out.splitlines() if "/" in l and "[" in l]  # « nom/source version arch [upgradable from: …] »
    securite = [l for l in paquets if "-security" in l.split()[0]]
    rouge = e.get("rouge_nb", 100)
    etat = "ok" if not paquets else "critique" if len(paquets) >= rouge else "attention"
    valeur = "à jour" if not paquets else f"{len(paquets)} à installer" + (f", dont {len(securite)} de sécurité" if securite else "")
    noms = [l.split("/")[0] for l in securite + [l for l in paquets if l not in securite]]
    return Resultat(cle, nom, etat, valeur,
                    (", ".join(noms[:40]) + ("…" if len(noms) > 40 else "") + ". " if noms else "")
                    + f"Rouge à partir de {rouge} paquets.", {"nombre": len(paquets), "securite": len(securite)})


def _temoin(e, nom, cle, chemin):
    code, out, err = _ssh(e["hote"], f"cat {chemin}")
    if code != 0 or not out.strip():
        return Resultat(cle, nom, "critique", "aucun passage", f"{e['hote']}:{e['chemin']} absent ou vide. {err.strip()}")
    etat_tache, epoch, detail = out.strip().splitlines()[-1].split("|", 2)
    heures = (time.time() - int(epoch)) / 3600
    orange, rouge = e.get("orange_h", 30), e.get("rouge_h", 54)
    quand = time.strftime("%d/%m %H:%M", time.localtime(int(epoch)))
    if etat_tache != "OK":
        return Resultat(cle, nom, "critique", f"échec le {quand}", detail, {"heures": heures})
    etat = "critique" if heures > rouge else "attention" if heures > orange else "ok"
    return Resultat(cle, nom, etat, f"le {quand}", f"{detail}\nSeuils {orange} h / {rouge} h.", {"heures": heures})


_MESURES = {"espace": _espace, "taille": _taille, "conflits": _conflits, "maj": _maj, "temoin": _temoin}
