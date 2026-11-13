"""Réglages de la page Nouvel onglet : valeurs de départ, enregistrement, fichier abîmé."""
import json

from statusdots.tab_settings import TabSettings, defaults

from .tools import CaseTrial


class Settings(CaseTrial):
    def setUp(self):
        super().setUp()
        self.file = self.folder / "tab.json"
        self.r = TabSettings(self.file, {"background": "bing", "links": [{"name": "a", "url": "https://a.exemple"}]})

    def test_initial_values_taken_of_configuration(self):
        read = self.r.read()
        self.assertEqual(read["background"]["source"], "bing")
        links = next(m for m in read["modules"] if m["type"] == "links")
        self.assertEqual(links["settings"]["links"][0]["name"], "a")

    def test_initial_no_configuration_valid(self):
        self.assertEqual(TabSettings(self.folder / "x.json", {}).read()["css"], "")
        self.assertEqual(defaults(None)["background"]["source"], "unsplash")

    def test_save_reread(self):
        read = self.r.read()
        read["css"] = "a{}"
        self.r.write(read)
        self.assertEqual(self.r.read()["css"], "a{}")

    def test_file_damaged_restores_initial_values(self):
        self.file.write_text("pas du JSON", encoding="utf-8")
        self.assertEqual(self.r.read()["background"]["source"], "bing")

    def test_position_unknown_refused(self):
        read = self.r.read()
        read["modules"][0]["position"] = "elsewhere"
        with self.assertRaises(ValueError):
            self.r.write(read)

    def test_settings_too_large_refused(self):
        read = self.r.read()
        read["css"] = "x" * 200_001
        with self.assertRaises(ValueError):
            self.r.write(read)

    def test_module_unknown_done_not_lose_layout(self):
        read = self.r.read()
        read["css"] = "keeps-me"
        read["modules"].append({"id": "gone", "type": "module-gone", "active": True, "position": "top-left"})
        self.file.write_text(json.dumps(read), encoding="utf-8")
        self.assertEqual(self.r.read()["css"], "keeps-me")
