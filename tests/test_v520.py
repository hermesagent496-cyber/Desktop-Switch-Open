#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.20 regression tests: choose which virtual desktop a wallpaper edit targets.

Real import graph.  No module alias is patched to make a test pass.
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import core
import i18n
import ui_qt
import wallpaper


GUID_A = "11111111-1111-1111-1111-111111111111"
GUID_B = "22222222-2222-2222-2222-222222222222"
GUID_C = "33333333-3333-3333-3333-333333333333"
GUIDS = [GUID_A, GUID_B, GUID_C]


class FakeCombo:
    def __init__(self, data="*"):
        self._data = data

    def currentData(self):
        return self._data


class FakeCheck:
    def __init__(self):
        self.checked = None

    def blockSignals(self, _value):
        return False

    def setChecked(self, value):
        self.checked = value


class FakeLabel:
    def __init__(self):
        self.value = ""

    def setText(self, text):
        self.value = text

    def text(self):
        return self.value


def make_app(target="*", per_desktop=False, enabled=False, current=GUID_A):
    app = ui_qt.App.__new__(ui_qt.App)
    app.config = {"wallpapers": {
        "enabled": enabled, "style": "fill", "per_desktop": per_desktop,
        "refresh_on_start": False, "target": target, "sets": {"*": {}}}}
    app.guids = list(GUIDS)
    app.current_id = current
    app.save = mock.Mock()
    app.refresh_wallpaper_page = mock.Mock()
    app.wp_target_combo = FakeCombo(target)
    app.wp_per_desktop = FakeCheck()
    app.wp_action_status = FakeLabel()
    return app


class TargetSchemaTests(unittest.TestCase):
    def test_default_target_is_shared(self):
        self.assertEqual(core._clean_config({})["wallpapers"]["target"], "*")

    def test_clean_config_keeps_a_chosen_desktop(self):
        cfg = core._clean_config({"wallpapers": {
            "per_desktop": True, "target": GUID_B}})
        self.assertTrue(cfg["wallpapers"]["per_desktop"])
        self.assertEqual(cfg["wallpapers"]["target"], GUID_B)

    def test_clean_config_rejects_a_non_string_target(self):
        cfg = core._clean_config({"wallpapers": {"target": 42}})
        self.assertEqual(cfg["wallpapers"]["target"], "*")

    def test_settings_repairs_bad_target(self):
        app = make_app()
        app.config["wallpapers"]["target"] = None
        self.assertEqual(app._wallpaper_settings()["target"], "*")
        app.save.assert_called_once()


class TargetSelectionTests(unittest.TestCase):
    def setUp(self):
        i18n.set_language("el")

    def tearDown(self):
        i18n.set_language(i18n.DEFAULT_LANGUAGE)

    def test_set_key_uses_the_chosen_desktop(self):
        app = make_app(GUID_B, per_desktop=True)
        self.assertEqual(app._wallpaper_set_key(), GUID_B)

    def test_set_key_falls_back_to_current_when_target_is_closed(self):
        app = make_app("99999999-9999-9999-9999-999999999999", per_desktop=True)
        self.assertEqual(app._wallpaper_set_key(), GUID_A)

    def test_shared_set_when_per_desktop_is_off(self):
        app = make_app(GUID_B, per_desktop=False)
        self.assertEqual(app._wallpaper_set_key(), "*")

    def test_legacy_per_desktop_without_target_uses_shared_set(self):
        app = make_app("*", per_desktop=True)
        self.assertEqual(app._wallpaper_set_key(), "*")

    def test_selecting_a_desktop_turns_on_per_desktop(self):
        app = make_app()
        app.wp_target_combo = FakeCombo(GUID_B)
        app.on_wallpaper_target(0)
        settings = app.config["wallpapers"]
        self.assertEqual(settings["target"], GUID_B)
        self.assertTrue(settings["per_desktop"])
        self.assertTrue(app.wp_per_desktop.checked)
        self.assertIn("Επεξεργασία ταπετσαριών για", app.wp_action_status.text())
        app.save.assert_called_once()

    def test_selecting_all_turns_off_per_desktop(self):
        app = make_app(GUID_B, per_desktop=True)
        app.wp_target_combo = FakeCombo("*")
        app.on_wallpaper_target(0)
        settings = app.config["wallpapers"]
        self.assertEqual(settings["target"], "*")
        self.assertFalse(settings["per_desktop"])
        self.assertFalse(app.wp_per_desktop.checked)

    def test_enabling_per_desktop_targets_the_current_one(self):
        app = make_app(current=GUID_C)
        app.on_wallpaper_per_desktop(True)
        self.assertEqual(app.config["wallpapers"]["target"], GUID_C)

    def test_disabling_per_desktop_returns_to_shared(self):
        app = make_app(GUID_B, per_desktop=True)
        app.on_wallpaper_per_desktop(False)
        self.assertEqual(app.config["wallpapers"]["target"], "*")


class ApplyTargetTests(unittest.TestCase):
    def test_apply_passes_the_chosen_desktop_to_backend(self):
        app = make_app(GUID_B, per_desktop=True, enabled=True, current=GUID_B)
        with mock.patch.object(wallpaper, "apply",
                               return_value={"applied": [], "errors": []}) as apply:
            app.apply_wallpapers()
        apply.assert_called_once_with(app.config, GUID_B)

    def test_shared_apply_does_not_force_a_desktop(self):
        app = make_app(enabled=True)
        with mock.patch.object(wallpaper, "apply",
                               return_value={"applied": [], "errors": []}) as apply:
            app.apply_wallpapers()
        apply.assert_called_once_with(app.config, None)

    def test_pinned_other_desktop_is_not_applied_to_current_screen(self):
        app = make_app(GUID_B, per_desktop=True, enabled=True, current=GUID_A)
        app.apply_wallpapers = mock.Mock()
        app.on_wallpaper_apply()
        app.apply_wallpapers.assert_not_called()
        self.assertIn("switch to that desktop", app.wp_action_status.text())

    def test_current_desktop_can_be_applied(self):
        app = make_app(GUID_B, per_desktop=True, enabled=True, current=GUID_B)
        app.apply_wallpapers = mock.Mock(return_value={"applied": ["one"], "errors": []})
        app.on_wallpaper_apply()
        app.apply_wallpapers.assert_called_once()
        self.assertIn("Applied 1 monitor", app.wp_action_status.text())


if __name__ == "__main__":
    unittest.main()
