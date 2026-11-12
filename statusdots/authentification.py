"""Identification des navigateurs. Section [auth] de la configuration, réglage `mode` :

  integre (défaut)  connexion propre à statusdots : un compte, mot de passe vérifié sur son empreinte scrypt
                    (python -m statusdots --hacher-mot-de-passe), puis cookie de session signé.
  proxy             derrière un mandataire qui identifie (Caddy, nginx, Traefik + Authelia, Authentik…) :
                    l'utilisateur est lu dans un en-tête (Remote-User), accepté seulement s'il vient d'une adresse
                    de mandataire déclarée ; sinon la requête est refusée.
  aucune            pas d'identification (avertissement au démarrage si le service écoute sur le réseau).

Toujours acceptés, quel que soit le mode : ce poste même (127.0.0.1, ::1) et les programmes qui présentent le
jeton partagé (« Authorization: Bearer », voir serveur.ecriture_sans_origine_permise).

  [auth]
  mode = "integre"
  utilisateur = "admin"                       # integre : nom du compte
  mot_de_passe = "file:/etc/statusdots/mdp"   # integre : référence vers l'EMPREINTE (jamais le mot de passe)
  duree_session = 168                         # integre : heures (7 jours)
  cookie_securise = false                     # integre : true si le service n'est joint qu'en HTTPS
  entete = "Remote-User"                      # proxy
  mandataires = ["192.0.2.10"]                # proxy : adresses ou réseaux (CIDR) des mandataires de confiance
"""
import hashlib
import hmac
import http.cookies
import ipaddress
import logging
import os
import re
import secrets
import threading
import time
from pathlib import Path

from . import jetons

MODES = ("integre", "proxy", "aucune")
COOKIE = "statusdots_session"
NOM_VALIDE = re.compile(r"^[A-Za-z0-9._@-]{1,64}$")
ESSAIS_MAX, FENETRE, BLOCAGE = 5, 600, 900      # 5 échecs en 10 min : adresse bloquée 15 min
SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1}
MEMOIRE_MAX = 64 * 1024 * 1024
log = logging.getLogger(__name__)


def hacher(mot_de_passe):
    """Empreinte scrypt « scrypt$n$r$p$sel$empreinte » (hex) à mettre dans le secret désigné par mot_de_passe."""
    sel = secrets.token_bytes(16)
    e = hashlib.scrypt(mot_de_passe.encode("utf-8"), salt=sel, maxmem=MEMOIRE_MAX, dklen=32, **SCRYPT)
    return f"scrypt${SCRYPT['n']}${SCRYPT['r']}${SCRYPT['p']}${sel.hex()}${e.hex()}"


def verifier(mot_de_passe, empreinte):
    try:
        nom, n, r, p, sel, attendu = empreinte.split("$")
        if nom != "scrypt":
            return False
        attendu = bytes.fromhex(attendu)
        calcule = hashlib.scrypt(mot_de_passe.encode("utf-8"), salt=bytes.fromhex(sel), n=int(n), r=int(r),
                                 p=int(p), maxmem=MEMOIRE_MAX, dklen=len(attendu))
    except (ValueError, TypeError, AttributeError):
        return False
    return hmac.compare_digest(calcule, attendu)


def est_local(adresse):
    return adresse in ("127.0.0.1", "::1") or adresse.startswith("::ffff:127.")


def suite_sure(suite):
    """Page où revenir après la connexion : chemin de ce service seulement (pas de redirection vers un autre site)."""
    if isinstance(suite, str) and suite.startswith("/") and not suite.startswith("//") and "\\" not in suite:
        return suite
    return "/"


