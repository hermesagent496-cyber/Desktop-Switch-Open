#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.22 regression tests: offscreen wallpaper edits must stay offscreen.

The live COM wallpaper always belongs to the virtual desktop the user is
looking at.  These tests make sure a pinned desktop's cards show that
desktop's own saved images, and that editing it never rewrites the visible
desktop's wallpaper.

Real import graph.  Fake COM only at the existing ``_DesktopWallpaper`` seam.
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import i18n
import ui_qt
import wallpaper


GUID_A = "AAAAAAAA-AAAA-AAAA-AAAA-AAAAAAAAAAAA"   # current desktop
GUID_B = "BBBBBBBB-BBBB-BBBB-BBBB-BBBBBBBBBBBB"   # pinned, offscreen
GUIDS = [GUID_A, GUID_B]

HWID_A = r"\\?\DISPLAY#AAA#1#{e6f07b5f-ee97-4a90-b076-33f57bf4eaa7}"
HWID_B = r"\\?\DISPLAY#BBB#2#{e6f07b5f-ee97-4a90-b076-33f57bf4eaa7}"
DEV_A = r"\\.\DISPLAY1"
DEV_B = r"\\.\DISPLAY6"

FILE_A = r"C:\Opencode projects\Desktop_switch\wallpapers\aaaaaaaaaaaaaaaa.png"
FILE_B = r"C:\Opencode projects\Desktop_switch\wallpapers\bbbbbbbbbbbbbbbb.png"
LIVE_A = r"C:\Windows\Web\Wallpaper\live1.png"
LIVE_B = r"C:\Windows\Web\Wallpaper\live2.png"


def monitor(hwid, device, label):
    return {"key": hwid, "hwid": hwid, "device": device,
            "label": label, "width": 1920, "height": 1080}


MONITORS = [monitor(HWID_A, DEV_A, "Monitor A"),
            monitor(HWID_B, DEV_B, "Monitor B")]

LIVE = {HWID_A: LIVE_A, DEV_A: LIVE_A,
        HWID_B: LIVE_B, DEV_B: LIVE_B}


class FakeText:
    def __init__(self):
        self.value = ""
        self.visible = None

    def setText(self, value):
        self.value = str(value)

    def text(self):
        return self.value

    def setVisible(self, value):
        self.visible = bool(value)


class FakeCheck(FakeText):
    def blockSignals(self, _value):
        return False

    def setChecked(self, value):
        self.checked = bool(value)


class FakeCombo(FakeText):
    def __init__(self, data="*"):
        super().__init__()
        self._data = data
        self.items = []
        self.index = -1

    def currentData(self):
        return self._data

    def blockSignals(self, _value):
        return False

    def clear(self):
        self.items = []

    def addItem(self, label, data=None):
        self.items.append((label, data))

    def findData(self, value):
        return next((i for i, (_, data) in enumerate(self.items)
                     if data == value), -1)

    def setCurrentIndex(self, index):
        self.index = index


class FakeQtLabel:
    """Avoid creating a real QLabel without a QApplication in tests."""

    def __init__(self, text=""):
        self.value = text

    def setText(self, value):
        self.value = str(value)

    def setObjectName(self, _value):
        pass

    def setWordWrap(self, _value):
        pass


class FakeLayout:
    def __init__(self):
        self.widgets = []

    def addWidget(self, widget):
        self.widgets.append(widget)


class FakeHost:
    def __init__(self):
        self._layout = FakeLayout()

    def layout(self):
        return self._layout


