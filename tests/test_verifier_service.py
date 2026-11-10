"""Vérificateur du contrat « service local »."""
import unittest

from statusdots.verifier_service import verifier_decompte, verifier_forme

BON = {"etat": "pret", "contrat": 1, "service": "s", "occupe": False, "activite": "",
       "inactivite": {"delai_s": 3600, "restant_s": 1800.0}}


def echecs(d):
    return [m for ok, m in verifier_forme(d) if not ok]


class Forme(unittest.TestCase):
    def test_reponse_conforme(self):
        self.assertEqual(echecs(BON), [])

    def test_occupe_sans_decompte(self):
        self.assertEqual(echecs({**BON, "occupe": True, "inactivite": {"delai_s": 3600, "restant_s": None}}), [])

    def test_sans_arret_automatique(self):
        self.assertEqual(echecs({**BON, "inactivite": {"delai_s": 0, "restant_s": None}}), [])

    def test_reste_travail_facultatif(self):
        self.assertEqual(echecs({**BON, "reste_travail_s": 720}), [])
        self.assertEqual(echecs({**BON, "reste_travail_s": None}), [])
        self.assertEqual(len(echecs({**BON, "reste_travail_s": "bientôt"})), 1)

    def test_ancien_format_refuse(self):
        self.assertGreaterEqual(len(echecs({"ok": True})), 4)

    def test_occupe_avec_decompte_refuse(self):
        self.assertEqual(len(echecs({**BON, "occupe": True})), 1)

    def test_occupe_doit_etre_booleen(self):
        self.assertIn("« occupe » est un booléen", echecs({**BON, "occupe": "non"}))


class Decompte(unittest.TestCase):
    def lecture(self, restant):
        return {"inactivite": {"restant_s": restant}}

    def test_le_temps_restant_diminue(self):
        self.assertTrue(verifier_decompte(self.lecture(100), self.lecture(97), 3)[0])

    def test_sante_qui_relance_le_delai_detectee(self):
        self.assertFalse(verifier_decompte(self.lecture(100), self.lecture(100), 3)[0])
