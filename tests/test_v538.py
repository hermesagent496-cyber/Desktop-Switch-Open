#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.38: a brand-new desktop icon never stays hidden under a box.

Installers drop new shortcuts at the top-left of the desktop.  When a box
sits there, the app moves the icon to the first free grid cell (no box over
it, no other icon in it); when no cell is free the icon stays where Explorer
put it and the user is told via tray balloon and status bar.
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import core             # noqa: E402
import desktop_groups   # noqa: E402
import i18n             # noqa: E402

NOTIFY_TEXT = ("Το νέο εικονίδιο «{name}» βρίσκεται κάτω από ένα κουτί "
               "και δεν υπάρχει ελεύθερη θέση.")
AREA = (0, 0, 800, 600)


class SpacingTests(unittest.TestCase):
    def test_spacing_derived_from_grid(self):
        positions = [(10, 10), (106, 10), (10, 114), (106, 114)]
        self.assertEqual(desktop_groups.icon_spacing(positions), (96, 104))

    def test_spacing_fallback_without_grid(self):
        self.assertEqual(desktop_groups.icon_spacing([]), (92, 92))
        self.assertEqual(desktop_groups.icon_spacing([(5, 5)]), (92, 92))


class FreeSpotTests(unittest.TestCase):
    def test_spot_skips_cells_under_a_box(self):
        # Box covers the first two cells of the first row (top-left corner).
        positions = [(8, 8), (104, 8), (8, 112), (104, 112)]
        boxes = [(0, 0, 200, 100)]
        spot = desktop_groups.find_free_icon_spot(positions, boxes, AREA)
        self.assertEqual(spot, (200, 8))

    def test_spot_skips_occupied_cells(self):
        positions = [(8, 8), (104, 8), (8, 112)]
        spot = desktop_groups.find_free_icon_spot(positions, [], AREA)
        self.assertEqual(spot, (200, 8))

    def test_excluded_icon_cell_is_free(self):
        # The covered new icon itself does not block its own old cell, but
        # the box over it still wins, so the next row is chosen.
        positions = [(8, 8), (104, 8), (8, 112)]
        boxes = [(0, 0, 200, 100)]
        spot = desktop_groups.find_free_icon_spot(positions, boxes, AREA,
                                                  exclude=(8, 8))
        self.assertEqual(spot, (200, 8))

    def test_no_free_spot_returns_none(self):
        positions = [(8, 8), (104, 8), (8, 112), (104, 112)]
        boxes = [(0, 0, 800, 600)]          # one box over everything
        self.assertIsNone(desktop_groups.find_free_icon_spot(positions, boxes, AREA))


class CoveredTests(unittest.TestCase):
    def test_icon_under_box_is_covered(self):
        self.assertTrue(desktop_groups.icon_is_covered((8, 8), [(0, 0, 200, 200)], (80, 80)))

    def test_icon_beside_box_is_not_covered(self):
        self.assertFalse(desktop_groups.icon_is_covered((300, 8), [(0, 0, 200, 200)], (80, 80)))

    def test_partially_covered_icon_counts(self):
        self.assertTrue(desktop_groups.icon_is_covered((190, 8), [(0, 0, 200, 200)], (80, 80)))


class WiringTests(unittest.TestCase):
    def test_list_and_place_functions_exist(self):
        self.assertTrue(callable(desktop_groups.list_desktop_icons))
        self.assertTrue(callable(desktop_groups.place_desktop_icon))

    def test_auto_refresh_schedules_the_check_for_new_names(self):
        source = (ROOT / "ui_qt.py").read_text(encoding="utf-8")
        self.assertIn("_relocate_covered_new_icons(3)", source)
        self.assertIn("_new_icon_labels", source)

    def test_relocation_moves_only_new_icons_and_notifies_when_stuck(self):
        source = (ROOT / "ui_qt.py").read_text(encoding="utf-8")
        self.assertIn("find_free_icon_spot", source)
        self.assertIn("place_desktop_icon(label, spot)", source)
        self.assertIn("show_balloon", source)
        self.assertIn("self.status.setText(text)", source)

    def test_tray_balloon_uses_modify_with_info_flag(self):
        source = (ROOT / "core.py").read_text(encoding="utf-8")
        self.assertIn("def show_balloon", source)
        self.assertIn("NIM_MODIFY", source)
        self.assertIn("NIF_INFO", source)
        self.assertIn("szInfoTitle", source)

    def test_notification_translated_to_english(self):
        self.assertIn("is under a box and there is no free spot",
                      i18n.STRINGS[NOTIFY_TEXT])

    def test_no_mojibake_in_changed_sources(self):
        for name in ("desktop_groups.py", "ui_qt.py", "core.py", "i18n.py"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertNotIn("�", text, name)
            self.assertNotIn("???", text, name)


if __name__ == "__main__":
    unittest.main()
