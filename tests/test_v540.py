#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Box icons must follow the shortcut file, not a stale cache entry.

A .lnk inside a box can be rewritten (new custom .ico, new target).
The pixmap cache in photo_for() is keyed by the file stamp
(mtime_ns, size), so a rewritten shortcut gets its new icon at once
instead of showing the old cached one until restart.
"""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import desktop_groups   # noqa: E402
import shellicons       # noqa: E402


class PhotoStampTests(unittest.TestCase):
    def test_stamp_of_missing_file_is_none(self):
        self.assertIsNone(desktop_groups.photo_stamp(ROOT / "nope.lnk"))

    def test_stamp_changes_when_file_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "x.lnk"
            target.write_bytes(b"one")
            first = desktop_groups.photo_stamp(target)
            self.assertEqual(first, desktop_groups.photo_stamp(target))
            time.sleep(0.02)
            target.write_bytes(b"two-two")
            os.utime(target, None)
            second = desktop_groups.photo_stamp(target)
            self.assertNotEqual(first, second)
            self.assertEqual(second[1], 7)


class WiringTests(unittest.TestCase):
    def test_photo_for_keys_on_file_stamp(self):
        source = Path(desktop_groups.__file__).read_text(encoding="utf-8")
        self.assertIn("photo_stamp(path)", source)
        self.assertIn("len(k) == 4", source)  # stale entries pruned

    def test_no_replacement_characters(self):
        source = Path(desktop_groups.__file__).read_text(encoding="utf-8")
        self.assertNotIn("\ufffd", source)


class CustomIconTests(unittest.TestCase):
    """A .lnk with its own .ico must show that .ico in the box."""

    def test_lnk_custom_ico_wins_over_target(self):
        try:
            import win32com.client  # noqa: F401
        except Exception:
            self.skipTest("win32com not available")
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            ico = tmp / "custom.ico"
            Image.new("RGBA", (64, 64), (240, 127, 43, 255)).save(
                str(ico), format="ICO", sizes=[(64, 64), (32, 32), (16, 16)])
            lnk = tmp / "app.lnk"
            shell = win32com.client.Dispatch("WScript.Shell")
            shortcut = shell.CreateShortcut(str(lnk))
            shortcut.TargetPath = sys.executable
            shortcut.IconLocation = "%s,0" % ico
            shortcut.save()

            location, _index = shellicons.shortcut_icon_location(lnk)
            self.assertEqual(Path(location), ico)

            image = shellicons.image_for(lnk, 64)
            self.assertIsNotNone(image)
            red, green, _blue, _alpha = image.convert("RGBA").getpixel((32, 32))
            # The solid orange of our custom .ico, not the target's icon.
            self.assertGreater(red, 200)
            self.assertTrue(90 < green < 170)


if __name__ == "__main__":
    unittest.main()
