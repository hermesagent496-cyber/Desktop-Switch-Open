#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.42: free edition never expires; fresh install stays English first."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import core       # noqa: E402
import i18n       # noqa: E402
import ui_qt      # noqa: E402


class FreeEditionTests(unittest.TestCase):
    """The downloadable Windows build is free forever, with no Store gate."""

    def test_version_is_5_42(self):
        self.assertEqual(core.APP_VERSION, "5.42")

    def test_english_is_still_the_default_language(self):
        self.assertEqual(i18n.DEFAULT_LANGUAGE, "en")
        self.assertEqual(core._clean_config({})["language"], "en")

    def test_main_never_returns_on_trial_expiry(self):
        import inspect
        src = inspect.getsource(ui_qt.main)
        self.assertNotIn("trial", src.lower())
        self.assertNotIn("store", src.lower())
        self.assertNotIn("9,99", src)

    def test_no_trial_symbols_in_core(self):
        for name in ("TRIAL_DAYS", "STORE_PRODUCT_ID", "trial_status",
                     "ensure_trial_started", "store_url"):
            self.assertFalse(hasattr(core, name), name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
