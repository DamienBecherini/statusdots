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

from statusdots.modele import Indisponible, Resultat
from statusdots.reseau import Bloque, requete


def _mesurer(e, p, cle, nom):
    lent, cert = p.get("lent_s", 3), p.get("certificat_j")
    infos = {}
    try:
        try:
            code, corps, duree = requete(e["url"], empreinte=e.get("empreinte"), timeout=p.get("timeout", 15), infos=infos)
        except Indisponible:
            if not e.get("secours"):
                raise
            code, corps, duree = requete(e["secours"], timeout=p.get("timeout", 15), infos=infos)
    except Bloque as x:  # la box répond à la place du site (contrôle parental de cet appareil)
        return Resultat(cle, nom, "critique", "bloqué par la box", str(x))
    except Indisponible as x:
        return Resultat(cle, nom, "critique", "injoignable" if not e.get("secours") else "coupé", str(x))
    attendu = e.get("attendu")
    detail = f"{e['url']} : HTTP {code} en {duree:.2f} s."
    if e.get("protege"):
        demande = infos.get("entetes", {}).get("www-authenticate", "")
        if code == 401 and demande:
            etat = "attention" if duree > lent else "ok"
            valeur = f"protégé par mot de passe · {duree * 1000:.0f} ms"
            detail += f" Demande d'identification : {demande}."
        elif 200 <= code < 400:
            etat, valeur = "critique", "accessible sans mot de passe"
        else:
            etat, valeur = "critique", f"HTTP {code}"
    elif not (200 <= code < 400 or code in e.get("codes", [])):
        etat, valeur = "critique", f"HTTP {code}"
    elif attendu and attendu not in corps.decode("utf-8", "replace"):
        etat, valeur = "critique", f"« {attendu} » absent de la page"
    else:
        etat, valeur = ("attention" if duree > lent else "ok"), f"répond en {duree * 1000:.0f} ms"
    if cert and "expire" in infos:
        jours = (infos["expire"] - time.time()) / 86400
        detail += f" Certificat valable encore {jours:.0f} jours."
        if jours < cert[0] and etat != "critique":
            etat = "critique" if jours < cert[1] else "attention"
            valeur = f"certificat expire dans {max(jours, 0):.0f} j"
    return Resultat(cle, nom, etat, valeur, detail, {"code": code, "duree": duree})


def _internet_coupe(p, memo):
    """Aucune des adresses `internet` ne répond ? Testé une seule fois par passage."""
    if "coupe" not in memo:
        memo["coupe"] = True
        for url in p["internet"]:
            try:
                requete(url, timeout=10)
                memo["coupe"] = False
                break
            except Indisponible:
                pass
    return memo["coupe"]


def controler(p, ctx):
    res, par_nom, memo = [], {}, {}
    for e in p["elements"]:
        cle, nom = f"http/{e['nom']}", e["nom"]
        dep = par_nom.get(e.get("depend"))
        if dep is not None and dep.etat != "ok":
            r = Resultat(cle, nom, "inconnu", f"non vérifiable : {dep.titre} {dep.valeur}",
                         f"{e['url']} n'est pas testé tant que « {dep.titre} » n'est pas vert.")
        else:
            r = _mesurer(e, p, cle, nom)
            for _ in range(p.get("essais", 1) - 1):
                if r.etat != "critique" or r.valeur == "bloqué par la box":
                    break
                time.sleep(p.get("pause_s", 20))
                r = _mesurer(e, p, cle, nom)
            # Sites bloqués par la box alors qu'Internet l'est aussi : une seule alerte, celle de la pastille Internet.
            if r.valeur in ("injoignable", "coupé", "bloqué par la box") and p.get("internet") and _internet_coupe(p, memo):
                r = Resultat(cle, nom, "inconnu", "non vérifiable : Internet coupé",
                             f"Ni {e['url']} ni {', '.join(p['internet'])} ne répondent : Internet est coupé "
                             f"(voir la pastille Internet).\n{r.detail}")
        res.append(r)
        par_nom[nom] = r
    for e, r in zip(p["elements"], res):  # un résultat par élément ; rangée d'un tableau (ligne, colonne)
        r.ligne, r.colonne = e.get("ligne", ""), e.get("colonne", "")
        r.bloc, r.icone = e.get("bloc", ""), e.get("icone", "")
        if p.get("liens"):
            r.lien = e.get("lien") or e["url"]
    return res
