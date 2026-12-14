#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Header redesign (variant 3): compact two-line identity in the title bar,
no hero card in the rail, large page title, orange refresh, readable pill."""
import inspect
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import i18n
import ui_qt

ROOT = Path(__file__).resolve().parents[1]


class HeaderRedesignTests(unittest.TestCase):
    def test_title_bar_has_two_line_identity(self):
        source = inspect.getsource(ui_qt.App.build_ui)
        self.assertIn("self.app_subtitle", source)
        self.assertIn('setObjectName("subTitle")', source)
        self.assertIn('tr(" · Όλα τοπικά")', source)
        self.assertIn("bar.setFixedHeight(54)", source)

    def test_nav_hero_card_is_gone(self):
        source = inspect.getsource(ui_qt.App.build_ui)
        for needle in ("navHero", "hero_version", "hero_tag"):
            self.assertNotIn(needle, source, f"old hero still present: {needle}")
        relabel = inspect.getsource(ui_qt.App._relabel_shell)
        self.assertNotIn("hero_version", relabel)
        self.assertIn("self.app_subtitle.setText", relabel)

    def test_big_page_title_and_orange_refresh(self):
        source = inspect.getsource(ui_qt.App.build_ui)
        self.assertIn('self.command_title.setObjectName("commandTitle")', source)
        self.assertIn('QLabel(tr("Εικονίδια"))', source)
        self.assertIn('self.command_refresh.setObjectName("primaryButton")', source)
        page_source = inspect.getsource(ui_qt.App.set_page)
        self.assertIn("self.command_title.setText(labels[key])", page_source)
        self.assertIn('self.command_crumb.setText(tr("Χώρος εργασίας"))', page_source)

    def test_styles_big_title_and_readable_pill(self):
        source = inspect.getsource(ui_qt.App.apply_theme)
        self.assertIn("QLabel#commandTitle", source)
        self.assertIn("font-size: 20px", source)
        start = source.index("QLabel#statusPill {{")
        segment = source[start:start + 400]
        self.assertIn("color: {p['ink']}", segment)
        self.assertIn("font-weight: 700", segment)

    def test_translation_and_clean_text(self):
        self.assertEqual(i18n.STRINGS.get(" · Όλα τοπικά"), " · All local")
        for name in ("ui_qt.py", "i18n.py"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertNotIn("\ufffd", text, f"replacement char in {name}")
            self.assertNotIn("???", text, f"corruption marker in {name}")


if __name__ == "__main__":
    unittest.main()
