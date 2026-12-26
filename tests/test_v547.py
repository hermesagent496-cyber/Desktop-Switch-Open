#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.45: watchdog ships as onedir and starts below normal priority."""
import inspect
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import core  # noqa: E402


class WatchdogStartupTests(unittest.TestCase):
    def test_start_watchdog_prefers_onedir_subfolder(self):
        src = inspect.getsource(core.start_watchdog)
        self.assertIn('"watchdog" / "watchdog.exe"', src)
        self.assertIn('"watchdog.exe"', src)

    def test_start_watchdog_uses_below_normal_priority(self):
        src = inspect.getsource(core.start_watchdog)
        self.assertIn("0x00004000", src)
        self.assertIn("BELOW_NORMAL_PRIORITY_CLASS", src)

    def test_version_is_5_46(self):
        self.assertEqual(core.APP_VERSION, "5.46")

    def test_nuitka_compiled_build_counts_as_packaged(self):
        self.assertFalse(core.is_packaged())
        core.__compiled__ = object()
        try:
            self.assertTrue(core.is_packaged())
            self.assertTrue(core._is_frozen())
        finally:
            del core.__compiled__


if __name__ == "__main__":
    unittest.main(verbosity=2)
