"""API du service web, en vrai HTTP : routes, sécurité, modes PC (page Nouvel onglet) et serveur.

Sert de référence au découpage en modules : ces réponses ne doivent pas changer.
"""
from unittest import mock

from statusdots import serveur
from statusdots.modules import connexion, relais, service_local, taches
from statusdots.modules.connexion.service import Connexion
from statusdots.modules.taches.service import Taches
from statusdots.modules.relais.postes import Postes
from statusdots.preferences import Preferences

from .outils import CasEssai, appeler, resultat


class ModePC(CasEssai):
    def setUp(self):
        super().setUp()
        self.controle.resultats = [resultat("attention")]
        self.m = self.moteur(self.controle_simple())
        self.m._executer(0)
        onglet = {"fond": "aucun", "dossier_images": str(self.dossier / "images")}
        self.prefs = Preferences(self.dossier / "preferences.json")
        self.routes.extend(service_local.routes({}) + taches.routes(Taches(self.dossier / "taches.json")) + connexion.routes(Connexion()))
        self.port = self.servir(self.m, prefs=self.prefs, onglet=onglet)

    def get(self, chemin, **k):
        return appeler(self.port, "GET", chemin, **k)

    def post(self, chemin, corps=None, **k):
        return appeler(self.port, "POST", chemin, corps if corps is not None else {}, **k)

    def test_pages_et_fichiers(self):
        for chemin in ("/", "/index.html", "/onglet", "/static/onglet.js", "/static/style.css", "/static/vendor/feather.min.js"):
            self.assertEqual(self.get(chemin)[0], 200, chemin)

    def test_on_ne_sort_pas_du_dossier_web(self):
        for chemin in ("/static/../serveur.py", "/static/..%2Fserveur.py", "/inconnu"):
            self.assertEqual(self.get(chemin)[0], 404, chemin)

    def test_etat(self):
        code, e = self.get("/api/etat")
        self.assertEqual(code, 200)
        self.assertLessEqual({"global", "hote", "maj", "groupes", "theme", "page"}, set(e))
        c = e["groupes"][0]["controles"][0]
        self.assertLessEqual({"cle", "titre", "etat", "valeur", "detail", "note", "perime", "mesure", "fiche"}, set(c))

    def test_relance(self):
        self.m.prochain[0] = 9e12
        self.assertEqual(self.post("/api/relancer")[0], 202)
        self.assertEqual(self.m.prochain[0], 0.0)

    def test_historique(self):
        self.m._detecter_changements()
        code, h = self.get("/api/historique?cle=essai/un")
        self.assertEqual((code, h[0]["a"]), (200, "attention"))

    def test_action_non_declaree_refusee(self):
        self.assertEqual(self.post("/api/action", {"tache": "format C:"})[0], 400)

    # --- page Nouvel onglet ---------------------------------------------------------------------------

    def test_reglages_de_la_page(self):
        code, d = self.get("/api/onglet")
        self.assertEqual(code, 200)
        self.assertIn("reglages", d)
        self.assertIn("fond_image", d)

    def test_reglages_enregistres_puis_reinitialises(self):
        _, d = self.get("/api/onglet")
        r = d["reglages"]
        r["css"] = ".x { color: red }"
        self.assertEqual(self.post("/api/onglet/reglages", r)[0], 200)
        self.assertEqual(self.get("/api/onglet")[1]["reglages"]["css"], ".x { color: red }")
        self.assertEqual(self.post("/api/onglet/reinitialiser")[1]["css"], "")

    def test_reglages_invalides_refuses(self):
        self.assertEqual(self.post("/api/onglet/reglages", {"modules": "non"})[0], 400)

    def test_taches(self):
        _, liste = self.post("/api/taches", {"texte": "  acheter   du pain "})
        self.assertEqual([t["texte"] for t in liste], ["acheter du pain"])
        ident = liste[0]["id"]
        self.assertTrue(self.post(f"/api/taches/{ident}", {"fait": True})[1][0]["fait"])
        self.assertEqual(self.post(f"/api/taches/{ident}", {"texte": ""})[1], [])

    def test_suppression_de_tache(self):
        _, liste = self.post("/api/taches", {"texte": "a"})
        self.assertEqual(self.post(f"/api/taches/{liste[0]['id']}/supprimer")[1], [])

    def test_connexion(self):
        with mock.patch.object(Connexion, "etat", return_value={"etat": "ok", "ms": 12}):
            self.assertEqual(self.get("/api/connexion")[1], {"etat": "ok", "ms": 12})

    def test_images_donnees_exclusions(self):
        self.assertEqual(self.get("/api/images")[1]["nombre"], 0)
        self.assertEqual(self.get("/api/donnees")[1]["donnees"], str(self.dossier))
        self.assertEqual(self.get("/api/exclusions")[1], [])

    def test_image_hors_du_dossier_refusee(self):
        self.assertEqual(self.get("/api/images/fichier?nom=../preferences.json")[0], 404)

    def test_services(self):
        self.assertEqual(self.get("/api/services")[1], [])
        self.assertEqual(self.post("/api/services/inconnu/demarrer")[0], 404)

    # --- protections ---------------------------------------------------------------------------------

    def test_autre_hote_refuse(self):
        self.assertEqual(self.get("/api/etat", entetes={"Host": "attaquant.exemple"})[0], 403)

    def test_ecriture_depuis_un_autre_site_refusee(self):
        self.assertEqual(self.post("/api/relancer", entetes={"Origin": "https://attaquant.exemple"})[0], 403)

    def test_ecriture_depuis_notre_page_acceptee(self):
        origine = f"http://127.0.0.1:{self.port}"
        self.assertEqual(self.post("/api/relancer", entetes={"Origin": origine})[0], 202)


