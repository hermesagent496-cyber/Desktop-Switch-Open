#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.27 tests: Fluent-style shell, Greek navigation and a polished dark theme.

Source-level assertions intentionally lock the object names and real command
connections: the redesign must not become a set of decorative labels.
"""
import inspect
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ui_qt


class FluentShellTests(unittest.TestCase):
    def test_dark_palette_has_complete_design_tokens(self):
        dark = ui_qt.App.PALETTES["dark"]
        required = {"bg", "surface", "card", "card2", "line", "ink", "dim",
                    "accent", "accent2", "accent_ink", "field", "nav", "nav_on",
                    "good", "warn", "tile_ink", "nav_active", "nav_active_ink",
                    "nav_active_border", "badge_bg", "badge_ink", "badge_hi_bg",
                    "badge_hi_ink", "hover", "hover_ink", "radius",
                    "panel_radius", "panel_top", "ok_bg", "shadow", "input_bg",
                    "glass", "glass2", "glassline"}
        missing = required - set(dark)
        self.assertFalse(missing, f"dark palette is missing {sorted(missing)}")
        self.assertNotEqual(dark["bg"], ui_qt.App.PALETTES["light"]["bg"])
        self.assertTrue(dark["ink"].lower().startswith("#f"))

    def test_command_bar_is_wired_to_real_actions(self):
        source = inspect.getsource(ui_qt.App.build_ui)
        for needle in ("commandBar", "commandCrumb", "manual_refresh"):
            self.assertIn(needle, source, f"build_ui lost {needle}")
        # v5.32: by owner request the command bar keeps only Refresh; the
        # Boxes navigation and New box action moved out of this row.
        self.assertNotIn('set_page("desktops")', source,
                         "v5.32: Boxes button must not live in the command bar")
        self.assertNotIn("new_box_current", source,
                         "v5.32: New box button must not live in the command bar")
        self.assertTrue(hasattr(ui_qt.App, "new_box_current"))

    def test_navigation_labels_are_greek(self):
        source = inspect.getsource(ui_qt.App.build_ui)
        for label in ("Εικονίδια", "Κουτιά", "Κοινόχρηστα",
                      "Ρυθμίσεις", "Ταπετσαρία", "Πληροφορίες"):
            self.assertIn(label, source, f"Greek nav label missing: {label}")

    def test_focus_and_pressed_states_are_styled(self):
        source = inspect.getsource(ui_qt.App.apply_theme)
        self.assertIn(":focus", source)
        self.assertIn(":pressed", source)

    def test_icon_cache_work_from_v526_is_preserved(self):
        source = inspect.getsource(ui_qt)
        self.assertIn("ICON_CACHE_DIR", source)
        self.assertIn("_photo_cache_file", source)
        self.assertIn("_photo_cache_file", inspect.getsource(ui_qt.Manager.photo))

    def test_dark_theme_remains_selectable(self):
        self.assertIn("dark", ui_qt.App.THEME_ORDER)
        self.assertIn("dark", ui_qt.App.PALETTES)


if __name__ == "__main__":
    unittest.main()
