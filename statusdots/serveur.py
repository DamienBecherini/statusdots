"""Serveur web local : page complète et API JSON.

  GET  /                  page complète (web/index.html)
  GET  /static/<fichier>  fichiers de web/
  GET  /api/etat          état de tous les contrôles, regroupés
  GET  /api/historique    changements d'état récents (?cle=… pour un seul contrôle)
  GET  /api/flux?sujets=etat,onglet,…  flux d'événements (SSE, voir flux.py) : état complet de chaque sujet
                          à la connexion, puis à chaque changement ; sujets des modules (ex. ia) compris
  POST /api/relancer      relance tous les contrôles maintenant
Les modules ajoutent leurs routes (registre.Route) : /api/battement (relais), /api/ia (ia_locale), /api/services (service_local), /api/taches, /api/connexion.
Service du serveur (sans section [onglet]) : seules les routes ci-dessus existent.
  GET  /onglet            page « Nouvel onglet » (web/onglet.html)
  GET  /api/onglet        réglages de cette page ([onglet] de la configuration) + photo de fond
  POST /api/fond/<action> photo de fond : precedente, suivante, pause (bascule)
  GET  /api/fond/prochaine  photo du prochain onglet, pour la précharger
  POST /api/fond/favori|exclure|supprimer  ({"id"}) favori (bascule), « ne plus voir », image locale à la Corbeille
  GET  /api/exclusions    photos exclues ; POST /api/exclusions/<id>/retirer : ne plus l'exclure
  GET  /api/images        dossier des images locales et nombre d'images ; /api/images/fichier?nom=… : une image
  POST /api/images/ouvrir ouvre ce dossier dans l'Explorateur
  GET  /api/donnees       dossiers actuels des données et des images
  POST /api/donnees/choisir|analyser|appliquer   changement d'emplacement ({"quoi", "chemin", "action"}),
                          suivi d'un redémarrage du service
  POST /api/onglet/reglages  enregistre les réglages de la page (JSON complet) ; /api/onglet/reinitialiser
  GET  /api/bureau        widget de bureau : {"mode", "verrou"} ; POST ({"mode"?, "verrou"?, "geometrie"?}) :
                          choix faits dans la vue web du mode L (vue_web.py), position et taille de sa fenêtre
  POST /api/action        lance l'action d'un contrôle ({"tache"} : seulement une action déclarée dans la
                          configuration, tâche planifiée Windows ou commande SSH, voir actions.py) ; PC et serveur
  GET  /api/onglet/pages  fichiers page.js et page.css des modules actifs ; /modules/<id>/page.js|page.css : ces fichiers
Identification des navigateurs (section [auth], voir authentification.py) ; mode « integre » seulement :
  GET  /auth/connexion    page de connexion (?suite=/chemin : page où revenir)
  POST /auth/connexion    {"utilisateur", "mot_de_passe", "suite"} → cookie de session ; /auth/deconnexion : le retire
"""
import hmac
import io
import json
import logging
import mimetypes
import os
import subprocess
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import emplacement, jetons
from .authentification import Authentification, est_local, suite_sure
from .flux import MAX_ABONNES, diffuser
from .adaptateurs import plateformes
from .registre import Requete

WEB = Path(__file__).parent / "web"
log = logging.getLogger(__name__)


def ecriture_sans_origine_permise(adresse, autorisation, jeton):
    """POST sans en-tête Origin : tout navigateur l'envoie, donc c'est un programme. Accepté depuis ce poste
    même (PC : lien des notifications, outils locaux), ou avec le jeton partagé (« Authorization: Bearer »,
    ex. le PC qui relaie une action ou une relance au serveur). Sinon, n'importe quel appareil du réseau
    pourrait lancer les actions déclarées du serveur. `jeton` : fonction qui le lit, appelée seulement
    s'il sert (sops : une ou deux secondes la première fois)."""
    if est_local(adresse):
        return True
    fourni = autorisation[7:].strip() if autorisation[:7].lower() == "bearer " else ""
    if not fourni:
        return False
    attendu = jeton()
    return bool(attendu) and hmac.compare_digest(fourni.encode(), attendu.encode())


class _Serveur(ThreadingHTTPServer):
    # Sous Windows, cette option laisserait un second programme écouter sur le même port : il ne verrait pas qu'il est déjà lancé.
    allow_reuse_address = os.name != "nt"