class UneSeuleInstance(CasEssai):
    def test_le_port_d_une_instance_en_marche_est_refuse(self):
        m = self.moteur()
        port = self.servir(m)
        with self.assertRaises(OSError):
            serveur.creer(m, port).server_close()

    def test_le_port_se_reprend_apres_l_arret(self):
        m = self.moteur()
        premier = serveur.creer(m, 0)
        port = premier.server_address[1]
        premier.server_close()
        serveur.creer(m, port).server_close()


class IAAbsente(CasEssai):
    def test_ia_absente_le_dit(self):
        m = self.moteur()
        port = self.servir(m, prefs=Preferences(self.dossier / "p.json"),
                           onglet={"fond": "aucun", "dossier_images": str(self.dossier / "images")})
        self.assertEqual(appeler(port, "GET", "/api/ia")[0], 404)   # le traducteur échoue tout de suite


class ModeServeur(CasEssai):
    def setUp(self):
        super().setUp()
        self.controle.resultats = [resultat("ok")]
        self.m = self.moteur(self.controle_simple())
        self.m._executer(0)
        self.postes = Postes(self.m)
        self.routes.extend(relais.routes(self.m, self.postes, "le-jeton"))
        self.port = self.servir(self.m, hotes=("supervision",))

    def test_seules_les_routes_du_serveur_existent(self):
        self.assertEqual(appeler(self.port, "GET", "/api/etat")[0], 200)
        self.assertEqual(appeler(self.port, "GET", "/")[0], 200)
        for chemin in ("/onglet", "/api/onglet", "/api/taches", "/api/ia", "/api/services"):
            self.assertEqual(appeler(self.port, "GET", chemin)[0], 404, chemin)
        self.assertEqual(appeler(self.port, "POST", "/api/taches", {"texte": "a"})[0], 404)

    def test_hote_declare_accepte(self):
        self.assertEqual(appeler(self.port, "GET", "/api/etat", entetes={"Host": f"supervision:{self.port}"})[0], 200)

    def test_battement_exige_le_jeton(self):
        corps = {"poste": "pc", "resume": {"global": "ok"}}
        self.assertEqual(appeler(self.port, "POST", "/api/battement", corps)[0], 401)
        self.assertEqual(appeler(self.port, "POST", "/api/battement", corps,
                                 {"Authorization": "Bearer faux"})[0], 401)

    def test_battement_accepte_renvoie_l_etat(self):
        code, e = appeler(self.port, "POST", "/api/battement", {"poste": "pc", "resume": {"global": "ok"}},
                          {"Authorization": "Bearer le-jeton"})
        self.assertEqual(code, 200)
        self.assertIn("groupes", e)
        self.assertIn("pc", self.postes.battements)

    def test_battement_ne_depend_pas_de_l_en_tete_host(self):
        code, _ = appeler(self.port, "POST", "/api/battement", {"poste": "pc"},
                          {"Authorization": "Bearer le-jeton", "Host": "10.0.0.1:8300"})
        self.assertEqual(code, 200)
