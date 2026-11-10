"""Alertes par e-mail : quand on prévient, et ce qui part (l'envoi SMTP lui-même est remplacé)."""
from unittest import mock

from statusdots.alertes import Alertes

from .outils import CasEssai, resultat

CONF = {"smtp": "smtp.exemple", "utilisateur": "moi@exemple", "destinataires": ["toi@exemple"], "delai_s": 3600}


class Declenchement(CasEssai):
    def preparer(self, **options):
        self.m = self.moteur(self.controle_simple(**options))
        self.a = Alertes(CONF, self.m)
        self.m.ecouteurs.append(self.a.ecouteur)
        self.addCleanup(lambda: self.a.minuterie and self.a.minuterie.cancel())

    def mesurer(self, etat):
        self.controle.resultats = [resultat(etat, groupe="Groupe")]
        self.m._executer(0)
        self.m._detecter_changements()

    def envoyer(self):
        if self.a.minuterie:
            self.a.minuterie.cancel()
        with mock.patch.object(self.a, "_smtp") as smtp:
            self.a.envoyer()
        return smtp

    def test_premiere_mesure_ne_previent_pas(self):
        self.preparer()
        self.mesurer("critique")
        self.assertEqual(self.a.attente, [])

    def test_passage_au_rouge_envoie_un_mail(self):
        self.preparer()
        self.mesurer("ok")
        self.mesurer("critique")
        sujet, texte = self.envoyer().call_args.args
        self.assertTrue(sujet.startswith("[Supervision] 🔴 Groupe : Un"))
        self.assertIn("État global : critique.", texte)

    def test_orange_ne_previent_pas_par_defaut(self):
        self.preparer()
        self.mesurer("ok")
        self.mesurer("attention")
        self.assertEqual(self.a.attente, [])

    def test_alerter_du_controle_remplace_les_etats(self):
        self.preparer(alerter=["attention", "critique"])
        self.mesurer("ok")
        self.mesurer("attention")
        self.assertEqual(len(self.a.attente), 1)

    def test_controle_sans_alerte_ne_previent_pas(self):
        self.preparer(alerte=False)
        self.mesurer("ok")
        self.mesurer("critique")
        self.assertEqual(self.a.attente, [])

    def test_panne_terminee_avant_l_envoi_tient_sur_une_ligne(self):
        self.preparer()
        self.mesurer("ok")
        self.mesurer("critique")
        self.mesurer("ok")
        sujet, _ = self.envoyer().call_args.args
        self.assertIn("rétabli", sujet)

    def test_retour_coupe_par_le_controle(self):
        self.preparer(retour=False)
        self.mesurer("ok")
        self.mesurer("critique")
        self.envoyer()
        self.mesurer("ok")
        self.assertEqual(self.a.attente, [])

    def sites(self, etat, valeur, nombre=3):
        self.controle.resultats = [resultat(etat, cle=f"s/{i}", titre=f"site{i}", valeur=valeur, groupe="Sites",
                                            detail=f"site{i}.fr : la box répond à sa place") for i in range(nombre)]
        self.m._executer(0)
        self.m._detecter_changements()

    def test_panne_commune_a_plusieurs_sites_sur_une_ligne(self):
        self.preparer()
        self.sites("ok", "répond")
        self.sites("critique", "bloqué par la box")
        sujet, texte = self.envoyer().call_args.args
        self.assertIn("Sites : 3 éléments — bloqué par la box", sujet)
        self.assertNotIn("(+", sujet)
        self.assertEqual(texte.count("🔴"), 1)
        self.assertIn("site0, site1, site2", texte)
        self.assertEqual(texte.count("la box répond à sa place"), 1)

    def test_retour_commun_sur_une_ligne(self):
        self.preparer()
        self.sites("ok", "répond")
        self.sites("critique", "panne")
        self.envoyer()
        self.controle.resultats = [resultat("ok", cle=f"s/{i}", titre=f"site{i}", valeur=f"répond en {i} ms", groupe="Sites") for i in range(3)]
        self.m._executer(0)
        self.m._detecter_changements()
        _, texte = self.envoyer().call_args.args
        self.assertIn("Sites : 3 éléments rétablis", texte)
        self.assertEqual(texte.count("🟢"), 1)

    def test_panne_terminee_commune_sur_une_ligne(self):
        self.preparer()
        self.sites("ok", "répond")
        self.sites("critique", "bloqué par la box")
        self.sites("ok", "répond")
        _, texte = self.envoyer().call_args.args
        self.assertEqual(texte.count("🔴→🟢"), 1)
        self.assertIn("bloqué par la box du", texte)
        self.assertIn("3 éléments rétablis", texte)

    def test_valeurs_differentes_gardent_leur_ligne(self):
        self.preparer()
        self.sites("ok", "répond", 2)
        self.controle.resultats = [resultat("critique", cle="s/0", titre="site0", valeur="HTTP 500", groupe="Sites"),
                                   resultat("critique", cle="s/1", titre="site1", valeur="HTTP 404", groupe="Sites")]
        self.m._executer(0)
        self.m._detecter_changements()
        sujet, texte = self.envoyer().call_args.args
        self.assertIn("(+1)", sujet)
        self.assertEqual(texte.count("🔴"), 2)

    def test_echec_d_envoi_garde_l_alerte_sur_disque(self):
        self.preparer()
        self.mesurer("ok")
        self.mesurer("critique")
        self.a.minuterie.cancel()
        with mock.patch.object(self.a, "_smtp", side_effect=OSError("coupé")):
            self.a.envoyer()
        self.assertEqual(len(self.a.attente), 1)
        self.assertTrue((self.dossier / "alertes-attente.json").exists())
        self.assertEqual(len(Alertes(CONF, self.m).attente), 1)
