"""PC abonné au flux du serveur : état reçu en direct, contrôles « distant » relancés, pas de requête entre deux
signes de vie, retour au signe de vie quand le flux est coupé."""
import io
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from statusdots.flux import lire_sse
from statusdots.modules.relais import distant
from statusdots.modules.relais.abonnement import Abonnement

from .outils import CasEssai, resultat


class TestLecture(unittest.TestCase):
    def test_lire_sse(self):
        recus = []
        brut = b'retry: 5000\n\nid: 1\nevent: etat\ndata: {"global":"ok"}\n\n: ping\n\nevent: etat\ndata: {"a":\ndata: 1}\n\n'
        self.assertEqual(lire_sse(io.BytesIO(brut), lambda e, d: recus.append((e, d))), 5)
        self.assertEqual(recus, [("etat", {"global": "ok"}), ("ping", None), ("etat", {"a": 1})])


class TestAbonnementReel(CasEssai):
    """Un vrai service local joue le serveur ; l'abonnement doit recevoir son état puis ses changements."""

    def test_etat_recu_puis_change(self):
        self.controle.resultats = [resultat("ok")]
        serveur = self.moteur(self.controle_simple())
        serveur._executer(0)
        port = self.servir(serveur)
        recus = threading.Event()
        a = Abonnement(f"http://127.0.0.1:{port}", lambda: "jeton", recus.set)
        a.demarrer()
        self.addCleanup(a.arreter)
        self.assertTrue(recus.wait(5))
        self.assertTrue(a.frais())
        self.assertEqual(a.etat["global"], "ok")
        recus.clear()
        self.controle.resultats = [resultat("critique")]
        serveur._executer(0)
        self.assertTrue(recus.wait(5))
        self.assertEqual(a.etat["global"], "critique")

    def test_serveur_injoignable(self):
        a = Abonnement("http://127.0.0.1:1", lambda: None, lambda: None)
        with mock.patch.object(a.arret, "wait", side_effect=lambda _t: a.arret.set()):
            a._boucle()
        self.assertFalse(a.frais())
        self.assertIn("Error", a.erreur)


class TestDistant(unittest.TestCase):
    P = {"url": "http://192.0.2.1:8300", "jeton": "env:ESSAI_JETON", "intervalle": 120}
    ETAT = {"hote": "serveur", "global": "ok", "maj": "x",
            "groupes": [{"nom": "Proxmox", "controles": [{"cle": "pve/cpu", "titre": "CPU", "etat": "ok", "valeur": "3 %"}]}]}

    def ctx(self, abonnement=None):
        moteur = SimpleNamespace(resume_local=lambda: {}, abonnements_serveur={})
        if abonnement:
            moteur.abonnements_serveur["http://192.0.2.1:8300"] = abonnement
        return SimpleNamespace(moteur=moteur, secrets=SimpleNamespace(lire=lambda *_: "jeton"))

    def test_flux_frais_pas_de_requete_avant_le_signe_de_vie(self):
        ab = SimpleNamespace(frais=lambda: True, etat=self.ETAT, connecte=True, erreur=None)
        ctx = self.ctx(ab)
        with mock.patch.object(distant, "json_api", return_value=self.ETAT) as api:
            distant.controler(self.P, ctx)          # premier passage : signe de vie dû
            self.assertEqual(api.call_count, 1)
            res = distant.controler(self.P, ctx)    # relancé par le flux : rien à envoyer
            self.assertEqual(api.call_count, 1)
            self.assertIn("en direct", res[0].detail)
            self.assertEqual([r.cle for r in res], ["distant/serveur", "distant/pve/cpu"])
            ctx.moteur.battements_envoyes[self.P["url"]] = time.time() - 200
            distant.controler(self.P, ctx)          # intervalle passé : signe de vie
            self.assertEqual(api.call_count, 2)

    def test_flux_coupe_signe_de_vie_a_chaque_passage(self):
        ab = SimpleNamespace(frais=lambda: False, etat=None, connecte=False, erreur="injoignable")
        ctx = self.ctx(ab)
        with mock.patch.object(distant, "json_api", return_value=self.ETAT) as api:
            ctx.moteur.battements_envoyes = {self.P["url"]: time.time()}
            res = distant.controler(self.P, ctx)
            self.assertEqual(api.call_count, 1)
            self.assertIn("flux du serveur coupé", res[0].detail)


if __name__ == "__main__":
    unittest.main()
