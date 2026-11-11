"""Fraîcheur avec fichier de tentative, actions multiples avec condition, notifications persistantes (XML)."""
import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from statusdots import notification_windows
from statusdots.actions import _declarees, action_du, actions_du
from statusdots.modules.systeme import fraicheur


class TestFraicheurTentative(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dossier = Path(self.tmp.name)
        self.ok = self.dossier / "ok.txt"
        self.ok.write_text("x")
        self.element = {"nom": "Sauvegarde", "dossier": str(self.dossier), "motif": "ok.txt",
                        "orange_h": 26, "rouge_h": 50, "tentative": "tentative.json"}

    def tearDown(self):
        self.tmp.cleanup()

    def vieillir(self, heures):
        t = time.time() - heures * 3600
        os.utime(self.ok, (t, t))

    def tentative(self, statut, raisons, il_y_a_h=0, verrou=False):
        date = (datetime.now(timezone.utc) - timedelta(hours=il_y_a_h)).astimezone().isoformat(timespec="seconds")
        (self.dossier / "tentative.json").write_text(json.dumps(
            {"date": date, "statut": statut, "verrou": verrou, "raisons": raisons}, ensure_ascii=False), encoding="utf-8")

    def controler(self):
        (r,) = fraicheur.controler({"elements": [self.element]}, None)
        return r

    def test_sans_fichier_de_tentative(self):
        r = self.controler()
        self.assertEqual(r.etat, "ok")
        self.assertNotIn("Dernière tentative", r.detail)

    def test_tentative_reussie(self):
        self.tentative("ok", [])
        r = self.controler()
        self.assertEqual(r.etat, "ok")
        self.assertIn("Dernière tentative", r.detail)
        self.assertIn("réussie", r.detail)

    def test_echec_recent_passe_a_l_orange_avec_sa_raison(self):
        self.vieillir(30)
        self.tentative("echec", ["rotation : dépôt verrouillé (exécution précédente interrompue)", "autre"], verrou=True)
        r = self.controler()
        self.assertEqual(r.etat, "attention")
        self.assertTrue(r.valeur.startswith("échec le "), r.valeur)
        self.assertIn("dépôt verrouillé", r.valeur)
        self.assertIn("(+1)", r.valeur)
        self.assertTrue(r.donnees["tentative"]["verrou"])

    def test_echec_recent_garde_le_rouge(self):
        self.vieillir(60)
        self.tentative("echec", ["sauvegarde : connexion au serveur de fichiers perdue"])
        self.assertEqual(self.controler().etat, "critique")

    def test_echec_plus_ancien_que_le_succes_ignore(self):
        self.tentative("echec", ["vieux"], il_y_a_h=5)
        r = self.controler()
        self.assertEqual(r.etat, "ok")
        self.assertNotIn("échec le", r.valeur)

    def test_pas_de_tentative_recente(self):
        self.vieillir(40)
        self.tentative("ok", [], il_y_a_h=40)
        r = self.controler()
        self.assertEqual(r.etat, "attention")
        self.assertIn("la tâche n'a pas tourné", r.detail)

    def test_fichier_illisible_ignore(self):
        (self.dossier / "tentative.json").write_text("pas du json")
        self.assertEqual(self.controler().etat, "ok")


class TestActions(unittest.TestCase):
    controle = {"actions": {"Restic": [
        {"tache": "Sauvegarde", "libelle": "Lancer"},
        {"tache": "Deverrouillage", "libelle": "Déverrouiller", "si": "dépôt verrouillé"}]},
        "action": None}

    def test_condition_sauf_change_le_libelle(self):
        c = {"actions": {"R": [{"tache": "S", "libelle": "Lancer", "sauf": "verrouillé"},
                               {"tache": "S", "libelle": "Déverrouiller et relancer", "si": "verrouillé"}]}}
        self.assertEqual([a["libelle"] for a in actions_du(c, "R", {"valeur": "dépôt VERROUILLÉ"})],
                         ["Déverrouiller et relancer"])
        self.assertEqual([a["libelle"] for a in actions_du(c, "R", {"valeur": "il y a 2 h"})], ["Lancer"])

    def test_condition_si(self):
        verrouille = {"valeur": "échec le 11/11 : rotation : Dépôt verrouillé", "detail": ""}
        normal = {"valeur": "il y a 2 h", "detail": "Dernière tentative : réussie"}
        self.assertEqual([a["tache"] for a in actions_du(self.controle, "Restic", verrouille)],
                         ["Sauvegarde", "Deverrouillage"])
        self.assertEqual([a["tache"] for a in actions_du(self.controle, "Restic", normal)], ["Sauvegarde"])
        self.assertEqual(len(actions_du(self.controle, "Restic")), 2)     # sans résultat : toutes
        self.assertEqual(action_du(self.controle, "Restic", normal)["tache"], "Sauvegarde")
        self.assertIsNone(action_du(self.controle, "Autre", normal))

    def test_forme_simple_toujours_acceptee(self):
        c = {"actions": {"A": {"tache": "T"}}, "action": {"tache": "U"}}
        self.assertEqual([a["tache"] for a in actions_du(c, "A", {})], ["T"])
        self.assertEqual([a["tache"] for a in actions_du(c, "B", {})], ["U"])
        self.assertEqual(sorted(a["tache"] for a in _declarees(c)), ["T", "U"])

    def test_declarees_aplatit_les_listes(self):
        self.assertEqual(sorted(a["tache"] for a in _declarees(self.controle)), ["Deverrouillage", "Sauvegarde"])


class TestNotificationXml(unittest.TestCase):
    def test_echappement_et_boutons(self):
        x = notification_windows.xml("✖ WSL <restic>", "échec & \"verrou\"", "Supervision",
                                     [(f"B{i}", f"supervision:action/T{i}") for i in range(5)], "http://127.0.0.1:8300/")
        self.assertIn("&lt;restic&gt;", x)
        self.assertIn("échec &amp;", x)
        self.assertEqual(x.count("supervision:action/"), notification_windows.MAX_BOUTONS)
        self.assertIn('scenario="reminder"', x)
        self.assertIn('arguments="dismiss"', x)

    def test_montrer_refuse_un_groupe_douteux(self):
        with self.assertRaises(ValueError):
            notification_windows.montrer("x", "<toast/>", "a'; Remove-Item")
        with self.assertRaises(ValueError):
            notification_windows.retirer("x", "a b")

    def test_etiquette_stable_et_courte(self):
        e = notification_windows.etiquette("fraicheur/Sauvegarde (restic)")
        self.assertEqual(e, notification_windows.etiquette("fraicheur/Sauvegarde (restic)"))
        self.assertEqual(len(e), 16)


if __name__ == "__main__":
    unittest.main()
