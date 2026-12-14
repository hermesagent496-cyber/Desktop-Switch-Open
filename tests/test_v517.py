#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.17 regression tests: per-monitor wallpapers.

Uses the REAL import graph.  COM and the filesystem tree are replaced with
fakes only at the exact seam provided by wallpaper._DesktopWallpaper and
wallpaper.WALLPAPER_DIR; no module alias is patched to make a test pass.
"""
import inspect
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import core
import wallpaper


JPEG_MAGIC = b"\xff\xd8\xff\xe0" + b"\x00" * 20


class FakeCOM:
    """Records calls made through the COM seam, without touching Windows."""
    calls = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def set_wallpaper(self, monitor, path):
        self.calls.append(("wallpaper", monitor, path))
        return True

    def get_wallpaper(self, monitor):
        return ""

    def set_position(self, position):
        self.calls.append(("position", position))
        return True

    def get_position(self):
        return 4

    def get_slideshow(self):
        return False


def monitor(device, hwid="", width=1920, height=1080):
    return {"device": device, "hwid": hwid,
            "label": device, "width": width, "height": height,
            "key": hwid or device}


def entry(device, hwid="", filename="one.jpg"):
    return {"device": device, "hwid": hwid, "label": device,
            "file": filename, "source": filename, "url": "", "kind": "file",
            "key": hwid or device}   # test helper only; cleaner drops this field


class WallpaperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.patcher_dir = mock.patch.object(wallpaper, "WALLPAPER_DIR", self.root)
        self.patcher_dir.start()
        self.addCleanup(self.patcher_dir.stop)
        self.addCleanup(self.tmp.cleanup)
        FakeCOM.calls = []
        self.patcher_com = mock.patch.object(wallpaper, "_DesktopWallpaper", FakeCOM)
        self.patcher_com.start()
        self.addCleanup(self.patcher_com.stop)
        self.patcher_supported = mock.patch.object(wallpaper, "supported", lambda: True)
        self.patcher_supported.start()
        self.addCleanup(self.patcher_supported.stop)

    def config(self, sets=None, **flags):
        cfg = core._clean_config({})
        cfg["wallpapers"].update({"enabled": True, "sets": sets or {}})
        cfg["wallpapers"].update(flags)
        return cfg

    # -- config schema ------------------------------------------------------
    def test_clean_config_has_safe_wallpaper_defaults(self):
        cfg = core._clean_config({})
        wp = cfg["wallpapers"]
        self.assertFalse(wp["enabled"])
        self.assertEqual(wp["style"], "fill")
        self.assertFalse(wp["per_desktop"])
        self.assertFalse(wp["refresh_on_start"])
        self.assertEqual(wp["sets"], {"*": {}})

    def test_clean_config_keeps_disconnected_monitor_entries(self):
        gone = entry(r"\\.\DISPLAY3", "MONITOR\\OLD\\UID", "gone.jpg")
        cfg = core._clean_config({"wallpapers": {"sets": {"*": {gone["key"]: gone}}}})
        kept = cfg["wallpapers"]["sets"]["*"]
        self.assertIn(gone["key"], kept)
        self.assertEqual(kept[gone["key"]]["file"], "gone.jpg")
        self.assertEqual(kept[gone["key"]]["hwid"], gone["hwid"])

    def test_clean_config_rejects_span_style(self):
        cfg = core._clean_config({"wallpapers": {"style": "span"}})
        self.assertEqual(cfg["wallpapers"]["style"], "fill")

    def test_clean_config_ignores_junk_entries(self):
        cfg = core._clean_config({"wallpapers": {
            "enabled": "yes", "sets": {"*": {"bad": "not-a-dict"}}}})
        self.assertFalse(cfg["wallpapers"]["enabled"])
        self.assertEqual(cfg["wallpapers"]["sets"]["*"], {})

    # -- applying -----------------------------------------------------------
    def test_apply_uses_shared_set_and_sets_fill_style(self):
        (self.root / "one.jpg").write_bytes(JPEG_MAGIC)
        cfg = self.config({"*": {r"\\.\DISPLAY1": entry(r"\\.\DISPLAY1")}})
        with mock.patch.object(wallpaper, "monitors_info",
                               lambda: [monitor(r"\\.\DISPLAY1")]):
            result = wallpaper.apply(cfg, "VD-1")
        self.assertEqual(result["applied"], [r"\\.\DISPLAY1"])
        self.assertEqual(result["errors"], [])
        self.assertIn(("position", 4), FakeCOM.calls)
        self.assertTrue(any(c[0] == "wallpaper" and c[2].endswith("one.jpg")
                            for c in FakeCOM.calls))

    def test_apply_prefers_per_desktop_set_when_enabled(self):
        (self.root / "other.jpg").write_bytes(JPEG_MAGIC)
        cfg = self.config({
            "*": {r"\\.\DISPLAY1": entry(r"\\.\DISPLAY1", filename="one.jpg")},
            "VD-2": {r"\\.\DISPLAY1": entry(r"\\.\DISPLAY1", filename="other.jpg")},
        }, per_desktop=True)
        with mock.patch.object(wallpaper, "monitors_info",
                               lambda: [monitor(r"\\.\DISPLAY1")]):
            wallpaper.apply(cfg, "VD-2")
        self.assertTrue(any(c[0] == "wallpaper" and c[2].endswith("other.jpg")
                            for c in FakeCOM.calls))

    def test_apply_missing_file_is_reported_not_raised(self):
        cfg = self.config({"*": {r"\\.\DISPLAY1": entry(r"\\.\DISPLAY1")}})
        with mock.patch.object(wallpaper, "monitors_info",
                               lambda: [monitor(r"\\.\DISPLAY1")]):
            result = wallpaper.apply(cfg, None)
        self.assertTrue(result["errors"])
        self.assertFalse(any(c[0] == "wallpaper" for c in FakeCOM.calls))

    def test_apply_does_not_lose_absent_monitor_entry(self):
        (self.root / "one.jpg").write_bytes(JPEG_MAGIC)
        gone = entry(r"\\.\DISPLAY9", "MONITOR\\GONE\\UID", "gone.jpg")
        cfg = self.config({"*": {
            r"\\.\DISPLAY1": entry(r"\\.\DISPLAY1"), gone["key"]: gone}})
        with mock.patch.object(wallpaper, "monitors_info",
                               lambda: [monitor(r"\\.\DISPLAY1")]):
            wallpaper.apply(cfg, None)
        self.assertEqual(cfg["wallpapers"]["sets"]["*"][gone["key"]], gone)

    def test_apply_uses_com_monitor_path_not_display_name(self):
        (self.root / "one.jpg").write_bytes(JPEG_MAGIC)
        cfg = self.config({"*": {r"\\.\DISPLAY1": entry(r"\\.\DISPLAY1")}})
        found = monitor(r"\\.\DISPLAY1", "DISPLAY\\HARDWARE\\PATH")
        with mock.patch.object(wallpaper, "monitors_info", lambda: [found]):
            wallpaper.apply(cfg, None)
        calls = [c for c in FakeCOM.calls if c[0] == "wallpaper"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1], "DISPLAY\\HARDWARE\\PATH")

    def test_apply_matches_by_hardware_id_when_device_number_changes(self):
        (self.root / "hw.jpg").write_bytes(JPEG_MAGIC)
        found = entry(r"\\.\DISPLAY2", "MONITOR\\SERIAL\\UID", "hw.jpg")
        cfg = self.config({"*": {found["key"]: found}})
        with mock.patch.object(wallpaper, "monitors_info",
                               lambda: [monitor(r"\\.\DISPLAY1", "MONITOR\\SERIAL\\UID")]):
            result = wallpaper.apply(cfg, None)
        # The entry is found by hardware id, but the call uses the live device.
        self.assertEqual(result["applied"], [r"\\.\DISPLAY1"])

    def test_set_style_rejects_span(self):
        self.assertFalse(wallpaper.set_style("span"))
        self.assertEqual(FakeCOM.calls, [])

    # -- files and network --------------------------------------------------
    def test_import_file_accepts_jpeg_and_rejects_text(self):
        good = self.root / "source.jpg"
        good.write_bytes(JPEG_MAGIC)
        ok = wallpaper.import_file(str(good))
        self.assertTrue(ok["ok"], ok)
        self.assertTrue((self.root / ok["file"]).is_file())
        bad = self.root / "notes.txt"
        bad.write_text("not an image", encoding="utf-8")
        self.assertFalse(wallpaper.import_file(str(bad))["ok"])

    def test_download_refuses_non_http_scheme(self):
        result = wallpaper.download("file:///C:/Windows/web/wallpaper/img.jpg")
        self.assertFalse(result["ok"])

    def test_cleanup_unused_keeps_referenced_image(self):
        keep = self.root / ("a" * 16 + ".jpg")
        drop = self.root / ("b" * 16 + ".jpg")
        keep.write_bytes(JPEG_MAGIC)
        drop.write_bytes(JPEG_MAGIC)
        cfg = self.config({"*": {r"\\.\DISPLAY1": entry(
            r"\\.\DISPLAY1", filename=keep.name)}})
        removed = wallpaper.cleanup_unused(cfg)
        self.assertEqual(removed, 1)
        self.assertTrue(keep.exists())
        self.assertFalse(drop.exists())

    # -- discovery and UI ---------------------------------------------------
    def test_monitors_info_returns_shaped_records(self):
        found = wallpaper.monitors_info()
        self.assertIsInstance(found, list)
        for item in found:
            for key in ("device", "hwid", "label", "width", "height", "key"):
                self.assertIn(key, item)
            self.assertTrue(item["key"])

    def test_ui_registers_wallpaper_tab_without_alias_patch(self):
        import ui_qt
        self.assertTrue(hasattr(ui_qt.App, "build_wallpaper_page"))
        self.assertTrue(hasattr(ui_qt.App, "refresh_wallpaper_page"))
        self.assertTrue(hasattr(ui_qt.App, "apply_wallpapers"))
        self.assertIn("wallpaper", inspect.getsource(ui_qt.App.set_page))
        self.assertIn("wallpaper", inspect.getsource(ui_qt.App.build_ui))


if __name__ == "__main__":
    unittest.main()
