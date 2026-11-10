"""Réglages de la page Nouvel onglet : valeurs de départ, enregistrement, fichier abîmé."""
import json

from statusdots.reglages_onglet import ReglagesOnglet, defauts

from .outils import CasEssai


class Reglages(CasEssai):
    def setUp(self):
        super().setUp()
        self.fichier = self.dossier / "onglet.json"
        self.r = ReglagesOnglet(self.fichier, {"fond": "bing", "liens": [{"nom": "a", "url": "https://a.exemple"}]})

    def test_valeurs_de_depart_tirees_de_la_configuration(self):
        lu = self.r.lire()
        self.assertEqual(lu["fond"]["source"], "bing")
        liens = next(m for m in lu["modules"] if m["type"] == "liens")
        self.assertEqual(liens["reglages"]["liens"][0]["nom"], "a")

    def test_departs_sans_configuration_valides(self):
        self.assertEqual(ReglagesOnglet(self.dossier / "x.json", {}).lire()["css"], "")
        self.assertEqual(defauts(None)["fond"]["source"], "unsplash")

    def test_enregistrement_relu(self):
        lu = self.r.lire()
        lu["css"] = "a{}"
        self.r.ecrire(lu)
        self.assertEqual(self.r.lire()["css"], "a{}")

    def test_fichier_abime_redonne_les_valeurs_de_depart(self):
        self.fichier.write_text("pas du JSON", encoding="utf-8")
        self.assertEqual(self.r.lire()["fond"]["source"], "bing")

    def test_position_inconnue_refusee(self):
        lu = self.r.lire()
        lu["modules"][0]["position"] = "ailleurs"
        with self.assertRaises(ValueError):
            self.r.ecrire(lu)

    def test_reglages_trop_volumineux_refuses(self):
        lu = self.r.lire()
        lu["css"] = "x" * 200_001
        with self.assertRaises(ValueError):
            self.r.ecrire(lu)

    def test_module_inconnu_ne_fait_pas_perdre_la_disposition(self):
        lu = self.r.lire()
        lu["css"] = "garde-moi"
        lu["modules"].append({"id": "disparu", "type": "module-disparu", "actif": True, "position": "haut-gauche"})
        self.fichier.write_text(json.dumps(lu), encoding="utf-8")
        self.assertEqual(self.r.lire()["css"], "garde-moi")