class Authentification:
    def __init__(self, reglages=None, dossier=None, parametres_secrets=None):
        r = dict(reglages or {})
        self.mode = r.get("mode", "integre")
        if self.mode not in MODES:
            raise ValueError(f"[auth] mode : {self.mode!r} (possibles : {', '.join(MODES)})")
        self.utilisateur = r.get("utilisateur", "admin")
        if not NOM_VALIDE.match(self.utilisateur):
            raise ValueError("[auth] utilisateur : lettres, chiffres, . _ @ - seulement")
        self.ref_mot_de_passe = r.get("mot_de_passe")
        self.duree = int(float(r.get("duree_session", 168)) * 3600)
        self.securise = bool(r.get("cookie_securise", False))
        self.entete = r.get("entete", "Remote-User")
        self.mandataires = [ipaddress.ip_network(m, strict=False) for m in r.get("mandataires", [])]
        if self.mode == "proxy" and not self.mandataires:
            raise ValueError("[auth] mode proxy : liste « mandataires » vide (adresses des mandataires de confiance)")
        self._secrets = parametres_secrets or {}
        self._dossier = Path(dossier) if dossier else None
        self._cle = None
        self._echecs, self._verrou = {}, threading.Lock()

    # --- démarrage -------------------------------------------------------------------------------------------
    def avertissements(self, ecoute):
        """Messages à journaliser au démarrage (configuration risquée ou incomplète)."""
        reseau = not est_local(ecoute) and ecoute != "localhost"
        if self.mode == "aucune" and reseau:
            return [f"[auth] mode « aucune » et écoute sur {ecoute} : tout appareil du réseau peut consulter et agir"]
        if self.mode == "integre" and reseau and not self.ref_mot_de_passe:
            return ["[auth] mot_de_passe absent : les navigateurs du réseau sont refusés "
                    "(python -m statusdots --hacher-mot-de-passe)"]
        return []

    # --- identification d'une requête ------------------------------------------------------------------------
    def identifier(self, adresse, entetes):
        """Utilisateur reconnu pour cette requête (navigateur), ou None."""
        if self.mode == "aucune":
            return "anonyme"
        if self.mode == "proxy":
            if not self._de_mandataire(adresse):
                return None
            valeur = (entetes.get(self.entete) or "").strip()
            return valeur if valeur and NOM_VALIDE.match(valeur) else None
        return self._session(entetes.get("Cookie", ""))

    def _de_mandataire(self, adresse):
        try:
            ip = ipaddress.ip_address(adresse.removeprefix("::ffff:") if adresse.startswith("::ffff:") else adresse)
        except ValueError:
            return False
        return any(ip in reseau for reseau in self.mandataires)

    # --- mode integre : mot de passe et sessions ---------------------------------------------------------------
    def _empreinte(self):
        if not self.ref_mot_de_passe:
            return None
        valeur = jetons.lire(self.ref_mot_de_passe, self._secrets)
        if valeur and not valeur.startswith("scrypt$"):
            log.error("[auth] mot_de_passe doit désigner une empreinte scrypt (--hacher-mot-de-passe), "
                      "pas un mot de passe en clair : connexion impossible")
            return None
        return valeur

    def _cle_session(self):
        """Clé de signature des cookies, créée une fois dans le dossier des données (droits restreints)."""
        if self._cle is None:
            if self._dossier is None:
                self._cle = secrets.token_bytes(32)
            else:
                f = self._dossier / "session.cle"
                try:
                    self._cle = bytes.fromhex(f.read_text(encoding="ascii").strip())
                except (OSError, ValueError):
                    self._cle = secrets.token_bytes(32)
                    f.write_text(self._cle.hex(), encoding="ascii")
                    try:
                        os.chmod(f, 0o600)
                    except OSError:
                        pass
        return self._cle

    def _signature(self, utilisateur, expire, empreinte):
        # L'empreinte entre dans la signature : changer le mot de passe ferme toutes les sessions.
        return hmac.new(self._cle_session(), f"{utilisateur}.{expire}.{empreinte}".encode(), hashlib.sha256).hexdigest()

    def _session(self, cookies):
        try:
            jar = http.cookies.SimpleCookie(cookies)
        except http.cookies.CookieError:
            return None
        if COOKIE not in jar:
            return None
        utilisateur, _, reste = jar[COOKIE].value.partition(".")
        expire, _, signature = reste.partition(".")
        empreinte = self._empreinte()
        if not (empreinte and utilisateur == self.utilisateur and expire.isdigit() and int(expire) > time.time()):
            return None
        return utilisateur if hmac.compare_digest(signature, self._signature(utilisateur, expire, empreinte)) else None

    def _cookie(self, valeur, max_age):
        attributs = f"{COOKIE}={valeur}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}"
        return attributs + ("; Secure" if self.securise else "")

    def connecter(self, adresse, utilisateur, mot_de_passe):
        """(code HTTP, message, en-tête Set-Cookie ou None). Échecs répétés : adresse bloquée un moment."""
        maintenant = time.time()
        with self._verrou:
            echecs = [t for t in self._echecs.get(adresse, []) if maintenant - t < FENETRE + BLOCAGE]
            self._echecs[adresse] = echecs
            recents = [t for t in echecs if maintenant - t < FENETRE]
            if len(recents) >= ESSAIS_MAX and maintenant - recents[-1] < BLOCAGE:
                return 429, "Trop d'essais : réessayez dans quelques minutes.", None
        empreinte = self._empreinte()
        if empreinte is None:
            return 503, "Aucun mot de passe configuré ([auth] mot_de_passe).", None
        bon_nom = hmac.compare_digest(str(utilisateur).encode(), self.utilisateur.encode())
        bon_mdp = verifier(str(mot_de_passe), empreinte)    # calculé même si le nom est faux (même durée)
        if not (bon_nom and bon_mdp):
            with self._verrou:
                self._echecs.setdefault(adresse, []).append(maintenant)
            log.warning("Connexion refusée depuis %s", adresse)
            return 401, "Nom ou mot de passe incorrect.", None
        with self._verrou:
            self._echecs.pop(adresse, None)
        expire = str(int(maintenant) + self.duree)
        valeur = f"{self.utilisateur}.{expire}.{self._signature(self.utilisateur, expire, empreinte)}"
        log.info("Connexion de %s depuis %s", self.utilisateur, adresse)
        return 200, "ok", self._cookie(valeur, self.duree)

    def deconnecter(self):
        return self._cookie("", 0)
