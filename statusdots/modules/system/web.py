"""Services web joignables (type « http ») : code de réponse, temps de réponse, texte attendu.

Paramètres : elements = [{nom, url, attendu?, codes?, empreinte?, ligne?, colonne?}], lent_s (défaut 3) : plus
lent → orange. ligne, colonne : place dans un tableau du groupe (ex. la colonne « Service » d'un invité).
Une réponse autre que 2xx ou 3xx (ou un des `codes` de l'élément, ex. [401] pour un site protégé par mot
de passe), ou sans le texte `attendu`, est rouge. Les redirections ne sont pas suivies : mettre l'adresse finale.
secours : seconde adresse essayée si la première ne répond pas (ex. test d'Internet sur deux sites).
depend : nom d'un élément précédent du même contrôle ; s'il n'est pas vert, celui-ci est gris (« non
vérifiable ») au lieu de rouge : pas d'alerte pour un site quand c'est Internet qui est coupé.
internet = [url, …] (contrôle) : même chose d'un contrôle à l'autre. Un élément injoignable est gris si aucune
de ces adresses ne répond non plus (Internet coupé : une alerte, celle de la pastille Internet, pas une par site).
Box qui répond à la place du site (contrôle parental de l'appareil, signes de la box dans [reseau] box) : « bloqué par la box ».
certificat_j = [orange, rouge] : jours avant l'expiration du certificat HTTPS (ex. [14, 7]) ; sans, pas de test.
essais (défaut 1), pause_s (défaut 20) : un élément rouge est remesuré après une pause avant d'être déclaré
rouge (un raté isolé d'un site ne doit pas envoyer d'e-mail).
liens = true : icône « lien externe » vers l'adresse testée, ou vers `lien` de l'élément s'il est donné.
protege = true (élément) : site protégé par mot de passe (.htpasswd) ; attendu : 401 avec une demande
d'identification (WWW-Authenticate). Une page servie sans mot de passe est rouge : protection perdue.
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
    except Blocked as x:  # la box répond à la place du site (contrôle parental de cet appareil)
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
    """Aucune des adresses `internet` ne répond ? Testé une seule fois par passage."""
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
            # Sites bloqués par la box alors qu'Internet l'est aussi : une seule alerte, celle de la pastille Internet.
            if r.value in ("injoignable", "coupé", "bloqué par la box") and p.get("internet") and _internet_cut(p, memo):
                r = Result(key, name, "unknown", "non vérifiable : Internet coupé",
                             f"Ni {e['url']} ni {', '.join(p['internet'])} ne répondent : Internet est coupé "
                             f"(voir la pastille Internet).\n{r.detail}")
        res.append(r)
        by_name[name] = r
    for e, r in zip(p["elements"], res):  # un résultat par élément ; rangée d'un tableau (ligne, colonne)
        r.row, r.column = e.get("row", ""), e.get("column", "")
        r.block, r.icon = e.get("block", ""), e.get("icon", "")
        if p.get("links"):
            r.link = e.get("link") or e["url"]
    return res
