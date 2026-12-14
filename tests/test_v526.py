#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.26: shell icons are cached on disk between launches.

The icon grid asks Windows for one shell icon per shortcut on every start.
That costs several seconds while the tray is not up yet.  The cache must be
reused for an unchanged file and invalidated when the file changes.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image

import ui_qt


def manager():
    obj = ui_qt.Manager.__new__(ui_qt.Manager)
    obj.photos = {}
    return obj


class IconDiskCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = Path(self.tmp.name) / "icon_cache"
        self.source = Path(self.tmp.name) / "shortcut.lnk"
        self.source.write_bytes(b"shortcut")
        self.calls = []

    def image(self, *_args, **_kwargs):
        self.calls.append(1)
        return Image.new("RGBA", (ui_qt.ICON, ui_qt.ICON), (11, 22, 33, 255))

    def test_cache_hit_and_invalidation(self):
        with mock.patch.object(ui_qt, "ICON_CACHE_DIR", self.cache), \
             mock.patch.object(ui_qt.shellicons, "image_for", self.image), \
             mock.patch.object(ui_qt.desktop_groups, "pil_to_pixmap",
                               lambda picture, size=None: picture):
            first = manager().photo("shortcut.lnk", self.source)
            self.assertIsNotNone(first)
            self.assertEqual(len(self.calls), 1)
            self.assertTrue(list(self.cache.glob("*.png")))

            # Same file, fresh Manager (simulates a new process): no shell call.
            second = manager().photo("shortcut.lnk", self.source)
            self.assertIsNotNone(second)
            self.assertEqual(len(self.calls), 1)
            self.assertEqual(second.tobytes(), first.tobytes())

            # A changed shortcut must get a fresh icon.
            stamp = self.source.stat().st_mtime_ns + 1_000_000_000
            os.utime(self.source, ns=(stamp, stamp))
            third = manager().photo("shortcut.lnk", self.source)
            self.assertIsNotNone(third)
            self.assertEqual(len(self.calls), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