def creer(moteur, port, prefs=None, onglet=None, redemarrer=None, ecoute="127.0.0.1", hotes=(), page=None,
          auth=None):
    """onglet : section [onglet] de la configuration ; absente (service du serveur), pas de page « Nouvel
    onglet ». ecoute : adresse d'écoute ; hotes : noms ou adresses par lesquels on joint le service
    (en plus de 127.0.0.1 et localhost). auth : Authentification (section [auth]) ; absente : mode « integre »
    sans mot de passe, donc seuls ce poste et les porteurs du jeton sont acceptés."""
    auth = auth or Authentification()
    complet = onglet is not None
    routes = moteur.registre.routes()
    if complet:
        from .exclusions import Exclusions
        from .fonds import Fonds
        from .images_locales import ImagesLocales
        from .reglages_onglet import ReglagesOnglet
        reglages = ReglagesOnglet(moteur.dossier / "onglet.json", onglet)
        locales = ImagesLocales(onglet.get("dossier_images", r"%USERPROFILE%\Pictures\Nouvel onglet"))
        exclusions = Exclusions(moteur.dossier / "exclusions.json")
        fonds = Fonds(onglet, prefs, reglages.fond, locales, exclusions)
    from .actions import Actions
    lanceur = Actions(moteur)  # aussi sur le serveur : actions déclarées par sa configuration
    # Sujets du flux d'événements : l'état (le même que /api/etat ; « maj », l'heure de génération, ne compte
    # pas comme un changement) et, avec la page Nouvel onglet, ses réglages (onglets ouverts synchronisés).
    moteur.flux.sujet("etat", lambda: {**moteur.etat(), "theme": prefs.theme if prefs else "auto",
                                         "page": page or {}}, ignorer=("maj",))
    if complet:
        moteur.flux.sujet("onglet", lambda: {"reglages": reglages.lire()})
    noms = {"127.0.0.1", "localhost", *hotes}
    # Avec le port (accès direct) ou sans (derrière un mandataire HTTPS, ex. Caddy : Host « supervision.exemple »).
    hotes_ok = {f"{h}:{port}" for h in noms} | set(hotes)
    origines = {f"{schema}://{h}" for h in hotes_ok for schema in ("http", "https")}
    svc = moteur.service
    jeton_du_service = lambda: jetons.lire(svc.get("jeton", "SUPERVISION_JETON"), svc)  # noqa: E731

    class Gestionnaire(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # pas de journal par requête

        def _envoyer(self, code, corps, type_="application/json; charset=utf-8", cache="no-store", entetes=()):
            if isinstance(corps, (dict, list)):
                corps = json.dumps(corps, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", type_)
            self.send_header("Content-Length", str(len(corps)))
            self.send_header("Cache-Control", cache)
            for nom, valeur in entetes:
                self.send_header(nom, valeur)
            self.end_headers()
            self.wfile.write(corps)

        def _acces_refuse(self):
            """Identification (section [auth]) : ce poste, le jeton partagé, puis le mode choisi. Refus : une page
            redirige vers la connexion (mode integre), l'API répond 401 (les pages se rechargent, voir flux.js)."""
            adresse = self.client_address[0]
            if ecriture_sans_origine_permise(adresse, self.headers.get("Authorization", ""), jeton_du_service):
                return False
            if auth.identifier(adresse, self.headers):
                return False
            chemin = urllib.parse.urlsplit(self.path).path
            if auth.mode == "integre" and self.command == "GET" and not chemin.startswith("/api/"):
                cible = "/auth/connexion?suite=" + urllib.parse.quote(suite_sure(self.path), safe="")
                self._envoyer(303, b"", "text/plain", entetes=[("Location", cible)])
            elif auth.mode == "proxy":
                self._envoyer(403, {"erreur": "accès seulement par le mandataire d'identification"})
            else:
                self._envoyer(401, {"erreur": "identification requise", "connexion": "/auth/connexion"})
            return True

        def _auth_traitee(self):
            """Routes /auth/* (mode integre) ; ailleurs, refus si l'identification manque. True : réponse envoyée."""
            url = urllib.parse.urlsplit(self.path)
            if not url.path.startswith("/auth/"):
                return self._acces_refuse()
            if auth.mode != "integre":
                self._envoyer(404, {"erreur": "introuvable"})
            elif url.path == "/auth/connexion" and self.command == "GET":
                self._envoyer(200, (WEB / "connexion.html").read_bytes(), "text/html; charset=utf-8")
            elif url.path == "/auth/connexion" and self.command == "POST":
                try:
                    c = self._corps()
                except ValueError as e:
                    self._envoyer(400, {"erreur": str(e)})
                    return True
                code, message, cookie = auth.connecter(self.client_address[0], c.get("utilisateur", ""),
                                                       c.get("mot_de_passe", ""))
                if cookie:
                    self._envoyer(200, {"suite": suite_sure(c.get("suite"))}, entetes=[("Set-Cookie", cookie)])
                else:
                    self._envoyer(code, {"erreur": message})
            elif url.path == "/auth/deconnexion" and self.command == "POST":
                self._envoyer(200, {"ok": True}, entetes=[("Set-Cookie", auth.deconnecter())])
            else:
                self._envoyer(404, {"erreur": "introuvable"})
            return True

        def _hote_refuse(self):
            # Pas d'en-tête CORS : seules nos propres pages lisent l'API. Le contrôle de l'en-tête
            # Host bloque en plus le « DNS rebinding » (un site qui se ferait passer pour 127.0.0.1).
            # Pour les écritures (POST), l'en-tête Origin doit être le nôtre : un autre site ouvert dans
            # le navigateur ne peut pas ajouter ou supprimer des tâches à notre place. Sans Origin (un
            # programme) : ce poste même, ou le jeton partagé (ecriture_sans_origine_permise).
            origine = self.headers.get("Origin")
            if self.headers.get("Host") in hotes_ok and (
                    self.command == "GET" or origine in origines
                    or (origine is None and ecriture_sans_origine_permise(
                        self.client_address[0], self.headers.get("Authorization", ""), jeton_du_service))):
                return False
            self._envoyer(403, {"erreur": "hôte refusé"})
            return True

        def _corps(self, maximum=4096):
            longueur = min(int(self.headers.get("Content-Length") or 0), maximum)
            corps = json.loads(self.rfile.read(longueur) or b"{}")
            if not isinstance(corps, dict):
                raise ValueError("objet JSON attendu")
            return corps

        def _donnees(self, action):
            """Emplacement des données et des images : choisir (sélecteur Windows), analyser, appliquer."""
            try:
                c = self._corps()
                quoi = c.get("quoi")
                if quoi not in ("donnees", "images"):
                    raise ValueError("« quoi » : donnees ou images")
                actuel = moteur.dossier if quoi == "donnees" else locales.dossier
                if action == "choisir":
                    return self._envoyer(200, {"chemin": plateformes.actuelle().choisir_dossier(actuel)})
                if action == "analyser":
                    return self._envoyer(200, emplacement.analyser(quoi, c["chemin"], actuel))
                if action == "appliquer":
                    info = emplacement.analyser(quoi, c["chemin"], actuel)
                    if info.get("erreur") or info["meme"]:
                        raise ValueError(info.get("erreur") or "C'est déjà l'emplacement actuel.")
                    if quoi == "donnees":
                        if c["action"] not in ("deplacer", "utiliser", "remplacer"):
                            raise ValueError("action inconnue")
                        moteur.sauver_maintenant()  # derniers résultats écrits avant la copie
                        message = emplacement.deplacer_donnees(actuel, c["chemin"], c["action"])
                    else:
                        if c["action"] not in ("fusionner", "utiliser"):
                            raise ValueError("action inconnue")
                        message = emplacement.deplacer_images(actuel, c["chemin"], c["action"])
                    log.info("Emplacement (%s) : %s", quoi, message)
                    self._envoyer(200, {"message": message, "redemarrage": bool(redemarrer)})
                    if redemarrer:
                        threading.Timer(0.5, redemarrer).start()  # après l'envoi de la réponse
                    return
            except (KeyError, ValueError, OSError, subprocess.SubprocessError) as e:
                return self._envoyer(400, {"erreur": str(e)})
            self._envoyer(404, {"erreur": "introuvable"})

        def _route(self):
            chemin = urllib.parse.urlsplit(self.path).path
            return next((r for r in routes if r.methode == self.command
                         and (chemin.startswith(r.chemin) if r.prefixe else chemin == r.chemin)), None)

        def _traiter(self, route):
            url = urllib.parse.urlsplit(self.path)
            requete = Requete(self.command, url.path, urllib.parse.parse_qs(url.query), self.headers, self._corps)
            try:
                reponse = route.fonction(requete)
            except (KeyError, ValueError, OSError, subprocess.SubprocessError) as e:
                log.warning("%s : %s", self.path, e)
                return self._envoyer(400, {"erreur": str(e)})
            code, corps = reponse if isinstance(reponse, tuple) else (200, reponse)
            self._envoyer(code, corps)

        def _route_traitee(self):
            """Route d'un module : traitée (ou refusée) ici ; sinon False, le cœur continue, contrôle d'hôte fait."""
            route = self._route()
            if route and route.public:
                self._traiter(route)
                return True
            if self._hote_refuse() or self._auth_traitee():
                return True
            if route:
                self._traiter(route)
                return True
            return False

        def _flux(self, sujets):
            """Flux SSE : tient la connexion (un fil du service) jusqu'au départ du client."""
            connus = [s for s in dict.fromkeys(sujets) if s in moteur.flux.sources]
            if not connus:
                return self._envoyer(400, {"erreur": "sujets possibles : " + ", ".join(moteur.flux.sources)})
            if not moteur.flux.entrer():
                return self._envoyer(503, {"erreur": f"plus de {MAX_ABONNES} abonnés au flux"})
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Accel-Buffering", "no")
                self.end_headers()

                def ecrire(texte):
                    self.wfile.write(texte.encode("utf-8"))
                    self.wfile.flush()
                diffuser(moteur.flux, connus, ecrire)
            except OSError:          # client parti (onglet fermé ou masqué, veille) : fin normale
                pass
            finally:
                moteur.flux.sortir()
                self.close_connection = True

        def do_GET(self):
            if self._route_traitee():
                return
            url = urllib.parse.urlsplit(self.path)
            q = urllib.parse.parse_qs(url.query)
            if url.path == "/api/flux":
                return self._flux(",".join(q.get("sujets", ["etat"])).split(","))
            if not complet and url.path not in ("/", "/index.html", "/api/etat", "/api/historique") \
                    and not url.path.startswith("/static/"):
                return self._envoyer(404, {"erreur": "introuvable"})
            if url.path == "/api/etat":
                # theme : choix fait dans l'icône (auto / clair / sombre) ; en auto, la page suit le navigateur.
                return self._envoyer(200, {**moteur.etat(), "theme": prefs.theme if prefs else "auto",
                                           "page": page or {}})
            if url.path == "/api/historique":
                return self._envoyer(200, moteur.historique(q.get("cle", [None])[0]))
            if url.path == "/api/onglet":
                return self._envoyer(200, {"reglages": reglages.lire(), "fond_image": fonds.pour_nouvel_onglet()})
            if url.path == "/api/exclusions":
                return self._envoyer(200, exclusions.lister())
            if url.path == "/api/donnees":
                return self._envoyer(200, {"donnees": str(moteur.dossier), "images": str(locales.dossier)})
            if url.path == "/api/images":
                return self._envoyer(200, {"dossier": str(locales.dossier), "nombre": len(locales.lister())})
            if url.path == "/api/images/fichier":
                f = locales.chemin(q.get("nom", [""])[0])
                if not f:
                    return self._envoyer(404, {"erreur": "image introuvable"})
                return self._envoyer(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "image/jpeg",
                                     cache="private, max-age=86400")
            if url.path == "/api/fond/prochaine":
                return self._envoyer(200, {"photo": fonds.prochaine()})
            if url.path == "/api/bureau" and getattr(self.server, "bureau", None):
                return self._envoyer(200, self.server.bureau.etat_web())
            if url.path == "/api/onglet/pages":
                return self._envoyer(200, moteur.registre.pages())
            if url.path.startswith("/modules/"):
                ident, _, nom = url.path.removeprefix("/modules/").partition("/")
                f = moteur.registre.page_fichier(ident, nom)
                if not f:
                    return self._envoyer(404, {"erreur": "introuvable"})
                return self._envoyer(200, f.read_bytes(), ("text/javascript" if nom.endswith(".js") else "text/css") + "; charset=utf-8")
            pages = {"/": "index.html", "/index.html": "index.html", "/onglet": "onglet.html"}
            nom = pages.get(url.path) or url.path.removeprefix("/static/")
            fichier = (WEB / nom).resolve()
            if WEB.resolve() not in fichier.parents or not fichier.is_file():
                return self._envoyer(404, {"erreur": "introuvable"})
            type_ = mimetypes.guess_type(fichier.name)[0] or "application/octet-stream"
            if type_.startswith("text/") or type_ == "application/javascript":
                type_ += "; charset=utf-8"
            self._envoyer(200, fichier.read_bytes(), type_)

        def do_POST(self):
            # Corps lu d'avance : une réponse envoyée sans l'avoir lu (refus, /api/relancer) fait couper la connexion par Windows.
            longueur = int(self.headers.get("Content-Length") or 0)
            if longueur <= 1_000_000:
                self.rfile = io.BytesIO(self.rfile.read(longueur))
            if self._route_traitee():
                return
            if self.path == "/api/relancer":
                moteur.relancer()
                return self._envoyer(202, {"ok": True})
            if self.path == "/api/action":  # PC et serveur (ex. sauvegarde distante lancée en SSH)
                try:
                    return self._envoyer(202, lanceur.lancer(str(self._corps().get("tache", ""))))
                except ValueError as e:
                    return self._envoyer(400, {"erreur": str(e)})
            if not complet:
                return self._envoyer(404, {"erreur": "introuvable"})
            actions = {"/api/fond/precedente": fonds.precedente, "/api/fond/suivante": fonds.suivante,
                       "/api/fond/pause": fonds.basculer_pause}
            if self.path in actions:
                return self._envoyer(200, actions[self.path]())
            if self.path == "/api/onglet/reglages":
                longueur = int(self.headers.get("Content-Length") or 0)
                if longueur > 200_000:
                    return self._envoyer(413, {"erreur": "réglages trop volumineux"})
                try:
                    reponse = reglages.ecrire(json.loads(self.rfile.read(longueur)))
                except ValueError as e:
                    return self._envoyer(400, {"erreur": str(e)})
                moteur.flux.signaler("onglet")      # les autres onglets ouverts se mettent à jour
                return self._envoyer(200, reponse)
            # Photo affichée : favori (bascule), « ne plus voir », suppression d'une image locale.
            gestes = {"/api/fond/favori": fonds.basculer_favori, "/api/fond/exclure": fonds.exclure,
                      "/api/fond/supprimer": fonds.supprimer_locale}
            if self.path in gestes:
                try:
                    return self._envoyer(200, gestes[self.path](self._corps()["id"]))
                except (KeyError, ValueError, OSError) as e:
                    log.warning("%s : %s", self.path, e)
                    return self._envoyer(400, {"erreur": str(e)})
            if self.path.startswith("/api/exclusions/") and self.path.endswith("/retirer"):
                ident = urllib.parse.unquote(self.path.removeprefix("/api/exclusions/").removesuffix("/retirer"))
                return self._envoyer(200, exclusions.retirer(ident))
            if self.path.startswith("/api/donnees/"):
                return self._donnees(self.path.removeprefix("/api/donnees/"))
            if self.path == "/api/images/ouvrir":
                try:
                    locales.ouvrir()
                except (ValueError, OSError) as e:
                    return self._envoyer(400, {"erreur": str(e)})
                return self._envoyer(200, {"ok": True})
            if self.path == "/api/onglet/reinitialiser":
                reponse = reglages.reinitialiser()
                moteur.flux.signaler("onglet")
                return self._envoyer(200, reponse)
            if self.path == "/api/bureau" and getattr(self.server, "bureau", None):
                try:
                    return self._envoyer(200, self.server.bureau.depuis_web(self._corps()))
                except ValueError as e:
                    return self._envoyer(400, {"erreur": str(e)})
            self._envoyer(404, {"erreur": "introuvable"})

    # PC : 127.0.0.1 seulement, rien n'est exposé sur le réseau. Serveur : `ecoute` de la configuration.
    return _Serveur((ecoute, port), Gestionnaire)