def make_app(target="*", per_desktop=False, enabled=True, current=GUID_A,
             include_target_entry=True, shared_entry=True):
    app = ui_qt.App.__new__(ui_qt.App)
    target_set = {}
    if include_target_entry:
        target_set[HWID_A] = {"device": DEV_A, "hwid": HWID_A,
                              "label": "Monitor A", "file": FILE_B,
                              "source": "file", "url": "", "kind": "file"}
    shared_set = {}
    if shared_entry:
        shared_set[HWID_A] = {"device": DEV_A, "hwid": HWID_A,
                              "label": "Monitor A", "file": FILE_A,
                              "source": "file", "url": "", "kind": "file"}
    sets = {"*": shared_set}
    if include_target_entry:
        sets[GUID_B] = target_set
    app.config = {"wallpapers": {
        "enabled": enabled, "style": "fill", "per_desktop": per_desktop,
        "refresh_on_start": False, "target": target, "sets": sets}}
    app.guids = list(GUIDS)
    app.current_id = current
    app.current_page = "wallpaper"
    app.save = mock.Mock()
    app.window = object()
    app.refresh_wallpaper_page = mock.Mock()
    app.desktop_label = mock.Mock(side_effect=lambda g: "Desktop 3" if g == GUID_B
                                  else "Desktop 1")
    app.wp_banner = FakeText()
    app.wp_support_note = FakeText()
    app.wp_slideshow_warn = FakeText()
    app.wp_enabled = FakeCheck()
    app.wp_style_combo = FakeCombo("fill")
    app.wp_style_combo.findData = mock.Mock(return_value=0)
    app.wp_per_desktop = FakeCheck()
    app.wp_refresh_start = FakeCheck()
    app.wp_target_combo = FakeCombo(target)
    app.wp_set_note = FakeText()
    app.wp_action_status = FakeText()
    app.wp_cards_host = FakeHost()
    app._clear = mock.Mock()
    app._wallpaper_card = mock.Mock(return_value="card")
    app._wp_cards = {}
    return app


class EditingCurrentTests(unittest.TestCase):
    def test_shared_set_is_current(self):
        app = make_app()
        self.assertTrue(app._wallpaper_editing_current())

    def test_current_desktop_is_current(self):
        app = make_app(GUID_B, per_desktop=True, current=GUID_B)
        self.assertTrue(app._wallpaper_editing_current())

    def test_pinned_other_desktop_is_offscreen(self):
        app = make_app(GUID_B, per_desktop=True)
        self.assertFalse(app._wallpaper_editing_current())


class CardDisplayTests(unittest.TestCase):
    def _refresh(self, app):
        with mock.patch.object(ui_qt, "QLabel", FakeQtLabel), \
             mock.patch.object(ui_qt.App, "_wallpaper_monitors",
                               return_value=MONITORS), \
             mock.patch.object(ui_qt.App, "_wallpaper_image_path",
                               side_effect=lambda value: value if value else None), \
             mock.patch.object(wallpaper, "supported", return_value=True), \
             mock.patch.object(wallpaper, "slideshow_enabled", return_value=False), \
             mock.patch.object(wallpaper, "active_wallpapers",
                               return_value=LIVE) as active:
            # make_app mocks the bound method for handler tests; call the real
            # implementation here to exercise the card-building path.
            ui_qt.App.refresh_wallpaper_page(app)
        return active

    def test_current_desktop_reads_the_live_wallpaper(self):
        app = make_app()
        active = self._refresh(app)
        active.assert_called_once_with()
        first = app._wallpaper_card.call_args_list[0]
        self.assertEqual(first.args[3], True)          # connected
        self.assertEqual(first.args[4], LIVE_A)        # live path
        self.assertEqual(first.args[5], "")            # no override label
        text = ui_qt.App._wallpaper_status({}, True, LIVE_A)
        self.assertIn("(Windows)", text)

    def test_other_desktop_does_not_read_the_live_wallpaper(self):
        app = make_app(GUID_B, per_desktop=True)
        active = self._refresh(app)
        active.assert_not_called()
        first = app._wallpaper_card.call_args_list[0]
        self.assertEqual(first.args[4], FILE_B)
        self.assertEqual(first.args[5], "Desktop 3")
        text = ui_qt.App._wallpaper_status({}, True, FILE_B, "Desktop 3")
        self.assertIn("(Desktop 3)", text)
        self.assertNotIn("(Windows)", text)

    def test_other_desktop_inherits_the_shared_set_when_it_has_none(self):
        app = make_app(GUID_B, per_desktop=True, include_target_entry=False)
        active = self._refresh(app)
        active.assert_not_called()
        first = app._wallpaper_card.call_args_list[0]
        self.assertEqual(first.args[4], FILE_A)      # effective shared image
        self.assertEqual(first.args[5], "Desktop 3")
        text = ui_qt.App._wallpaper_status({}, True, FILE_A, "Desktop 3")
        self.assertIn("(Desktop 3)", text)
        self.assertNotIn("(Windows)", text)

    def test_other_desktop_without_saved_image_never_shows_live_one(self):
        app = make_app(GUID_B, per_desktop=True, include_target_entry=False,
                       shared_entry=False)
        active = self._refresh(app)
        active.assert_not_called()
        for call in app._wallpaper_card.call_args_list:
            self.assertEqual(call.args[4], "")
            self.assertEqual(call.args[5], "Desktop 3")
            self.assertNotIn(LIVE_A, str(call))
            self.assertNotIn(LIVE_B, str(call))
        text = ui_qt.App._wallpaper_status({}, True, "", "Desktop 3")
        self.assertEqual(text, "Not set for Desktop 3")

    def test_changing_the_target_refreshes_the_cards(self):
        app = make_app()
        app.wp_target_combo = FakeCombo(GUID_B)
        app.on_wallpaper_target(0)
        self.assertEqual(app.config["wallpapers"]["target"], GUID_B)
        app.refresh_wallpaper_page.assert_called_once()


