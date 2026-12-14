import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt6.QtWidgets import QApplication

import ui_qt


class ComboPopupStyleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.source = (ROOT / "ui_qt.py").read_text(encoding="utf-8")

    def test_popup_view_rule_present(self):
        self.assertIn("QComboBox QAbstractItemView", self.source)
        self.assertIn("selection-background-color", self.source)
        self.assertIn("selection-color", self.source)

    def test_popup_rule_uses_palette_tokens(self):
        i = self.source.index("QComboBox QAbstractItemView")
        seg = self.source[i:i + 400]
        self.assertIn("background:", seg)
        self.assertIn("color: {p['ink']}", seg)
        self.assertIn("border: 1px solid {p['line']}", seg)

    def test_all_palettes_have_popup_tokens(self):
        for name, p in ui_qt.App.PALETTES.items():
            for key in ("ink", "line", "accent", "accent_ink"):
                self.assertIn(key, p, f"{name} missing {key}")
            self.assertTrue("input_bg" in p or "surface" in p, name)

    def test_no_replacement_chars(self):
        self.assertNotIn("\ufffd", self.source)


if __name__ == "__main__":
    unittest.main()
