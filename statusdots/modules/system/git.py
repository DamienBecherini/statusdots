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

from statusdots.model import Unavailable, Result, worst, by_thresholds
from statusdots.system import launch, wsl_actives
from . import git_reading

READING = Path(git_reading.__file__)


def _readings(p):
    if "wsl" in p:
        if p["wsl"] not in wsl_actives():
            raise Unavailable(f"WSL {p['wsl']} arrêté : relevé reporté (pour ne pas le démarrer)")
        code, out, err = launch(["wsl.exe", "-d", p["wsl"], "--", "python3", "-", *p["roots"]],
                                timeout=300, entry=READING.read_bytes())
        if code != 0:
            raise RuntimeError(err.decode("utf-8", "replace")[-500:])
        return json.loads(out)
    repos = []
    for r in p["roots"]:
        root, _, depth = r.rpartition(":") if r.rpartition(":")[2].isdigit() else (r, "", "0")
        repos.extend(git_reading.find(root, int(depth)))
    return [git_reading.sample(d) for d in repos]


def _days(ts):
    return (time.time() - ts) / 86400 if ts else 0


def check(p, ctx):
    ignore, local = set(p.get("ignore", [])), set(p.get("local", []))
    np_o, np_r = p.get("unpushed_d", [1, 7])
    mo_o, mo_r = p.get("modified_d", [3, 14])
    rows, states, to_handle = [], [], 0

    for d in _readings(p):
        if d["name"] in ignore:
            continue
        problems, state = [], "ok"
        if not d["remote"]:
            if d["name"] not in local:
                state = worst([state, "warning"])
                problems.append("aucun dépôt distant")
        elif not d["upstream"]:
            state = worst([state, "warning"])
            problems.append(f"branche « {d['branch'] or '?'} » sans branche distante suivie")
        if d["unpushed"]:
            j = _days(d["oldest_unpushed"])
            state = worst([state, by_thresholds(j, np_o, np_r)])
            problems.append(f"{d['unpushed']} commit(s) non poussé(s), le plus ancien de {j:.0f} j")
        if d["modified"]:
            j = _days(d["oldest_change"])
            state = worst([state, by_thresholds(j, mo_o, mo_r)])
            problems.append(f"{d['modified']} fichier(s) non commité(s), depuis {j:.0f} j")
        states.append(state)
        if state != "ok":
            to_handle += 1
        if problems:
            mark = {"ok": "·", "warning": "⚠", "critical": "✖"}.get(state, "?")
            rows.append(f"{mark} {d['name']} : " + " ; ".join(problems))

    name = p.get("name", "git")
    if not states:
        return [Result(f"git/{name}", f"Dépôts {name}", "unknown", "aucun dépôt trouvé")]
    value = (f"{len(states)} dépôts, tous à jour" if not to_handle
              else f"{to_handle} dépôt(s) à traiter sur {len(states)}")
    detail = "\n".join(rows) or "Rien à signaler."
    detail += (f"\n\nSeuils : non poussé {np_o} j / {np_r} j ; non commité {mo_o} j / {mo_r} j. "
               "« · » = en cours, pas encore en retard.")
    return [Result(f"git/{name}", f"Dépôts {name}", worst(states), value, detail,
                     {"repos": len(states), "to_handle": to_handle})]
