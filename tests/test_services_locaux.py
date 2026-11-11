"""Services locaux : états vus par le module « Service local »."""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from statusdots.ports import ServiceGere
import time

from statusdots.modules.service_local import routes
from statusdots.modules.service_local.service import ServiceLocal, creer, etats
from statusdots.registre import Requete

from .outils import CasEssai, port_libre


class Repond200(BaseHTTPRequestHandler):
    corps = b""

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(self.corps)

    def log_message(self, *_):
        pass


CONTRAT = {"etat": "pret", "contrat": 1, "service": "s", "occupe": True, "activite": "lot 3/22", "reste_travail_s": 720,
           "inactivite": {"delai_s": 3600, "restant_s": None}}


class Etats(CasEssai):
    def service_repondant(self, corps=b""):
        gestionnaire = type("Reponse", (Repond200,), {"corps": corps})
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), gestionnaire)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return self.service(sante=f"http://127.0.0.1:{httpd.server_port}/api/sante")

    def test_respecte_le_port(self):
        self.assertIsInstance(self.service(), ServiceGere)

    def test_contrat_lu(self):
        e = self.service_repondant(json.dumps(CONTRAT).encode()).etat()
        self.assertEqual((e["etat"], e["occupe"], e["activite"], e["reste_travail_s"]), ("pret", True, "lot 3/22", 720))
        self.assertEqual(e["inactivite"]["delai_s"], 3600)

    def test_chargement_vu_comme_demarrage(self):
        e = self.service_repondant(json.dumps({**CONTRAT, "etat": "chargement"}).encode()).etat()
        self.assertEqual(e["etat"], "demarrage")

    def test_service_sans_contrat_reste_pret(self):
        for corps in (b'{"ok": true}', b"<html>", b"[1, 2]", b""):
            e = self.service_repondant(corps).etat()
            self.assertEqual((e["etat"], e["occupe"], e["activite"], e["inactivite"]), ("pret", None, "", None), corps)

    def test_arret_propre_garde_arrete_et_permet_de_relancer(self):
        s = self.lancer_et_attendre(0)
        self.assertEqual(s.etat()["message"], "")
        self.assertIn(s.demarrer()["etat"], ("demarrage", "arrete"))

    def service(self, commande=None, **autres):
        url = f"http://127.0.0.1:{port_libre()}/"
        p = {"id": "essai", "url": url, "commande": commande or [sys.executable, "-c", "pass"], **autres}
        s = ServiceLocal(p, self.dossier)
        self.addCleanup(self.terminer, s)
        return s

    @staticmethod
    def terminer(s):
        if s.processus and s.processus.poll() is None:
            s.processus.kill()
            s.processus.wait(timeout=30)

    def lancer_et_attendre(self, code):
        s = self.service([sys.executable, "-c", f"print('fin du programme'); raise SystemExit({code})"])
        s.demarrer()
        s.processus.wait(timeout=30)
        return s

    def test_arrete_tant_que_rien_n_a_ete_lance(self):
        self.assertEqual(self.service().etat()["etat"], "arrete")

    def test_pret_quand_la_sante_repond(self):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Repond200)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        s = self.service(sante=f"http://127.0.0.1:{httpd.server_port}/api/sante")
        self.assertEqual(s.etat()["etat"], "pret")

    def test_demarrage_tant_que_le_processus_ne_repond_pas(self):
        s = self.service([sys.executable, "-c", "import time; time.sleep(60)"])
        self.assertEqual(s.demarrer()["etat"], "demarrage")

    def test_arret_sur_erreur_donne_le_journal(self):
        e = self.lancer_et_attendre(3).etat()
        self.assertEqual(e["etat"], "erreur")
        self.assertIn("code 3", e["message"])
        self.assertIn("fin du programme", e["journal"])

    def test_arret_propre_n_est_pas_une_erreur(self):
        self.assertEqual(self.lancer_et_attendre(0).etat()["etat"], "arrete")

    def test_programme_introuvable_refuse(self):
        with self.assertRaisesRegex(ValueError, "introuvable"):
            self.service(["programme-qui-n-existe-pas-du-tout"]).demarrer()

    def test_double_demarrage_refuse(self):
        s = self.service([sys.executable, "-c", "import time; time.sleep(60)"])
        s.demarrer()
        with self.assertRaisesRegex(ValueError, "déjà"):
            s.demarrer()

    def test_creation_depuis_la_configuration(self):
        p = {"id": "a", "url": "http://127.0.0.1:1/", "commande": ["x"]}
        self.assertEqual(list(creer({"service_local": [p]}, self.dossier)), ["a"])
        self.assertEqual(creer({}, self.dossier), {})


class Rapidite(CasEssai):
    """Un service arrêté ne doit pas faire attendre la page (Windows met ~2 s à refuser une connexion locale)."""

    def service(self, ident, url):
        return ServiceLocal({"id": ident, "url": url, "commande": [sys.executable, "-c", "pass"]}, self.dossier)

    def test_service_arrete_vu_vite(self):
        t = time.perf_counter()
        self.assertEqual(self.service("a", f"http://127.0.0.1:{port_libre()}/").etat()["etat"], "arrete")
        self.assertLess(time.perf_counter() - t, 1)

    def test_etats_en_parallele_dans_l_ordre(self):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Repond200)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        liste = [self.service("arrete1", f"http://127.0.0.1:{port_libre()}/"),
                 self.service("pret", f"http://127.0.0.1:{httpd.server_port}/"),
                 self.service("arrete2", f"http://127.0.0.1:{port_libre()}/")]
        t = time.perf_counter()
        self.assertEqual([(e["id"], e["etat"]) for e in etats(liste)],
                         [("arrete1", "arrete"), ("pret", "pret"), ("arrete2", "arrete")])
        self.assertLess(time.perf_counter() - t, 1.5)

    def test_routes_liste_seule_et_un_service(self):
        services = {"a": self.service("a", f"http://127.0.0.1:{port_libre()}/")}
        r = {(x.methode, x.chemin): x.fonction for x in routes(services)}
        req = lambda chemin, params=None: Requete("GET", chemin, params or {}, {}, None)
        self.assertEqual(r[("GET", "/api/services")](req("/api/services", {"etat": ["0"]})),
                         [{"id": "a", "nom": "a", "url": services["a"].p["url"]}])
        self.assertEqual(r[("GET", "/api/services/")](req("/api/services/a"))["etat"], "arrete")
        self.assertEqual(r[("GET", "/api/services/")](req("/api/services/inconnu"))[0], 404)
