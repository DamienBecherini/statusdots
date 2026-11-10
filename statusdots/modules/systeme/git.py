"""Dépôts git : commits non poussés et modifications non commitées qui traînent.

Un résultat par emplacement (Windows, WSL…), dont l'état est le pire des dépôts ;
le détail liste les dépôts à traiter.

Paramètres :
  nom            libellé de l'emplacement (ex. « Windows », « WSL »)
  racines        ["C:\\Projets:1", "C:\\Notes"] (profondeur de recherche après « : »)
  wsl            nom de la distribution : relevé fait dans WSL, seulement si elle tourne déjà
  ignorer        noms de dépôts à ne pas suivre
  locaux         noms de dépôts sans dépôt distant, assumés
  non_pousses_j  [1, 7]   seuils orange / rouge, âge du plus ancien commit non poussé
  modifies_j     [3, 14]  seuils orange / rouge, âge de la plus ancienne modification non commitée
"""
import json
import time
from pathlib import Path

from statusdots.modele import Indisponible, Resultat, pire, selon_seuils
from statusdots.systeme import lancer, wsl_actives
from . import git_releve

RELEVE = Path(git_releve.__file__)


def _releves(p):
    if "wsl" in p:
        if p["wsl"] not in wsl_actives():
            raise Indisponible(f"WSL {p['wsl']} arrêté : relevé reporté (pour ne pas le démarrer)")
        code, out, err = lancer(["wsl.exe", "-d", p["wsl"], "--", "python3", "-", *p["racines"]],
                                timeout=300, entree=RELEVE.read_bytes())
        if code != 0:
            raise RuntimeError(err.decode("utf-8", "replace")[-500:])
        return json.loads(out)
    depots = []
    for r in p["racines"]:
        racine, _, prof = r.rpartition(":") if r.rpartition(":")[2].isdigit() else (r, "", "0")
        depots.extend(git_releve.trouver(racine, int(prof)))
    return [git_releve.relever(d) for d in depots]


def _jours(ts):
    return (time.time() - ts) / 86400 if ts else 0


def controler(p, ctx):
    ignorer, locaux = set(p.get("ignorer", [])), set(p.get("locaux", []))
    np_o, np_r = p.get("non_pousses_j", [1, 7])
    mo_o, mo_r = p.get("modifies_j", [3, 14])
    lignes, etats, a_traiter = [], [], 0

    for d in _releves(p):
        if d["nom"] in ignorer:
            continue
        problemes, etat = [], "ok"
        if not d["distant"]:
            if d["nom"] not in locaux:
                etat = pire([etat, "attention"])
                problemes.append("aucun dépôt distant")
        elif not d["amont"]:
            etat = pire([etat, "attention"])
            problemes.append(f"branche « {d['branche'] or '?'} » sans branche distante suivie")
        if d["non_pousses"]:
            j = _jours(d["plus_ancien_non_pousse"])
            etat = pire([etat, selon_seuils(j, np_o, np_r)])
            problemes.append(f"{d['non_pousses']} commit(s) non poussé(s), le plus ancien de {j:.0f} j")
        if d["modifies"]:
            j = _jours(d["plus_ancienne_modif"])
            etat = pire([etat, selon_seuils(j, mo_o, mo_r)])
            problemes.append(f"{d['modifies']} fichier(s) non commité(s), depuis {j:.0f} j")
        etats.append(etat)
        if etat != "ok":
            a_traiter += 1
        if problemes:
            marque = {"ok": "·", "attention": "⚠", "critique": "✖"}.get(etat, "?")
            lignes.append(f"{marque} {d['nom']} : " + " ; ".join(problemes))

    nom = p.get("nom", "git")
    if not etats:
        return [Resultat(f"git/{nom}", f"Dépôts {nom}", "inconnu", "aucun dépôt trouvé")]
    valeur = (f"{len(etats)} dépôts, tous à jour" if not a_traiter
              else f"{a_traiter} dépôt(s) à traiter sur {len(etats)}")
    detail = "\n".join(lignes) or "Rien à signaler."
    detail += (f"\n\nSeuils : non poussé {np_o} j / {np_r} j ; non commité {mo_o} j / {mo_r} j. "
               "« · » = en cours, pas encore en retard.")
    return [Resultat(f"git/{nom}", f"Dépôts {nom}", pire(etats), valeur, detail,
                     {"depots": len(etats), "a_traiter": a_traiter})]
