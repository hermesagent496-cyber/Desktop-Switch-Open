#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.30 tests: a frostier glass treatment with the orange accent intact."""
import inspect
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import core
import ui_qt


def rgba(value):
    match = re.fullmatch(r"rgba\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*([0-9.]+)\s*\)", value or "")
    return float(match.group(1)) if match else None


class FrostedGlassTests(unittest.TestCase):
    def test_version_is_530_or_later(self):
        # A release-gate assertion from 5.30: the frosted glass must remain in
        # later releases, so accept 5.30 and everything after it.
        version = tuple(int(part) for part in core.APP_VERSION.split(".")[:2])
        self.assertGreaterEqual(version, (5, 30),
                                f"APP_VERSION regressed below 5.30: {core.APP_VERSION}")

    def test_palettes_have_frost_tokens(self):
        required = {"glass_fill", "glass_fill2", "glass_edge", "glass_glow",
                    "glass_sheen", "glass_highlight"}
        for name, palette in ui_qt.App.PALETTES.items():
            missing = required - set(palette)
            self.assertFalse(missing, f"{name}: missing {sorted(missing)}")
            for key in sorted(required):
                self.assertIsNotNone(rgba(palette[key]), f"{name}.{key} is not rgba")

    def test_glass_is_frostier_than_v529(self):
        for name, palette in ui_qt.App.PALETTES.items():
            dark = name in ("dark", "navy")
            self.assertGreaterEqual(rgba(palette["glass_fill"]), 0.07 if dark else 0.74)
            self.assertGreaterEqual(rgba(palette["glass_fill2"]), 0.11 if dark else 0.84)
            self.assertGreaterEqual(rgba(palette["glass_edge"]), 0.22 if dark else 0.94)

    def test_panels_and_nav_use_frosted_gradients(self):
        source = inspect.getsource(ui_qt.App.apply_theme)
        panel = source[source.index("QFrame#panel {{"):source.index("QFrame#panel[activeDesktop")]
        self.assertIn("qlineargradient", panel)
        self.assertIn("glass_sheen", panel)
        self.assertIn("glass_highlight", panel)
        active = source[source.index('QFrame#navButton[active="true"] {{'):]
        self.assertIn("glass_sheen", active[:600])

    def test_orange_accent_is_kept(self):
        for name, palette in ui_qt.App.PALETTES.items():
            red, green, blue = (int(palette["accent"][i:i + 2], 16)
                                for i in (1, 3, 5))
            self.assertGreater(red, green, f"{name}: accent lost its orange warmth")
            self.assertGreater(green, blue, f"{name}: accent lost its orange warmth")

    def test_no_purple_theme_tokens_returned(self):
        source = Path(ui_qt.__file__).read_text(encoding="utf-8")
        for token in ("#7C5CFF", "#8b82ff", "#625df5", "#A78BFA", "#F9A8D4",
                      "124, 92, 255", "124,92,255"):
            self.assertNotIn(token, source, f"purple token returned: {token}")

    def test_native_dwm_backdrop_stays_disabled(self):
        self.assertIn("return False", inspect.getsource(ui_qt.apply_backdrop))


if __name__ == "__main__":
    unittest.main()
