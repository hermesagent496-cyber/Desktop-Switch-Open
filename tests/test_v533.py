#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.33: bind box windows to their own virtual desktop.

A Qt tool window is visible on every virtual desktop until the application
hides it.  Assigning the native HWND to the desktop that owns the box makes
Windows itself keep the other desktops clean, so there is no flash at all.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import core                  # noqa: E402
import desktop_groups as dg  # noqa: E402
import vdesk                 # noqa: E402

DESKTOP_1 = "BBF09676-9A34-4D79-8223-F2435A9D4A76"


class NativeDesktopBindingTests(unittest.TestCase):
    def test_com_ids_are_the_documented_virtual_desktop_manager(self):
        self.assertEqual(vdesk.CLSID_VIRTUAL_DESKTOP_MANAGER.upper(),
                         "{AA509086-5CA9-4C25-8F95-589D3C07B48A}")
        self.assertEqual(vdesk.IID_IVIRTUAL_DESKTOP_MANAGER.upper(),
                         "{A5CD92FF-29BE-454C-8D04-D82879FB3F1B}")

    def test_zero_hwnd_is_rejected_without_touching_com(self):
        with mock.patch.object(vdesk.ole32, "CoCreateInstance") as create:
            self.assertFalse(vdesk.move_window_to_desktop(0, DESKTOP_1))
        create.assert_not_called()

    def test_bad_desktop_id_is_rejected_without_touching_com(self):
        with mock.patch.object(vdesk.ole32, "CoCreateInstance") as create:
            self.assertFalse(vdesk.move_window_to_desktop(12345, "not-a-guid"))
        create.assert_not_called()

    def test_com_already_initialised_is_accepted(self):
        # Qt/shell libraries often call CoInitialize first, so a second call
        # legitimately returns S_FALSE (1); it must not disable the binding.
        old = vdesk._com_ready
        try:
            vdesk._com_ready = False
            with mock.patch.object(vdesk.ole32, "CoInitialize", return_value=1):
                self.assertTrue(vdesk._ensure_com())
        finally:
            vdesk._com_ready = old

    def test_com_failure_returns_false_and_never_raises(self):
        with mock.patch.object(vdesk.ole32, "CoCreateInstance",
                               return_value=-2147467263):
            self.assertFalse(vdesk.move_window_to_desktop(12345, DESKTOP_1))

    def test_groupbox_knows_its_desktop_and_assigns_the_window(self):
        # Bind the real method to a plain probe: sip forbids __new__ on a
        # QWidget that never had its C++ constructor run.
        class Probe:
            assign_to_desktop = dg.GroupBox.assign_to_desktop

        box = Probe()
        box.hwnd = 12345
        box._desktop_id = DESKTOP_1
        box._log = lambda text: None
        with mock.patch.object(vdesk, "move_window_to_desktop",
                               return_value=True) as move:
            self.assertTrue(box.assign_to_desktop())
        move.assert_called_once_with(12345, DESKTOP_1)

    def test_failed_assignment_is_logged_but_not_fatal(self):
        class Probe:
            assign_to_desktop = dg.GroupBox.assign_to_desktop

        box = Probe()
        box.hwnd = 12345
        box._desktop_id = DESKTOP_1
        seen = []
        box._log = seen.append
        with mock.patch.object(vdesk, "move_window_to_desktop",
                               return_value=False):
            self.assertFalse(box.assign_to_desktop())
        self.assertTrue(any("virtual desktop" in text for text in seen))

    def test_show_for_gives_each_new_box_its_desktop_id(self):
        created = []

        class FakeBox:
            def __init__(self, manager, group, folder, desktop_id=None):
                created.append(desktop_id)
                self.group = group
                self._pending_timers = []

        with tempfile.TemporaryDirectory() as tmp:
            manager = dg.GroupManager.__new__(dg.GroupManager)
            manager._shutting_down = False
            manager._clean_dead_shortcuts = lambda: False
            manager.config = {"groups_on": True, "groups": {
                DESKTOP_1: [{"id": "g1", "name": "G", "items": []}]}}
            manager.boxes = []
            manager.current_desktop = None
            manager.folder = Path(tmp)
            manager.settings_changed = lambda: None
            manager.layout_boxes = lambda: None
            manager._watchdog = mock.Mock()
            with mock.patch.object(dg, "GroupBox", FakeBox):
                manager.show_for(DESKTOP_1)
        self.assertEqual(created, [DESKTOP_1])


class BoxFolderOwnershipTests(unittest.TestCase):
    """Each box owns a separate folder; equal file names are not duplicates."""

    def test_identical_items_in_two_boxes_are_both_kept(self):
        data = {"groups": {
            DESKTOP_1: [{"id": "box1", "name": "Ai", "items": ["App.lnk"]}],
            "27870E32-4A61-4526-8D42-26116250508D": [
                {"id": "box2", "name": "Ai", "items": ["App.lnk"]}]},
            "profiles": {}}
        config = core._clean_config(data)
        boxes = [config["groups"][key][0]["items"]
                 for key in config["groups"]]
        self.assertEqual(boxes, [["App.lnk"], ["App.lnk"]])

    def test_boxed_names_are_still_removed_from_desktop_profiles(self):
        data = {"groups": {
            DESKTOP_1: [{"id": "box1", "name": "Ai", "items": ["App.lnk"]}]},
            "profiles": {DESKTOP_1: ["App.lnk", "Other.lnk"]}}
        config = core._clean_config(data)
        self.assertEqual(config["profiles"][DESKTOP_1], ["Other.lnk"])

    def test_a_box_on_another_desktop_does_not_empty_the_first(self):
        data = {"groups": {
            DESKTOP_1: [{"id": "box1", "name": "Ai", "items": ["App.lnk"]}],
            "74282270-CFFB-4FE5-920D-072641F7E6D8": []},
            "profiles": {}}
        config = core._clean_config(data)
        self.assertEqual(config["groups"][DESKTOP_1][0]["items"], ["App.lnk"])


if __name__ == "__main__":
    unittest.main()
