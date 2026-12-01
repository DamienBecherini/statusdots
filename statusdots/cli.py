"""Command line of a running service (the one of this machine by default), for a person or an AI agent:

  python -m statusdots state [--all] [--json]          state of the dots: those that are not green, and the muted ones
  python -m statusdots mute <dot> [--reason …] [--until AAAA-MM-JJ] [--keep] [--json]
  python -m statusdots unmute <dot> [--json]
  python -m statusdots mutes [--json]                  muted dots

<dot>: its key, its name, or a part of it that designates a single dot (« cool-planet »); several fit: they are
listed and nothing is done. A pattern with "*" mutes several dots, by key or by "group/name" (« Sites web/* »).
A dot relayed from the server is muted on the server.

Service: http://127.0.0.1:8300 (port of [service] of --config if given), or --url / STATUSDOTS_URL. From this
machine no token is needed; otherwise the token of the service in STATUSDOTS_TOKEN ("Authorization: Bearer").
"""
import argparse
import json
import os
import sys
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

COMMANDS = ("state", "mute", "unmute", "mutes")
NAMES = {"ok": "vert", "unknown": "gris", "warning": "orange", "critical": "rouge"}


class Failure(Exception):
    pass


def _url(a):
    if a.url:
        return a.url.rstrip("/")
    if os.environ.get("STATUSDOTS_URL"):
        return os.environ["STATUSDOTS_URL"].rstrip("/")
    port = 8300
    if a.config and Path(a.config).is_file():
        port = tomllib.loads(Path(a.config).read_text(encoding="utf-8")).get("service", {}).get("port", 8300)
    return f"http://127.0.0.1:{port}"


def _call(base, method, path, body=None):
    headers = {"Content-Type": "application/json"}
    if os.environ.get("STATUSDOTS_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["STATUSDOTS_TOKEN"]
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=40) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        try:
            message = json.loads(e.read()).get("error")
        except ValueError:
            message = None
        raise Failure(message or f"HTTP {e.code}") from None
    except OSError as e:
        raise Failure(f"service injoignable à {base} ({getattr(e, 'reason', e)})") from None


def _dots(state):
    return [{**c, "group": g["name"]} for g in state["groups"] for c in g["checks"]]


def _name(c):
    return f"{c['group']} / {c['title']}"


def _find(dots, wanted):
    """The single dot designated by `wanted`: key or name (exact), otherwise a part of them."""
    w = wanted.lower()
    for test in (lambda c: c["key"].lower() == w or c["title"].lower() == w or _name(c).lower() == w,
                 lambda c: w in c["key"].lower() or w in _name(c).lower()):
        found = [c for c in dots if test(c)]
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            raise Failure(f"« {wanted} » désigne {len(found)} pastilles, préciser :\n"
                          + "\n".join(f"  {c['key']}   ({_name(c)})" for c in found[:20]))
    raise Failure(f"aucune pastille « {wanted} » (python -m statusdots state --all pour les voir toutes)")


def _mute_text(m):
    text = f"en sourdine depuis le {m['since'][8:10]}/{m['since'][5:7]}" if m.get("since") else "en sourdine"
    if m.get("reason"):
        text += f" : {m['reason']}"
    if m.get("until"):
        text += f", jusqu'au {m['until'][8:10]}/{m['until'][5:7]}"
    elif m.get("lift_on_ok"):
        text += ", jusqu'au retour au vert"
    if m.get("remote"):
        text += " (serveur)"
    return text


def _state(base, a):
    e = _call(base, "GET", "/api/state")
    if a.json:
        return e
    muted = e.get("muted", 0)
    rows = [f"{e['host']} : {NAMES.get(e['global'], e['global'])}" + (f", {muted} en sourdine" if muted else "")]
    for c in _dots(e):
        if a.all or c["state"] != "ok" or c.get("muted"):
            rows.append(f"  {NAMES.get(c['state'], c['state']):<7} {_name(c)} : {c['value']}   [{c['key']}]")
            if c.get("muted"):
                rows.append(f"          {_mute_text(c['muted'])}")
    if len(rows) == 1:
        rows.append("  tout est au vert")
    return "\n".join(rows)


