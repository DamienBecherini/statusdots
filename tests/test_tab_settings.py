"""Settings of the new tab page: initial values, saving, damaged file."""
import json

from statusdots.tab_settings import TabSettings, defaults

from .tools import CaseTrial


class Settings(CaseTrial):
    def setUp(self):
        super().setUp()
        self.file = self.folder / "tab.json"
        self.r = TabSettings(self.file, {"background": "bing", "links": [{"name": "a", "url": "https://a.exemple"}]})

    def test_initial_values_from_the_configuration(self):
        read = self.r.read()
        self.assertEqual(read["background"]["source"], "bing")
        links = next(m for m in read["modules"] if m["type"] == "links")
        self.assertEqual(links["settings"]["links"][0]["name"], "a")

    def test_initial_values_valid_without_configuration(self):
        self.assertEqual(TabSettings(self.folder / "x.json", {}).read()["css"], "")
        self.assertEqual(defaults(None)["background"]["source"], "unsplash")

    def test_saved_then_read_again(self):
        read = self.r.read()
        read["css"] = "a{}"
        self.r.write(read)
        self.assertEqual(self.r.read()["css"], "a{}")

    def test_damaged_file_restores_initial_values(self):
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

    def test_unknown_module_does_not_lose_the_layout(self):
        read = self.r.read()
        read["css"] = "keeps-me"
        read["modules"].append({"id": "gone", "type": "module-gone", "active": True, "position": "top-left"})
        self.file.write_text(json.dumps(read), encoding="utf-8")
        self.assertEqual(self.r.read()["css"], "keeps-me")
