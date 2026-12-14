#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.32: heal box icon lists from disk and hide stale boxes fast on desktop switch."""
import inspect
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import core
import ui_qt


class BoxIconRepairTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # Keep synthetic repairs out of the real application log.
        patcher = mock.patch.object(core, "log", lambda message: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = Path(self.tmp.name)
        self.folder = self.root / "a1b2c3d4e5"
        self.folder.mkdir(parents=True)
        (self.folder / "Beta.lnk").write_text("x", encoding="utf-8")
        (self.folder / "Alpha.lnk").write_text("x", encoding="utf-8")
        self.desktop = "AAAAAAAA-0000-0000-0000-000000000001"
        self.config = {"groups": {self.desktop: [
            {"id": "a1b2c3d4e5", "name": "Ai", "items": []},
        ]}}

    def test_empty_box_with_files_is_restored_from_its_own_folder(self):
        self.assertTrue(core.repair_box_items(self.config, groups_root=self.root))
        group = self.config["groups"][self.desktop][0]
        self.assertEqual(group["items"], ["Alpha.lnk", "Beta.lnk"])

    def test_repair_is_idempotent(self):
        core.repair_box_items(self.config, groups_root=self.root)
        self.assertFalse(core.repair_box_items(self.config, groups_root=self.root))

    def test_partially_filled_box_is_left_alone(self):
        self.config["groups"][self.desktop][0]["items"] = ["Alpha.lnk"]
        self.assertFalse(core.repair_box_items(self.config, groups_root=self.root))
        self.assertEqual(self.config["groups"][self.desktop][0]["items"],
                         ["Alpha.lnk"])

    def test_box_without_folder_is_not_invented(self):
        self.config["groups"][self.desktop][0]["id"] = "missing-folder"
        self.assertFalse(core.repair_box_items(self.config, groups_root=self.root))
        self.assertEqual(self.config["groups"][self.desktop][0]["items"], [])

    def test_empty_folder_stays_empty(self):
        (self.root / "empty-box").mkdir()
        self.config["groups"][self.desktop][0]["id"] = "empty-box"
        self.assertFalse(core.repair_box_items(self.config, groups_root=self.root))
        self.assertEqual(self.config["groups"][self.desktop][0]["items"], [])


class DesktopSwitchResponsivenessTests(unittest.TestCase):
    def test_watcher_detects_desktop_change_quickly(self):
        self.assertLessEqual(core.POLL_SECONDS, 0.2,
                             "stale boxes stay visible for a whole watcher interval")

    def test_pump_hides_boxes_before_wallpaper_and_icon_sync(self):
        source = inspect.getsource(ui_qt.App.pump)
        desktop_branch = source.find('if kind == "desktop"')
        self.assertGreaterEqual(desktop_branch, 0)
        show = source.find("self.show_groups()", desktop_branch)
        wallpaper = source.find("self._wallpaper_settings()", desktop_branch)
        apply_current = source.find("self.apply_current()", desktop_branch)
        self.assertGreaterEqual(show, 0, "desktop event must refresh boxes")
        self.assertLess(show, wallpaper, "hide old boxes before wallpaper work")
        self.assertLess(show, apply_current, "hide old boxes before icon sync")


if __name__ == "__main__":
    unittest.main()
