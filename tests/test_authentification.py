"""Identification des navigateurs (section [auth]) : modes integre, proxy et aucune ; empreinte, sessions, limites."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from statusdots import authentification, serveur
from statusdots.authentification import Authentification, hacher, suite_sure, verifier

from .outils import CasEssai, appeler

MDP = "mot-de-passe-d-essai-assez-long"
EMPREINTE = hacher(MDP)
JETON = "j" * 32


def auth_integre(dossier=None, **autres):
    return Authentification({"mode": "integre", "utilisateur": "damien", "mot_de_passe": "env:ESSAI_EMPREINTE",
                             **autres}, dossier)


class AvecEmpreinte(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {"ESSAI_EMPREINTE": EMPREINTE, "ESSAI_JETON_SUPERVISION": JETON})
        p.start()
        self.addCleanup(p.stop)


class TestEmpreinte(unittest.TestCase):
    def test_aller_retour(self):
        self.assertTrue(EMPREINTE.startswith("scrypt$"))
        self.assertTrue(verifier(MDP, EMPREINTE))
        self.assertFalse(verifier(MDP + "x", EMPREINTE))

    def test_empreintes_differentes_pour_un_meme_mot_de_passe(self):
        self.assertNotEqual(hacher(MDP), EMPREINTE)          # sel aléatoire

    def test_empreinte_malformee(self):
        for e in ("", "scrypt$1$2", "bcrypt$a$b$c$d$e", MDP, None):
            self.assertFalse(verifier(MDP, e), e)


class TestReglages(unittest.TestCase):
    def test_mode_inconnu(self):
        with self.assertRaises(ValueError):
            Authentification({"mode": "ouvert"})

    def test_proxy_sans_mandataire(self):
        with self.assertRaises(ValueError):
            Authentification({"mode": "proxy"})

    def test_avertissements(self):
        self.assertTrue(Authentification({"mode": "aucune"}).avertissements("0.0.0.0"))
        self.assertFalse(Authentification({"mode": "aucune"}).avertissements("127.0.0.1"))
        self.assertTrue(Authentification().avertissements("0.0.0.0"))              # integre sans mot de passe
        self.assertFalse(auth_integre().avertissements("0.0.0.0"))

    def test_suite_sure(self):
        self.assertEqual(suite_sure("/onglet?x=1"), "/onglet?x=1")
        for mauvaise in ("//exemple.org/", "https://exemple.org/", "/\\exemple.org", "", None, "onglet"):
            self.assertEqual(suite_sure(mauvaise), "/", mauvaise)


class TestProxy(unittest.TestCase):
    def setUp(self):
        self.a = Authentification({"mode": "proxy", "mandataires": ["192.0.2.10", "198.51.100.0/24"]})

    def test_depuis_un_mandataire(self):
        self.assertEqual(self.a.identifier("192.0.2.10", {"Remote-User": "damien"}), "damien")
        self.assertEqual(self.a.identifier("198.51.100.7", {"Remote-User": "damien"}), "damien")
        self.assertEqual(self.a.identifier("::ffff:192.0.2.10", {"Remote-User": "damien"}), "damien")

    def test_entete_absent_ou_invalide(self):
        self.assertIsNone(self.a.identifier("192.0.2.10", {}))
        self.assertIsNone(self.a.identifier("192.0.2.10", {"Remote-User": "   "}))
        self.assertIsNone(self.a.identifier("192.0.2.10", {"Remote-User": "a b<script>"}))

    def test_en_tete_ignore_hors_mandataire(self):
        # Un appareil qui contourne le mandataire ne peut pas se déclarer lui-même.
        self.assertIsNone(self.a.identifier("203.0.113.5", {"Remote-User": "damien"}))
        self.assertIsNone(self.a.identifier("pas-une-adresse", {"Remote-User": "damien"}))

    def test_autre_nom_d_en_tete(self):
        a = Authentification({"mode": "proxy", "mandataires": ["192.0.2.10"], "entete": "X-Forwarded-User"})
        self.assertEqual(a.identifier("192.0.2.10", {"X-Forwarded-User": "damien"}), "damien")
        self.assertIsNone(a.identifier("192.0.2.10", {"Remote-User": "damien"}))


class TestIntegre(AvecEmpreinte):
    def setUp(self):
        super().setUp()
        temporaire = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temporaire.cleanup)
        self.dossier = Path(temporaire.name)
        self.a = auth_integre(self.dossier)

    @staticmethod
    def cookie(set_cookie):
        return set_cookie.split(";", 1)[0]

    def test_connexion_puis_session(self):
        code, _, sc = self.a.connecter("203.0.113.5", "damien", MDP)
        self.assertEqual(code, 200)
        for attribut in ("HttpOnly", "SameSite=Strict", "Path=/"):
            self.assertIn(attribut, sc)
        self.assertNotIn("Secure", sc)
        self.assertEqual(self.a.identifier("203.0.113.5", {"Cookie": self.cookie(sc)}), "damien")

    def test_cookie_securise(self):
        _, _, sc = auth_integre(self.dossier, cookie_securise=True).connecter("203.0.113.5", "damien", MDP)
        self.assertIn("; Secure", sc)

    def test_mauvais_identifiants(self):
        self.assertEqual(self.a.connecter("203.0.113.5", "damien", "faux")[0], 401)
        self.assertEqual(self.a.connecter("203.0.113.5", "autre", MDP)[0], 401)

    def test_cookie_falsifie_ou_absent(self):
        _, _, sc = self.a.connecter("203.0.113.5", "damien", MDP)
        valeur = self.cookie(sc)
        self.assertIsNone(self.a.identifier("x", {}))
        self.assertIsNone(self.a.identifier("x", {"Cookie": valeur[:-1] + ("0" if valeur[-1] != "0" else "1")}))
        self.assertIsNone(self.a.identifier("x", {"Cookie": "statusdots_session=damien.9999999999.abc"}))
        self.assertIsNone(self.a.identifier("x", {"Cookie": "n'importe quoi ; ;="}))

    def test_session_expiree(self):
        a = auth_integre(self.dossier, duree_session=1)
        _, _, sc = a.connecter("203.0.113.5", "damien", MDP)
        with mock.patch.object(authentification.time, "time", return_value=time.time() + 7200):
            self.assertIsNone(a.identifier("x", {"Cookie": self.cookie(sc)}))

    def test_changer_le_mot_de_passe_ferme_les_sessions(self):
        _, _, sc = self.a.connecter("203.0.113.5", "damien", MDP)
        with mock.patch.dict(os.environ, {"ESSAI_EMPREINTE": hacher("un-autre-mot-de-passe")}):
            self.assertIsNone(self.a.identifier("x", {"Cookie": self.cookie(sc)}))

    def test_cle_gardee_entre_deux_demarrages(self):
        _, _, sc = self.a.connecter("203.0.113.5", "damien", MDP)
        relance = auth_integre(self.dossier)
        self.assertEqual(relance.identifier("x", {"Cookie": self.cookie(sc)}), "damien")
        if os.name != "nt":
            self.assertEqual((self.dossier / "session.cle").stat().st_mode & 0o777, 0o600)

    def test_trop_d_essais(self):
        for _ in range(authentification.ESSAIS_MAX):
            self.assertEqual(self.a.connecter("203.0.113.5", "damien", "faux")[0], 401)
        self.assertEqual(self.a.connecter("203.0.113.5", "damien", MDP)[0], 429)   # même le bon : bloqué
        self.assertEqual(self.a.connecter("203.0.113.6", "damien", MDP)[0], 200)   # une autre adresse : non
        plus_tard = time.time() + authentification.BLOCAGE + 1
        with mock.patch.object(authentification.time, "time", return_value=plus_tard):
            self.assertEqual(self.a.connecter("203.0.113.5", "damien", MDP)[0], 200)

    def test_mot_de_passe_en_clair_refuse(self):
        with mock.patch.dict(os.environ, {"ESSAI_EMPREINTE": MDP}):
            self.assertEqual(self.a.connecter("203.0.113.5", "damien", MDP)[0], 503)

    def test_sans_mot_de_passe_configure(self):
        self.assertEqual(Authentification().connecter("203.0.113.5", "admin", "x")[0], 503)


class ServeurVuDuReseau(CasEssai, AvecEmpreinte):
    """Vrai service web ; les requêtes passent pour venir du réseau (ni ce poste ni jeton par défaut)."""

    def setUp(self):
        CasEssai.setUp(self)
        AvecEmpreinte.setUp(self)
        reel = serveur.ecriture_sans_origine_permise
        p = mock.patch.object(serveur, "ecriture_sans_origine_permise",
                              side_effect=lambda _a, aut, j: reel("203.0.113.25", aut, j))
        p.start()
        self.addCleanup(p.stop)

    def servir_avec(self, auth, **options):
        m = self.moteur(self.controle_simple())
        m.service = {"jeton": "env:ESSAI_JETON_SUPERVISION"}
        self.port = self.servir(m, auth=auth, **options)
        self.origine = {"Origin": f"http://127.0.0.1:{self.port}"}
        return self.port


class TestServeurIntegre(ServeurVuDuReseau):
    def setUp(self):
        super().setUp()
        self.servir_avec(auth_integre(self.dossier))

    def connecter(self, mdp=MDP, suite="/onglet"):
        return appeler(self.port, "POST", "/auth/connexion",
                       {"utilisateur": "damien", "mot_de_passe": mdp, "suite": suite}, self.origine)

    def test_page_redirige_vers_la_connexion(self):
        code, _ = appeler(self.port, "GET", "/")
        self.assertEqual(code, 303)

    def test_api_repond_401(self):
        code, corps = appeler(self.port, "GET", "/api/etat")
        self.assertEqual((code, corps["connexion"]), (401, "/auth/connexion"))
        self.assertEqual(appeler(self.port, "POST", "/api/relancer", {}, self.origine)[0], 401)

    def test_page_de_connexion_libre(self):
        code, corps = appeler(self.port, "GET", "/auth/connexion?suite=%2F")
        self.assertEqual(code, 200)
        self.assertIn(b"/auth/connexion", corps)

    def test_connexion_complete(self):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        import json
        c.request("POST", "/auth/connexion", json.dumps({"utilisateur": "damien", "mot_de_passe": MDP,
                                                          "suite": "//ailleurs.example/"}).encode(),
                  {**self.origine, "Content-Type": "application/json"})
        r = c.getresponse()
        corps = json.loads(r.read())
        cookie = r.getheader("Set-Cookie").split(";", 1)[0]
        c.close()
        self.assertEqual((r.status, corps["suite"]), (200, "/"))              # pas de redirection vers un autre site
        self.assertEqual(appeler(self.port, "GET", "/api/etat", entetes={"Cookie": cookie})[0], 200)
        self.assertEqual(appeler(self.port, "GET", "/", entetes={"Cookie": cookie})[0], 200)
        code, _ = appeler(self.port, "POST", "/auth/deconnexion", {}, {**self.origine, "Cookie": cookie})
        self.assertEqual(code, 200)

    def test_mauvais_mot_de_passe(self):
        self.assertEqual(self.connecter("faux")[0], 401)

    def test_connexion_depuis_un_autre_site_refusee(self):
        code, _ = appeler(self.port, "POST", "/auth/connexion", {"utilisateur": "damien", "mot_de_passe": MDP},
                          {"Origin": "https://malveillant.example"})
        self.assertEqual(code, 403)

    def test_jeton_toujours_accepte(self):
        self.assertEqual(appeler(self.port, "GET", "/api/etat",
                                 entetes={"Authorization": f"Bearer {JETON}"})[0], 200)


class TestServeurProxy(ServeurVuDuReseau):
    def setUp(self):
        super().setUp()
        # Les essais viennent de 127.0.0.1 : c'est donc lui, ici, le « mandataire ».
        self.servir_avec(Authentification({"mode": "proxy", "mandataires": ["127.0.0.1"]}),
                         hotes=["supervision.example"])

    def test_utilisateur_transmis_par_le_mandataire(self):
        entetes = {"Remote-User": "damien", "Host": "supervision.example"}   # Host sans port, comme via Caddy
        self.assertEqual(appeler(self.port, "GET", "/api/etat", entetes=entetes)[0], 200)
        code, _ = appeler(self.port, "POST", "/api/relancer", {},
                          {**entetes, "Origin": "https://supervision.example"})
        self.assertEqual(code, 202)

    def test_sans_utilisateur_refuse(self):
        self.assertEqual(appeler(self.port, "GET", "/api/etat")[0], 403)
        self.assertEqual(appeler(self.port, "GET", "/")[0], 403)

    def test_pas_de_page_de_connexion(self):
        self.assertEqual(appeler(self.port, "GET", "/auth/connexion", entetes={"Remote-User": "damien"})[0], 404)


class TestServeurAucune(ServeurVuDuReseau):
    def test_tout_est_ouvert(self):
        self.servir_avec(Authentification({"mode": "aucune"}))
        self.assertEqual(appeler(self.port, "GET", "/api/etat")[0], 200)

    def test_hote_inconnu_toujours_refuse(self):
        self.servir_avec(Authentification({"mode": "aucune"}))
        self.assertEqual(appeler(self.port, "GET", "/api/etat", entetes={"Host": "rebinding.example"})[0], 403)


class TestCePoste(CasEssai):
    def test_ce_poste_sans_identification(self):
        # Pas de simulation de réseau : 127.0.0.1 est ce poste (icône, outils locaux) et reste accepté.
        port = self.servir(self.moteur(self.controle_simple()))
        self.assertEqual(appeler(port, "GET", "/api/etat")[0], 200)


if __name__ == "__main__":
    unittest.main()
