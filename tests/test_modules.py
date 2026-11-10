"""Chargeur de modules : découverte sans import, activation, modules cassés, modules externes, modules réels."""
import sys
import textwrap
import time
from pathlib import Path

from statusdots import registre
from statusdots.modele import Indisponible
from statusdots.moteur import Moteur
from statusdots.ports import Controle

from .outils import CasEssai, appeler, resultat

RACINE = Path(__file__).resolve().parent.parent


def attendre(moteur, condition):
    import threading
    arret = threading.Event()
    t = threading.Thread(target=moteur.boucle, args=(arret,), daemon=True)
    t.start()
    limite = time.monotonic() + 15
    try:
        while time.monotonic() < limite:
            e = moteur.etat()
            if condition(e):
                return e
            time.sleep(0.05)
        raise AssertionError(f"état attendu non atteint : {e}")
    finally:
        arret.set()
        moteur.reveil.set()
        t.join(timeout=15)


class Externes(CasEssai):
    def setUp(self):
        super().setUp()
        self.racine = self.dossier / "modules"

    def ecrire(self, ident, code, toml=""):
        d = self.racine / ident
        d.mkdir(parents=True)
        (d / "module.toml").write_text(toml or f'id = "{ident}"\nnom = "{ident}"\napi = 1\ncontroles = ["{ident}"]\n', encoding="utf-8")
        (d / "__init__.py").write_text(textwrap.dedent(code), encoding="utf-8")

    def config(self, *types, **autres):
        return {"modules": {"chemins": [str(self.racine)]},
                "controle": [{"type": t, "nom": t, "titre": t, "groupe": "G", "intervalle": 60} for t in types], **autres}

    BON = """
        from types import SimpleNamespace
        from statusdots.modele import Resultat
        def controler(p, ctx):
            return [Resultat(f"{ctx.id}/1", "T", "ok", str(ctx.config.get("v", "sans")))]
        def creer(ctx):
            return {"controles": {ctx.id: SimpleNamespace(controler=controler)}}
    """

    def valeur_de(self, moteur):
        e = attendre(moteur, lambda e: e["groupes"])
        return e["groupes"][0]["controles"][0]

    def test_module_externe_avec_sa_section(self):
        self.ecrire("mod_a", self.BON)
        c = self.valeur_de(Moteur(self.config("mod_a", mod_a={"v": "section"}), self.dossier))
        self.assertEqual((c["etat"], c["valeur"]), ("ok", "section"))

    def test_module_casse_donne_une_pastille_grise_et_laisse_les_autres(self):
        self.ecrire("mod_casse", "raise RuntimeError('boum')\n")
        self.ecrire("mod_bon", self.BON)
        m = Moteur(self.config("mod_casse", "mod_bon"), self.dossier)
        e = attendre(m, lambda e: sum(len(g["controles"]) for g in e["groupes"]) == 2)
        par_titre = {c["titre"]: c for g in e["groupes"] for c in g["controles"]}
        self.assertEqual(par_titre["T"]["etat"], "ok")
        self.assertEqual(par_titre["mod_casse"]["etat"], "inconnu")
        self.assertIn("boum", par_titre["mod_casse"]["valeur"])

    def test_module_inutile_jamais_importe(self):
        self.ecrire("mod_inutile", "raise RuntimeError('boum')\n")
        self.ecrire("mod_bon", self.BON)
        r = Moteur(self.config("mod_bon"), self.dossier).registre
        self.assertNotIn("mod_inutile", r.erreurs)
        self.assertNotIn("statusdots_module_mod_inutile", sys.modules)

    def test_section_seule_active_le_module(self):
        self.ecrire("mod_section", self.BON)
        r = Moteur(self.config(mod_section={}), self.dossier).registre
        self.assertIn("mod_section", r.controles)

    def test_autre_api_refusee(self):
        self.ecrire("mod_api", self.BON, 'id = "mod_api"\napi = 99\ncontroles = ["mod_api"]\n')
        with self.assertRaisesRegex(Indisponible, "API 99"):
            Moteur(self.config("mod_api"), self.dossier).registre.controle("mod_api")

    def test_autre_systeme_refuse_sans_importer(self):
        autre = "linux" if registre.nom_plateforme() != "linux" else "windows"
        self.ecrire("mod_sys", "raise RuntimeError('importé à tort')\n", f'id = "mod_sys"\napi = 1\ncontroles = ["mod_sys"]\nplateformes = ["{autre}"]\n')
        with self.assertRaisesRegex(Indisponible, "seulement"):
            Moteur(self.config("mod_sys"), self.dossier).registre.controle("mod_sys")

    def test_type_inconnu(self):
        with self.assertRaisesRegex(Indisponible, "inconnu"):
            Moteur(self.config("nexiste_pas"), self.dossier).registre.controle("nexiste_pas")

    def test_toml_illisible_ignore(self):
        d = self.racine / "mauvais"
        d.mkdir(parents=True)
        (d / "module.toml").write_text("ceci n'est pas du toml", encoding="utf-8")
        self.assertNotIn("mauvais", registre.decouvrir([self.racine]))

    def test_double_garde_le_premier(self):
        self.ecrire("systeme", self.BON)
        self.assertTrue(registre.decouvrir([self.racine])["systeme"].interne)

    def test_dossier_absent_toleré(self):
        self.assertIn("systeme", registre.decouvrir([self.dossier / "absent"]))


    AVEC_ROUTES = """
        from statusdots.registre import Route
        import builtins
        builtins.journal_essai = []
        def creer(ctx):
            def lire(req):
                return {"chemin": req.chemin, "q": req.parametres.get("q", [""])[0]}
            def ecrire(req):
                return 201, req.corps()
            def casse(req):
                raise ValueError("refusé")
            return {"routes": [Route("GET", "/api/m", lire), Route("POST", "/api/m/", ecrire, prefixe=True),
                               Route("GET", "/api/casse", casse), Route("GET", "/api/ouverte", lire, public=True)],
                    "demarrer": lambda: builtins.journal_essai.append("demarrer"),
                    "arreter": lambda redemarrage: builtins.journal_essai.append(("arreter", redemarrage))}
    """

    def test_routes_d_un_module(self):
        self.ecrire("mod_r", self.AVEC_ROUTES)
        port = self.servir(Moteur(self.config(mod_r={}), self.dossier))
        self.assertEqual(appeler(port, "GET", "/api/m?q=x"), (200, {"chemin": "/api/m", "q": "x"}))
        self.assertEqual(appeler(port, "POST", "/api/m/a", {"v": 1}), (201, {"v": 1}))
        code, corps = appeler(port, "GET", "/api/casse")
        self.assertEqual((code, corps["erreur"]), (400, "refusé"))

    def test_seule_une_route_publique_echappe_au_controle_d_hote(self):
        self.ecrire("mod_r", self.AVEC_ROUTES)
        port = self.servir(Moteur(self.config(mod_r={}), self.dossier))
        autre = {"Host": "attaquant.exemple"}
        self.assertEqual(appeler(port, "GET", "/api/m", entetes=autre)[0], 403)
        self.assertEqual(appeler(port, "GET", "/api/ouverte", entetes=autre)[0], 200)
        self.assertEqual(appeler(port, "POST", "/api/m/a", {}, {"Origin": "https://attaquant.exemple"})[0], 403)

    def test_demarrer_et_arreter(self):
        import builtins
        self.ecrire("mod_r", self.AVEC_ROUTES)
        r = Moteur(self.config(mod_r={}), self.dossier).registre
        self.assertEqual(builtins.journal_essai, [])
        r.demarrer()
        r.arreter(True)
        self.assertEqual(builtins.journal_essai, ["demarrer", ("arreter", True)])

    def test_arret_en_echec_n_empeche_pas_les_autres(self):
        code = """
            from statusdots.registre import Route
            def creer(ctx):
                def arreter(_r):
                    raise RuntimeError("boum")
                return {"arreter": arreter}
        """
        self.ecrire("mod_a1", code)
        self.ecrire("mod_b1", self.AVEC_ROUTES)
        import builtins
        Moteur(self.config(mod_a1={}, mod_b1={}), self.dossier).registre.arreter(False)
        self.assertEqual(builtins.journal_essai, [("arreter", False)])


