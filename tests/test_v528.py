#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.28 tests: a richer Fluent navigation rail with real, keyboard-usable items."""
import inspect
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ui_qt


class NavigationRailTests(unittest.TestCase):
    def test_nav_item_is_a_real_interactive_widget(self):
        self.assertTrue(hasattr(ui_qt, "NavItem"))
        source = inspect.getsource(ui_qt.NavItem)
        self.assertIn("clicked = pyqtSignal()", source)
        self.assertIn("def mousePressEvent", source)
        self.assertIn("def keyPressEvent", source)
        self.assertIn("StrongFocus", source)

    def test_build_ui_has_no_hero_and_two_line_nav_items(self):
        source = inspect.getsource(ui_qt.App.build_ui)
        for needle in ("navHero", "hero_version", "hero_tag"):
            self.assertNotIn(needle, source, f"removed hero still present: {needle}")
        self.assertIn("app_subtitle", source)
        self.assertIn('setObjectName("subTitle")', source)
        self.assertIn('setObjectName("commandTitle")', source)
        self.assertIn("NavItem(glyph, label, hint)", source)
        item_source = inspect.getsource(ui_qt.NavItem)
        for needle in ("navIcon", "navTitle", "navHint", "navArrow"):
            self.assertIn(needle, item_source, f"navigation detail missing: {needle}")

    def test_theme_styles_the_new_navigation_parts(self):
        source = inspect.getsource(ui_qt.App.apply_theme)
        for needle in ("QLabel#commandTitle", "QFrame#navButton[active=\"true\"]",
                       "QLabel#navIcon", "QLabel#navTitle", "QLabel#navHint"):
            self.assertIn(needle, source, f"theme lost navigation styling: {needle}")

    def test_all_palettes_have_navigation_tokens(self):
        required = {"nav_item", "nav_item_active", "nav_item_ink", "nav_item_dim",
                    "nav_hero_from", "nav_hero_to"}
        for name, palette in ui_qt.App.PALETTES.items():
            missing = required - set(palette)
            self.assertFalse(missing, f"{name} palette is missing {sorted(missing)}")

    def test_greek_navigation_labels_are_still_present(self):
        source = inspect.getsource(ui_qt.App.build_ui)
        for label in ("Εικονίδια", "Κουτιά", "Κοινόχρηστα",
                      "Ρυθμίσεις", "Ταπετσαρία", "Πληροφορίες"):
            self.assertIn(label, source, f"Greek nav label missing: {label}")


if __name__ == "__main__":
    unittest.main()
