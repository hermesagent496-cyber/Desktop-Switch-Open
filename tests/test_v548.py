#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.46: watchdog starts after boxes paint and login timings are finer."""
import inspect
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import core  # noqa: E402
import ui_qt  # noqa: E402


class DeferredWatchdogTests(unittest.TestCase):
    def test_main_does_not_start_watchdog_before_ui(self):
        src = inspect.getsource(ui_qt.main)
        self.assertNotIn("start_watchdog", src)
        self.assertNotIn("watchdog started", src)
        self.assertIn("startup task checked", src)
        self.assertIn("session marker written", src)

    def test_mark_session_start_only_writes_marker(self):
        src = inspect.getsource(core.mark_session_start)
        self.assertNotIn("start_watchdog", src)
        self.assertIn("SESSION_FILE.write_text", src)

    def test_startup_sync_launches_watchdog_after_boxes(self):
        src = inspect.getsource(ui_qt.App._startup_sync)
        self.assertIn("_launch_watchdog", src)
        init_src = inspect.getsource(ui_qt.App.__init__)
        self.assertLess(init_src.index("self.refresh_current(sync=False)"),
                        init_src.index("QTimer.singleShot(100"))

    def test_watchdog_launch_is_background_daemon_thread(self):
        src = inspect.getsource(ui_qt.App._launch_watchdog)
        self.assertIn("threading.Thread", src)
        self.assertIn("daemon=True", src)
        self.assertIn("core.start_watchdog()", src)

    def test_boot_log_creates_data_folder(self):
        src = (ROOT / "desktopswitch.pyw").read_text(encoding="utf-8")
        self.assertIn("_BOOT_APP_DIR.mkdir(parents=True, exist_ok=True)", src)

    def test_version_is_5_46(self):
        self.assertEqual(core.APP_VERSION, "5.46")


if __name__ == "__main__":
    unittest.main(verbosity=2)
