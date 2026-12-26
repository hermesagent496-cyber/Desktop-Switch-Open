#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.43: faster login start - boxes first, icon sync after, no duplicate import."""
import inspect
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import desktop_groups  # noqa: E402
import ui_qt           # noqa: E402


class FastStartupTests(unittest.TestCase):
    def test_launcher_checks_single_instance_before_importing_ui(self):
        source = (ROOT / "desktopswitch.pyw").read_text(encoding="utf-8")
        guard = source.index("_early_single_instance()")
        heavy = source.index("from ui_qt import main")
        self.assertLess(guard, heavy)
        self.assertIn("startup timing:", source)

    def test_desktop_groups_does_not_import_tkinter_at_module_level(self):
        source = (ROOT / "desktop_groups.py").read_text(encoding="utf-8")
        header = source[:source.index("def is_dead_shortcut")]
        self.assertNotIn("ImageTk", header)
        self.assertNotIn("tkinter", header)

    def test_boxes_are_requested_before_first_paint_and_icon_sync_is_deferred(self):
        init_source = inspect.getsource(ui_qt.App.__init__)
        self.assertIn("self.refresh_current(sync=False)", init_source)
        self.assertIn("_startup_sync", init_source)
        self.assertNotIn("self.apply_wallpapers(startup=True)", init_source)
        sync_source = inspect.getsource(ui_qt.App._startup_sync)
        self.assertIn("self.apply_current()", sync_source)
        self.assertIn("self.apply_wallpapers(startup=True)", sync_source)

    def test_main_accepts_launcher_timing_and_mutex(self):
        params = inspect.signature(ui_qt.main).parameters
        for name in ("boot_t0", "boot_log", "instance_owned"):
            self.assertIn(name, params)

    def test_pump_skips_redundant_icon_sync_when_desktop_did_not_change(self):
        source = inspect.getsource(ui_qt.App.pump)
        self.assertIn("changed = False", source)
        self.assertIn("if changed and self.autoswitch.get():", source)

    def test_photo_helper_is_still_available_for_legacy_callers(self):
        self.assertTrue(callable(desktop_groups.load_photo))

    def test_box_icons_are_cached_on_disk(self):
        import tempfile
        from unittest import mock
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shortcut = root / "App.lnk"
            shortcut.write_text("x", encoding="utf-8")
            calls = {"n": 0}

            def fake_load(path, size):
                calls["n"] += 1
                return Image.new("RGBA", (16, 16), (255, 0, 0, 255))

            with mock.patch.object(desktop_groups.core, "APP_DIR", root), \
                    mock.patch.object(desktop_groups, "load_pil_image", fake_load):
                first = desktop_groups.cached_pil_image(shortcut, 16)
                second = desktop_groups.cached_pil_image(shortcut, 16)
            self.assertIsNotNone(first)
            self.assertIsNotNone(second)
            self.assertEqual(calls["n"], 1)
            self.assertTrue(list((root / "icon_cache" / "boxes").glob("*.png")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
