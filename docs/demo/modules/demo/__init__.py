"""Demo check: returns the dots described in the configuration, as they are.

Used by docs/demo/config.toml to show the dashboard with realistic data and no real machine behind it
(screenshots of the README). Each element of `elements` becomes one dot:

    elements = [{ titre = "NAS", etat = "ok", valeur = "backed up 2 h ago", detail = "…", icone = "disque",
                  jauges = [{ nom = "Used", pct = 62, total = 4e12, seuils = [85, 95] }] }]

Optional keys: detail, icone, lien, ligne, colonne, bloc, contenu (text under the title), jauges.
"""
from types import SimpleNamespace

from statusdots.model import Result, gauge


def check(p, ctx):
    results = []
    for e in p.get("elements", []):
        data = {}
        if e.get("gauges"):
            data["gauges"] = [gauge(j["name"], j["pct"], j.get("total"), j.get("thresholds"), j.get("text"),
                                       j.get("neutral", False)) for j in e["gauges"]]
        if e.get("content"):
            data["content"], data["with_value"] = e["content"], True
        results.append(Result(
            key=e.get("key") or f"demo/{e['title']}", title=e["title"], state=e["state"], value=e["value"],
            detail=e.get("detail", ""), data=data, row=e.get("row", ""), column=e.get("column", ""),
            block=e.get("block", ""), icon=e.get("icon", ""), link=e.get("link", "")))
    return results


def create(ctx):
    return {"checks": {"demo": SimpleNamespace(check=check)}}
