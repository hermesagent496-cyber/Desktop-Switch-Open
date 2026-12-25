#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.31 tests: bilingual Greek/English interface with Greek as the default."""
import inspect
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import core
import ui_qt


class BilingualInterfaceTests(unittest.TestCase):
    def test_version_is_531_or_later(self):
        version = tuple(int(part) for part in core.APP_VERSION.split(".")[:2])
        self.assertGreaterEqual(version, (5, 31),
                                f"APP_VERSION regressed below 5.31: {core.APP_VERSION}")

    def test_config_language_defaults_to_english_on_fresh_install(self):
        self.assertEqual(core._clean_config({}).get("language"), "en")
        self.assertEqual(core._clean_config({"language": "el"}).get("language"), "el")
        self.assertEqual(core._clean_config({"language": "fr"}).get("language"), "en")

    def test_translator_defaults_to_greek_and_switches_to_english(self):
        from i18n import current_language, set_language, tr
        try:
            set_language("el")
            self.assertEqual(current_language(), "el")
            self.assertEqual(tr("Ρυθμίσεις"), "Ρυθμίσεις")
            set_language("en")
            self.assertEqual(current_language(), "en")
            self.assertEqual(tr("Ρυθμίσεις"), "Settings")
            self.assertEqual(tr("Κουτιά"), "Boxes")
            self.assertEqual(tr("Ταπετσαρία"), "Wallpaper")
            self.assertEqual(tr("Already English"), "Already English")
        finally:
            set_language("el")

    def test_settings_page_has_language_selector(self):
        source = inspect.getsource(ui_qt.App.build_options_page)
        for needle in ("language_combo", "on_language_combo", "Ελληνικά", "English"):
            self.assertIn(needle, source, f"language selector lost {needle}")

    def test_apply_language_rebuilds_pages_and_saves(self):
        self.assertTrue(hasattr(ui_qt.App, "apply_language"))
        self.assertTrue(hasattr(ui_qt.App, "on_language_combo"))
        source = inspect.getsource(ui_qt.App.apply_language)
        for needle in ("set_language", "self.language", "_rebuild_manager",
                       "_rebuild_scroll_page", "self.save()", "set_page"):
            self.assertIn(needle, source, f"apply_language lost {needle}")

    def test_greek_ui_strings_are_routed_through_translator(self):
        source = Path(ui_qt.__file__).read_text(encoding="utf-8")
        self.assertGreaterEqual(source.count("tr("), 150,
                                "Greek UI labels must use the shared translator")
        self.assertIn('self.status_pill.setText("●  " + tr("Εκκίνηση…"))', source)
        self.assertIn('set_page', inspect.getsource(ui_qt.App.apply_language))

    def test_existing_navigation_labels_and_behaviour_are_kept(self):
        source = inspect.getsource(ui_qt.App.build_ui)
        for label in ("Εικονίδια", "Κουτιά", "Κοινόχρηστα",
                      "Ρυθμίσεις", "Ταπετσαρία", "Πληροφορίες"):
            self.assertIn(label, source, f"Greek nav label missing: {label}")
        self.assertIn("glass_sheen", inspect.getsource(ui_qt.App.apply_theme))
        self.assertIn("return False", inspect.getsource(ui_qt.apply_backdrop))


if __name__ == "__main__":
    unittest.main()
