#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.29 tests: warm orange accent and translucent glass surfaces."""
import inspect
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import core
import ui_qt


def rgb(value):
    match = re.fullmatch(r"#([0-9a-fA-F]{6})", value or "")
    if not match:
        return None
    text = match.group(1)
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))


class WarmGlassThemeTests(unittest.TestCase):
    def test_version_is_529_or_later(self):
        # A release-gate assertion from 5.29: the feature must still be present
        # in later versions, so accept 5.29 and everything after it.
        version = tuple(int(part) for part in core.APP_VERSION.split(".")[:2])
        self.assertGreaterEqual(version, (5, 29),
                                f"APP_VERSION regressed below 5.29: {core.APP_VERSION}")

    def test_every_palette_has_a_warm_orange_accent(self):
        for name, palette in ui_qt.App.PALETTES.items():
            accent = rgb(palette["accent"])
            self.assertIsNotNone(accent, f"{name}: accent must be a hex colour")
            red, green, blue = accent
            self.assertGreater(red, green, f"{name}: accent is not orange")
            self.assertGreater(green, blue, f"{name}: accent is not orange")
            self.assertGreaterEqual(red, 0x8A, f"{name}: accent is too dark")

    def test_no_purple_theme_tokens_remain(self):
        source = Path(ui_qt.__file__).read_text(encoding="utf-8")
        purple = ("#7C5CFF", "#8b82ff", "#625df5", "#A78BFA", "#F9A8D4",
                  "#2A1F4A", "#302a56", "#4b4480", "#36305e", "#eeecff",
                  "#d8d4ff", "#312b73", "#eae8ff", "#F0E2FF", "#EDE3FB",
                  "124, 92, 255", "124,92,255")
        for token in purple:
            self.assertNotIn(token, source, f"purple token remains: {token}")

    def test_every_palette_has_glass_tokens(self):
        required = {"glass_fill", "glass_fill2", "glass_edge", "glass_glow"}
        for name, palette in ui_qt.App.PALETTES.items():
            missing = required - set(palette)
            self.assertFalse(missing, f"{name}: missing {sorted(missing)}")
            for key in sorted(required):
                self.assertTrue(palette[key].startswith("rgba("),
                                f"{name}.{key} must be translucent")

    def test_glass_surfaces_are_used_in_the_shell(self):
        source = inspect.getsource(ui_qt.App.apply_theme)
        for needle in ("QFrame#navRail", "QLabel#commandTitle",
                       "QFrame#panel", "QFrame#commandBar", "QFrame#statusBar",
                       "glass_fill", "glass_edge", "glass_glow",
                       "p['accent']"):
            self.assertIn(needle, source, f"glass styling lost {needle}")

    def test_brand_glow_follows_the_theme_accent(self):
        source = inspect.getsource(ui_qt.App.build_ui)
        self.assertIn("QColor(p['accent'])", source,
                      "brand glow must not be a hardcoded purple")

    def test_native_dwm_backdrop_stays_disabled(self):
        source = inspect.getsource(ui_qt.apply_backdrop)
        self.assertIn("return False", source)


if __name__ == "__main__":
    unittest.main()
