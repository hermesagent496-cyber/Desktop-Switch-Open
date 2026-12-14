#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.19 regression tests: release the slideshow COM interface safely.

The crash this guards against is a native access violation, so a fake alone
cannot catch it: one test calls the REAL function in a subprocess and asserts
the process survives.
"""
import ast
import inspect
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import wallpaper


class SlideshowTests(unittest.TestCase):
    def test_release_uses_vtable_slot_not_object_pointer(self):
        source = inspect.getsource(wallpaper._DesktopWallpaper.get_slideshow)
        self.assertIn("vtable[2]", source)
        self.assertNotIn("_RELEASE_PROTO(items.value)(items.value)", source)

    def test_real_slideshow_read_survives_repeated_calls(self):
        code = (
            "import sys; sys.path.insert(0, r'%s'); import wallpaper; "
            "print([wallpaper.slideshow_enabled() for _ in range(3)])" % ROOT
        )
        result = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True,
            timeout=45, cwd=str(ROOT))
        self.assertEqual(result.returncode, 0,
                         "stdout=%r stderr=%r" % (result.stdout, result.stderr))
        values = ast.literal_eval(result.stdout.strip())
        self.assertIsInstance(values, list)
        self.assertEqual(len(values), 3)
        self.assertTrue(all(isinstance(v, bool) for v in values))

    def test_real_active_wallpapers_survives(self):
        code = (
            "import sys; sys.path.insert(0, r'%s'); import wallpaper; "
            "print(len(wallpaper.active_wallpapers()))" % ROOT
        )
        result = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True,
            timeout=45, cwd=str(ROOT))
        self.assertEqual(result.returncode, 0,
                         "stdout=%r stderr=%r" % (result.stdout, result.stderr))
        self.assertTrue(result.stdout.strip().isdigit())


class ApplyWithoutEntriesTests(unittest.TestCase):
    """Enabling the feature with no chosen image must not touch Windows."""

    DEVICE = r"\\.\DISPLAY1"

    @staticmethod
    def config(sets):
        return {"wallpapers": {"enabled": True, "style": "fill",
                               "per_desktop": False, "sets": sets}}

    def setUp(self):
        self.calls = []

    def fake_com(self):
        calls = self.calls

        class ApplyCOM:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def set_wallpaper(self, monitor_id, path):
                calls.append(("wallpaper", monitor_id, path))

            def set_position(self, pos):
                calls.append(("position", pos))

        return ApplyCOM

    def test_empty_set_writes_nothing(self):
        cfg = self.config({"*": {}})
        with mock.patch.object(wallpaper, "monitors_info",
                               lambda: [{"device": self.DEVICE, "hwid": "HW",
                                         "key": "HW"}]), \
             mock.patch.object(wallpaper, "_DesktopWallpaper", self.fake_com()), \
             mock.patch.object(wallpaper, "set_style") as set_style:
            result = wallpaper.apply(cfg, None)
        self.assertEqual(self.calls, [])
        set_style.assert_not_called()
        self.assertEqual(result["skipped"], [self.DEVICE])

    def test_chosen_image_still_applies(self):
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "one.jpg"
            image.write_bytes(b"\xff\xd8\xff")
            entry = {"file": str(image), "device": self.DEVICE, "hwid": "HW"}
            cfg = self.config({"*": {"HW": entry}})
            with mock.patch.object(wallpaper, "monitors_info",
                                   lambda: [{"device": self.DEVICE, "hwid": "HW",
                                             "key": "HW"}]), \
                 mock.patch.object(wallpaper, "_DesktopWallpaper", self.fake_com()), \
                 mock.patch.object(wallpaper, "set_style") as set_style:
                result = wallpaper.apply(cfg, None)
            self.assertEqual(result["applied"], [self.DEVICE])
            set_style.assert_called_once_with("fill")
            self.assertTrue(any(c[0] == "wallpaper" for c in self.calls))


if __name__ == "__main__":
    unittest.main()
