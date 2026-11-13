"""Reachable web services ("http" type): response code, response time, expected text.

Parameters: elements = [{name, url, expected?, codes?, fingerprint?, row?, column?}], slow_s (default 3): slower →
orange. row, column: place in a table of the group (for example the « Service » column of a guest).
A response other than 2xx or 3xx (or one of the `codes` of the element, for example [401] for a site protected by a
password), or without the `expected` text, is red. Redirections are not followed: give the final address.
fallback: second address tried when the first one does not answer (for example Internet test on two sites).
depend: name of a previous element of the same check; when it is not green, this one is grey (« non vérifiable »)
instead of red: no alert for a site when Internet is down.
internet = [url, …] (check): same thing from one check to another. An unreachable element is grey when none of
these addresses answers either (Internet down: one alert, the one of the Internet dot, not one per site).
Router (box) answering instead of the site (parental control of the device, signs of the box in [network] box):
« bloqué par la box ».
certificate_d = [orange, red]: days before the HTTPS certificate expires (for example [14, 7]); without it, no test.
attempts (default 1), pause_s (default 20): a red element is measured again after a pause before being declared red
(a single miss of a site must not send an e-mail).
links = true: "external link" icon to the tested address, or to the `link` of the element when given.
protected = true (element): site protected by a password (.htpasswd); expected: 401 with an authentication request
(WWW-Authenticate). A page served without password is red: protection lost.
"""
import time

from statusdots.model import Unavailable, Result
from statusdots.network import Blocked, fetch


def _measure(e, p, key, name):
    slow, cert = p.get("slow_s", 3), p.get("certificate_d")
    details = {}
    try:
        try:
            code, body, duration = fetch(e["url"], fingerprint=e.get("fingerprint"), timeout=p.get("timeout", 15), details=details)
        except Unavailable:
            if not e.get("fallback"):
                raise
            code, body, duration = fetch(e["fallback"], timeout=p.get("timeout", 15), details=details)
    except Blocked as x:  # the box answers instead of the site (parental control of this device)
        return Result(key, name, "critical", "bloqué par la box", str(x))
    except Unavailable as x:
        return Result(key, name, "critical", "injoignable" if not e.get("fallback") else "coupé", str(x))
    expected = e.get("expected")
    detail = f"{e['url']} : HTTP {code} en {duration:.2f} s."
    if e.get("protected"):
        request = details.get("headers", {}).get("www-authenticate", "")
        if code == 401 and request:
            state = "warning" if duration > slow else "ok"
            value = f"protégé par mot de passe · {duration * 1000:.0f} ms"
            detail += f" Demande d'identification : {request}."
        elif 200 <= code < 400:
            state, value = "critical", "accessible sans mot de passe"
        else:
            state, value = "critical", f"HTTP {code}"
    elif not (200 <= code < 400 or code in e.get("codes", [])):
        state, value = "critical", f"HTTP {code}"
    elif expected and expected not in body.decode("utf-8", "replace"):
        state, value = "critical", f"« {expected} » absent de la page"
    else:
        state, value = ("warning" if duration > slow else "ok"), f"répond en {duration * 1000:.0f} ms"
    if cert and "expire" in details:
        days = (details["expire"] - time.time()) / 86400
        detail += f" Certificat valable encore {days:.0f} jours."
        if days < cert[0] and state != "critical":
            state = "critical" if days < cert[1] else "warning"
            value = f"certificat expire dans {max(days, 0):.0f} j"
    return Result(key, name, state, value, detail, {"code": code, "duration": duration})


def _internet_cut(p, memo):
    """Does none of the `internet` addresses answer? Tested only once per run."""
    if "cut" not in memo:
        memo["cut"] = True
        for url in p["internet"]:
            try:
                fetch(url, timeout=10)
                memo["cut"] = False
                break
            except Unavailable:
                pass
    return memo["cut"]


def check(p, ctx):
    res, by_name, memo = [], {}, {}
    for e in p["elements"]:
        key, name = f"http/{e['name']}", e["name"]
        dep = by_name.get(e.get("depend"))
        if dep is not None and dep.state != "ok":
            r = Result(key, name, "unknown", f"non vérifiable : {dep.title} {dep.value}",
                         f"{e['url']} n'est pas testé tant que « {dep.title} » n'est pas vert.")
        else:
            r = _measure(e, p, key, name)
            for _ in range(p.get("attempts", 1) - 1):
                if r.state != "critical" or r.value == "bloqué par la box":
                    break
                time.sleep(p.get("pause_s", 20))
                r = _measure(e, p, key, name)
            # Sites blocked by the box while Internet is too: a single alert, the one of the Internet dot.
            if r.value in ("injoignable", "coupé", "bloqué par la box") and p.get("internet") and _internet_cut(p, memo):
                r = Result(key, name, "unknown", "non vérifiable : Internet coupé",
                             f"Ni {e['url']} ni {', '.join(p['internet'])} ne répondent : Internet est coupé "
                             f"(voir la pastille Internet).\n{r.detail}")
        res.append(r)
        by_name[name] = r
    for e, r in zip(p["elements"], res):  # one result per element; row of a table (row, column)
        r.row, r.column = e.get("row", ""), e.get("column", "")
        r.block, r.icon = e.get("block", ""), e.get("icon", "")
        if p.get("links"):
            r.link = e.get("link") or e["url"]
    return res