class OffscreenApplyTests(unittest.TestCase):
    def setUp(self):
        i18n.set_language("el")

    def tearDown(self):
        i18n.set_language(i18n.DEFAULT_LANGUAGE)

    def test_apply_skips_com_for_a_pinned_other_desktop(self):
        app = make_app(GUID_B, per_desktop=True)
        with mock.patch.object(wallpaper, "apply",
                               return_value={"applied": [], "errors": []}) as apply:
            result = app.apply_wallpapers()
        apply.assert_not_called()
        self.assertIsNone(result)
        self.assertIn("μεταβείς σε αυτή την επιφάνεια", app.wp_action_status.text())

    def test_apply_works_after_switching_to_that_desktop(self):
        app = make_app(GUID_B, per_desktop=True, current=GUID_B)
        with mock.patch.object(wallpaper, "apply",
                               return_value={"applied": [DEV_A], "errors": []}) as apply:
            result = app.apply_wallpapers()
        apply.assert_called_once_with(app.config, GUID_B)
        self.assertEqual(result["applied"], [DEV_A])

    def test_shared_set_always_applies(self):
        app = make_app()
        with mock.patch.object(wallpaper, "apply",
                               return_value={"applied": [], "errors": []}) as apply:
            app.apply_wallpapers()
        apply.assert_called_once_with(app.config, None)

    def test_choose_file_for_other_desktop_does_not_change_current_wallpaper(self):
        app = make_app(GUID_B, per_desktop=True)
        with mock.patch.object(ui_qt, "askopenfilename",
                               return_value=r"C:\Pictures\new.png"), \
             mock.patch.object(wallpaper, "import_file",
                               return_value={"ok": True, "file": FILE_B}), \
             mock.patch.object(ui_qt.App, "_wallpaper_info_for_key",
                               return_value=MONITORS[0]), \
             mock.patch.object(wallpaper, "apply") as apply:
            app.on_wallpaper_choose_file(HWID_A)
        apply.assert_not_called()
        entry = app.config["wallpapers"]["sets"][GUID_B][HWID_A]
        self.assertEqual(entry["file"], FILE_B)
        shared = app.config["wallpapers"]["sets"]["*"][HWID_A]
        self.assertEqual(shared["file"], FILE_A)   # shared set untouched

    def test_download_for_other_desktop_does_not_change_current_wallpaper(self):
        app = make_app(GUID_B, per_desktop=True)
        app._wp_downloads = {}
        with mock.patch.object(ui_qt.App, "_wallpaper_info_for_key",
                               return_value=MONITORS[0]), \
             mock.patch.object(wallpaper, "apply") as apply:
            app._on_wallpaper_download(HWID_A, {
                "ok": True, "file": FILE_B, "url": "https://example.com/a.png"})
        apply.assert_not_called()
        entry = app.config["wallpapers"]["sets"][GUID_B][HWID_A]
        self.assertEqual(entry["file"], FILE_B)
        self.assertEqual(entry["kind"], "url")

    def test_clear_for_other_desktop_does_not_change_current_wallpaper(self):
        app = make_app(GUID_B, per_desktop=True)
        with mock.patch.object(wallpaper, "apply") as apply:
            app.on_wallpaper_clear(HWID_A)
        apply.assert_not_called()
        self.assertNotIn(HWID_A, app.config["wallpapers"]["sets"][GUID_B])


if __name__ == "__main__":
    unittest.main()
