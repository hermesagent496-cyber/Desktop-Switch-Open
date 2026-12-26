#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.44: lazy settings window at login and early methods safe without a window."""
import inspect
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import ui_qt  # noqa: E402


class LazyWindowTests(unittest.TestCase):
    def test_autostart_does_not_build_window_in_init(self):
        src = inspect.getsource(ui_qt.App.__init__)
        self.assertIn("self.window = None", src)
        self.assertIn("if not start_minimised:", src)
        self.assertIn("self._ensure_window()", src)
        self.assertIn("self.refresh_current(sync=False)", src)

    def test_show_window_builds_on_demand(self):
        src = inspect.getsource(ui_qt.App.show_window)
        self.assertIn("self._ensure_window()", src)
        ensure = inspect.getsource(ui_qt.App._ensure_window)
        self.assertIn("MainWindow(self)", ensure)
        self.assertIn("self.build_ui()", ensure)

    def test_update_status_without_window_is_noop(self):
        app = ui_qt.App.__new__(ui_qt.App)
        app.window = None
        app.guids = []
        app.update_status()  # must not touch missing status labels

    def test_apply_theme_without_window_sets_theme_only(self):
        app = ui_qt.App.__new__(ui_qt.App)
        app.window = None
        app.theme = "dark"
        app.config = {}
        app.apply_theme("light", save=False)
        self.assertEqual(app.theme, "light")
        self.assertEqual(app.config, {})

    def test_rebuild_pages_without_window_returns(self):
        app = ui_qt.App.__new__(ui_qt.App)
        app._ui_built = False
        app.rebuild_pages()  # no manager / widgets yet

    def test_remember_geometry_without_window_returns(self):
        app = ui_qt.App.__new__(ui_qt.App)
        app.window = None
        app.remember_geometry()  # no geometry to read yet

    def test_apply_language_without_window_returns(self):
        app = ui_qt.App.__new__(ui_qt.App)
        app.window = None
        app.language = "en"
        app.config = {}
        app.apply_language("en", save=False)
        self.assertEqual(app.config["language"], "en")


if __name__ == "__main__":
    unittest.main(verbosity=2)