class Relais(CasEssai):
    def test_distant_active_la_relance_et_le_relais_d_actions(self):
        config = {"controle": [{"type": "distant", "url": "http://127.0.0.1:1", "intervalle": 60}]}
        m = Moteur(config, self.dossier)
        self.assertEqual((len(m.sur_relance_complete), len(m.relais_actions)), (1, 1))
        self.assertTrue(m._relaie("distant"))
        self.assertIsNone(m.relais_actions[0]("tâche inconnue"))

    def test_serveur_sans_distant_sans_relance(self):
        m = Moteur({"controle": [{"type": "battement", "postes": [], "intervalle": 60}]}, self.dossier)
        self.assertEqual((m.sur_relance_complete, m.relais_actions), ([], []))
        self.assertFalse(m._relaie("battement"))

    def test_resume_sans_les_resultats_relayes(self):
        m = self.moteur(self.controle_simple(type="autre"), self.controle_simple())
        m.registre.types["autre"].RELAIE = True
        self.autre_controle.resultats = [resultat("critique", cle="relaye")]
        self.controle.resultats = [resultat("ok", cle="local")]
        m._executer(0)
        m._executer(1)
        self.assertEqual(m.resume_local()["nombre"], 1)


class ModulesDePage(CasEssai):
    def servir_page(self):
        m = Moteur({"onglet": {}, "controle": []}, self.dossier)
        return m, self.servir(m, onglet={"fond": "aucun", "dossier_images": str(self.dossier / "images")})

    def test_modules_de_page_actifs_avec_la_page(self):
        _, port = self.servir_page()
        ids = {p["id"] for p in appeler(port, "GET", "/api/onglet/pages")[1]}
        self.assertEqual(ids, {"heure", "meteo", "liens", "taches", "connexion"})

    def test_fichiers_servis(self):
        _, port = self.servir_page()
        for chemin in ("/modules/heure/page.js", "/modules/taches/page.js", "/modules/taches/page.css"):
            self.assertEqual(appeler(port, "GET", chemin)[0], 200, chemin)

    def test_autres_fichiers_refuses(self):
        _, port = self.servir_page()
        for chemin in ("/modules/heure/__init__.py", "/modules/heure/module.toml", "/modules/heure/../registre.py",
                       "/modules/ia_locale/page.js", "/modules/inconnu/page.js"):
            self.assertEqual(appeler(port, "GET", chemin)[0], 404, chemin)

    def test_sans_page_aucun_module_de_page(self):
        r = Moteur({"controle": []}, self.dossier).registre
        self.assertEqual((r.pages(), r.routes()), ([], []))

    def test_chaque_page_declare_son_type(self):
        for ident, type_ in (("heure", "heure"), ("meteo", "meteo"), ("liens", "liens"), ("taches", "taches"),
                             ("connexion", "connexion"), ("service_local", "service")):
            texte = (RACINE / "statusdots" / "modules" / ident / "page.js").read_text(encoding="utf-8")
            self.assertIn(f'type: "{type_}"', texte)
            self.assertIn("rendre(el", texte)


