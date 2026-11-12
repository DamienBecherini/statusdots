"""Demo check: returns the dots described in the configuration, as they are.

Used by docs/demo/config.toml to show the dashboard with realistic data and no real machine behind it
(screenshots of the README). Each element of `elements` becomes one dot:

    elements = [{ titre = "NAS", etat = "ok", valeur = "backed up 2 h ago", detail = "…", icone = "disque",
                  jauges = [{ nom = "Used", pct = 62, total = 4e12, seuils = [85, 95] }] }]

Optional keys: detail, icone, lien, ligne, colonne, bloc, contenu (text under the title), jauges.
"""
from types import SimpleNamespace

from statusdots.modele import Resultat, jauge


def controler(p, ctx):
    resultats = []
    for e in p.get("elements", []):
        donnees = {}
        if e.get("jauges"):
            donnees["jauges"] = [jauge(j["nom"], j["pct"], j.get("total"), j.get("seuils"), j.get("texte"),
                                       j.get("neutre", False)) for j in e["jauges"]]
        if e.get("contenu"):
            donnees["contenu"], donnees["avec_valeur"] = e["contenu"], True
        resultats.append(Resultat(
            cle=e.get("cle") or f"demo/{e['titre']}", titre=e["titre"], etat=e["etat"], valeur=e["valeur"],
            detail=e.get("detail", ""), donnees=donnees, ligne=e.get("ligne", ""), colonne=e.get("colonne", ""),
            bloc=e.get("bloc", ""), icone=e.get("icone", ""), lien=e.get("lien", "")))
    return resultats


def creer(ctx):
    return {"controles": {"demo": SimpleNamespace(controler=controler)}}