def _mute(base, a):
    target = a.dot
    if not any(ch in target for ch in "*?["):
        c = _find(_dots(_call(base, "GET", "/api/state")), target)
        target, label = c["key"], _name(c)
    else:
        label = f"motif « {target} »"
    body = {"pattern": target, "reason": a.reason or "", "until": a.until}
    if a.keep:
        body["lift_on_ok"] = False
    m = _call(base, "POST", "/api/mutes", body)
    if a.json:
        return m
    detail = [m["reason"]] if m.get("reason") else []
    detail.append(f"jusqu'au {m['until'][8:10]}/{m['until'][5:7]}" if m.get("until")
                  else "levée au retour au vert" if m.get("lift_on_ok") else "sans date de fin")
    return f"Sourdine posée : {label}" + (" (serveur)" if m.get("remote") else "") + " ; " + ", ".join(detail) + "."


def _unmute(base, a):
    mutes = _call(base, "GET", "/api/mutes")
    m = next((x for x in mutes if x["pattern"] == a.dot), None)
    if m is None:
        c = _find(_dots(_call(base, "GET", "/api/state")), a.dot)
        if not c.get("muted"):
            raise Failure(f"{_name(c)} n'est pas en sourdine")
        m = c["muted"]
    removed = _call(base, "POST", "/api/mutes/remove", {"pattern": m["pattern"]})
    if a.json:
        return removed
    return f"Alertes réactivées : {m['pattern']}" + (" (serveur)" if m.get("remote") or removed.get("remote") else "") + "."


def _mutes(base, a):
    mutes = _call(base, "GET", "/api/mutes")
    if a.json:
        return mutes
    if not mutes:
        return "Aucune pastille en sourdine."
    return "\n".join(f"{m['pattern']}   {_mute_text(m)}" for m in mutes)


def main(argv):
    # Output read by a program (an AI agent, a pipe): UTF-8, not the code page of Windows; a console is left as it is.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            if not os.environ.get("PYTHONIOENCODING") and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
            else:
                stream.reconfigure(errors="replace")
    p = argparse.ArgumentParser(prog="python -m statusdots", description=__doc__.split("\n\n")[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", help="adresse du service (défaut : http://127.0.0.1:8300)")
    p.add_argument("--config", help="configuration du service, pour en lire le port")
    p.add_argument("--json", action="store_true", help="réponse en JSON, pour un script")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("state", help="état des pastilles (celles qui ne sont pas vertes, et celles en sourdine)")
    s.add_argument("--all", action="store_true", help="toutes les pastilles")
    m = sub.add_parser("mute", help="met une pastille en sourdine")
    m.add_argument("dot", help="clé, nom ou partie du nom ; motif avec * pour plusieurs")
    m.add_argument("--reason", help="raison, affichée avec la pastille")
    m.add_argument("--until", help="dernier jour de la sourdine (AAAA-MM-JJ)")
    m.add_argument("--keep", action="store_true", help="ne pas lever la sourdine au retour au vert")
    u = sub.add_parser("unmute", help="retire la sourdine (réactive les alertes)")
    u.add_argument("dot", help="clé, nom ou partie du nom, ou motif de la sourdine")
    sub.add_parser("mutes", help="liste des pastilles en sourdine")
    for x in (s, m, u, sub.choices["mutes"]):
        x.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="réponse en JSON")
    a = p.parse_args(argv)
    try:
        out = {"state": _state, "mute": _mute, "unmute": _unmute, "mutes": _mutes}[a.command](_url(a), a)
    except Failure as e:
        print(e, file=sys.stderr)
        return 1
    print(json.dumps(out, ensure_ascii=False, indent=1) if a.json else out)
    return 0
