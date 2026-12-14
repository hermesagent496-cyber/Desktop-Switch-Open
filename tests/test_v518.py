#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.18 regression tests: the card shows the ACTIVE wallpaper per monitor.

Real import graph.  COM is replaced only at wallpaper._DesktopWallpaper, the
existing seam; no module alias is patched to make a test pass.
"""
import inspect
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import core
import ui_qt
import wallpaper


DISPLAY_A = r"\\.\DISPLAY1"
DISPLAY_B = r"\\.\DISPLAY10"
HWID_A = r"\\?\DISPLAY#AUOD2A2#5&1a15d4d8&0&UID512#{e6f07b5f-ee97-4a90-b076-33f57bf4eaa7}"
HWID_B = r"\\?\DISPLAY#HPN3689#5&27806fca&0&UID4354#{e6f07b5f-ee97-4a90-b076-33f57bf4eaa7}"


def monitor(device, hwid):
    return {"device": device, "hwid": hwid, "label": device,
            "width": 1920, "height": 1080, "key": hwid or device}


class FakeCOM:
    wallpapers = {}
    fail_enter = False

    def __enter__(self):
        if self.fail_enter:
            raise OSError("fake COM unavailable")
        return self

    def __exit__(self, *exc):
        return False

    def get_wallpaper(self, monitor_id):
        return self.wallpapers.get(monitor_id, "")


class ActiveWallpaperTests(unittest.TestCase):
    def setUp(self):
        FakeCOM.wallpapers = {}
        FakeCOM.fail_enter = False
        patcher = mock.patch.object(wallpaper, "_DesktopWallpaper", FakeCOM)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_active_paths_are_keyed_by_hwid_and_aliased_by_device(self):
        FakeCOM.wallpapers = {HWID_A: r"C:\Windows\web\windows.jpg",
                              HWID_B: r"C:\Opencode projects\Desktop_switch\wallpapers\abc.jpg"}
        # Deterministic two-monitor list: the test must not depend on which
        # screens happen to be attached to the machine running the suite.
        found = [monitor(DISPLAY_A, HWID_A), monitor(DISPLAY_B, HWID_B)]
        with mock.patch.object(wallpaper, "monitors_info", lambda: found):
            active = wallpaper.active_wallpapers()
        self.assertEqual(active[HWID_A], r"C:\Windows\web\windows.jpg")
        self.assertEqual(active[HWID_B], r"C:\Opencode projects\Desktop_switch\wallpapers\abc.jpg")
        # Windows may renumber \\.\DISPLAYn after a driver change or reboot;
        # derive the names from the live monitor list instead of hardcoding.
        def device_for(hwid, fallback):
            for item in found:
                if isinstance(item, dict) and item.get("hwid") == hwid:
                    return item.get("device") or fallback
            return fallback

        self.assertEqual(active.get(device_for(HWID_A, DISPLAY_A)), active[HWID_A])
        self.assertEqual(active.get(device_for(HWID_B, DISPLAY_B)), active[HWID_B])

    def test_empty_active_path_is_kept_without_raising(self):
        FakeCOM.wallpapers = {HWID_A: ""}
        found = wallpaper.monitors_info()
        with mock.patch.object(wallpaper, "monitors_info", lambda: found):
            active = wallpaper.active_wallpapers()
        self.assertEqual(active[HWID_A], "")

    def test_com_failure_returns_empty_dict(self):
        FakeCOM.fail_enter = True
        with mock.patch.object(wallpaper, "monitors_info",
                               lambda: [monitor(DISPLAY_A, HWID_A)]):
            self.assertEqual(wallpaper.active_wallpapers(), {})

    def test_no_monitors_returns_empty_dict(self):
        with mock.patch.object(wallpaper, "monitors_info", lambda: []):
            self.assertEqual(wallpaper.active_wallpapers(), {})

    def test_real_com_reads_current_windows_wallpaper(self):
        # Live smoke: no patch on _DesktopWallpaper here.  Reading is harmless.
        active = wallpaper.active_wallpapers()
        self.assertIsInstance(active, dict)
        for path in active.values():
            self.assertIsInstance(path, str)

    # -- UI contract --------------------------------------------------------
    def test_status_reports_windows_wallpaper(self):
        text = ui_qt.App._wallpaper_status({}, True, r"C:\Windows\web\windows.jpg")
        self.assertIn("Active:", text)
        self.assertIn("Windows", text)
        self.assertIn("windows.jpg", text)
        # A private full path must not leak into the label.
        self.assertNotIn(r"C:\Windows\web", text)

    def test_status_reports_desktop_switch_wallpaper(self):
        entry = {"file": "abc1234567890abc.jpg", "kind": "file"}
        active = r"C:\Opencode projects\Desktop_switch\wallpapers\abc1234567890abc.jpg"
        text = ui_qt.App._wallpaper_status(entry, True, active)
        self.assertIn("Active:", text)
        self.assertIn("Desktop Switch", text)

    def test_disconnected_status_is_unchanged(self):
        text = ui_qt.App._wallpaper_status({"file": "x.jpg"}, False, r"C:\x.jpg")
        self.assertEqual(text, "Disconnected — settings kept")

    def test_card_and_preview_accept_active_path(self):
        self.assertIn("fallback", inspect.signature(ui_qt.App._wallpaper_preview).parameters)
        self.assertIn("active_path", inspect.signature(ui_qt.App._wallpaper_card).parameters)
        self.assertIn("active_wallpapers",
                      inspect.getsource(ui_qt.App.refresh_wallpaper_page))

    def test_config_defaults_still_intact(self):
        cfg = core._clean_config({})
        self.assertFalse(cfg["wallpapers"]["enabled"])
        self.assertEqual(cfg["wallpapers"]["sets"], {"*": {}})


if __name__ == "__main__":
    unittest.main()
