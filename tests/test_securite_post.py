"""POST sans en-tête Origin (un programme, pas un navigateur) : accepté depuis ce poste ou avec le jeton partagé ;
le PC envoie ce jeton quand il relaie une relance ou une action au serveur."""
import unittest
from unittest import mock

from statusdots import serveur
from statusdots.modules.relais import postes

from .outils import CasEssai, appeler

JETON = "j" * 32


class TestRegle(unittest.TestCase):
    def permis(self, adresse, autorisation=""):
        return serveur.ecriture_sans_origine_permise(adresse, autorisation, lambda: JETON)

    def test_ce_poste_sans_jeton(self):
        for a in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
            self.assertTrue(self.permis(a), a)

    def test_reseau_sans_jeton_refuse(self):
        self.assertFalse(self.permis("203.0.113.25"))
        self.assertFalse(self.permis("203.0.113.25", "Bearer "))
        self.assertFalse(self.permis("203.0.113.25", "Bearer mauvais"))

    def test_reseau_avec_jeton(self):
        self.assertTrue(self.permis("203.0.113.25", f"Bearer {JETON}"))
        self.assertTrue(self.permis("203.0.113.25", f"bearer {JETON}"))

    def test_jeton_du_service_introuvable(self):
        self.assertFalse(serveur.ecriture_sans_origine_permise("203.0.113.25", f"Bearer {JETON}", lambda: None))

    def test_jeton_lu_seulement_s_il_sert(self):
        lu = mock.Mock(return_value=JETON)
        serveur.ecriture_sans_origine_permise("127.0.0.1", "", lu)
        serveur.ecriture_sans_origine_permise("203.0.113.25", "", lu)
        lu.assert_not_called()


class TestServeurVuDuReseau(CasEssai):
    """Le service écoute sur 127.0.0.1 pendant les essais : on lui fait croire que la requête vient du réseau."""

    def setUp(self):
        super().setUp()
        self.m = self.moteur(self.controle_simple())
        self.m.service = {"jeton": "env:ESSAI_JETON_SUPERVISION"}
        self.port = self.servir(self.m)
        p = mock.patch.dict("os.environ", {"ESSAI_JETON_SUPERVISION": JETON})
        p.start()
        self.addCleanup(p.stop)
        reseau = mock.patch.object(serveur, "ecriture_sans_origine_permise",
                                   side_effect=lambda _a, aut, j: serveur_reel("203.0.113.25", aut, j))
        reseau.start()
        self.addCleanup(reseau.stop)

    def test_relance_sans_jeton_refusee(self):
        self.assertEqual(appeler(self.port, "POST", "/api/relancer", {})[0], 403)
        self.assertEqual(appeler(self.port, "POST", "/api/action", {"tache": "x"})[0], 403)

    def test_relance_avec_jeton_acceptee(self):
        code, _ = appeler(self.port, "POST", "/api/relancer", {}, {"Authorization": f"Bearer {JETON}"})
        self.assertEqual(code, 202)

    def test_lecture_exige_identification(self):
        # Section [auth] : sans session ni jeton, un navigateur du réseau ne lit plus l'état (voir test_authentification).
        self.assertEqual(appeler(self.port, "GET", "/api/etat")[0], 401)
        self.assertEqual(appeler(self.port, "GET", "/api/etat", entetes={"Authorization": f"Bearer {JETON}"})[0], 200)


serveur_reel = serveur.ecriture_sans_origine_permise


class TestLePCEnvoieLeJeton(unittest.TestCase):
    def test_relance_et_action_relayees(self):
        distant = {"url": "http://203.0.113.198:8300", "jeton": "env:ESSAI_JETON_SUPERVISION"}
        with mock.patch.dict("os.environ", {"ESSAI_JETON_SUPERVISION": JETON}), \
                mock.patch.object(postes, "json_api") as api, mock.patch.object(postes.time, "sleep"):
            postes.relancer_serveurs(mock.Mock(), [distant])
            self.assertEqual(api.call_args.args[1], {"Authorization": f"Bearer {JETON}"})
            moteur = mock.MagicMock()
            moteur.resultats = {"r": {"source": 0, "donnees": {"action_serveur": {"tache": "T"}}}}
            moteur.controles = [distant]
            postes.relayer_action(moteur, "T")
            self.assertEqual(api.call_args.args[1], {"Authorization": f"Bearer {JETON}"})


if __name__ == "__main__":
    unittest.main()
