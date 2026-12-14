#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Regression tests for v5.16.

Run from C:\\Opencode projects\\Desktop_switch:
    python tests\\test_v516.py

These tests deliberately use the real import graph: no module alias is
patched, because that is exactly what hid the v5.15 production bug.
"""
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import core                      # noqa: E402
import desktop_groups as dg      # noqa: E402
import ui_qt                     # noqa: E402


# Synthetic fixtures must never write into the real desktopswitch.log.
_LOG_PATCHER = None


def setUpModule():
    global _LOG_PATCHER
    _LOG_PATCHER = mock.patch.object(core, "log", lambda message: None)
    _LOG_PATCHER.start()


def tearDownModule():
    if _LOG_PATCHER is not None:
        _LOG_PATCHER.stop()


class Timer:
    def __init__(self):
        self.stopped = False

    def stop(self):
        self.stopped = True


class FakeBox:
    def __init__(self, group, folder, x=0, y=0, w=100, h=100):
        self.group = group
        self.folder = Path(folder)
        self._x, self._y, self._w, self._h = x, y, w, h
        self.closed = False

    def mapToGlobal(self, point):
        from PyQt6.QtCore import QPoint
        return QPoint(self._x, self._y)

    def size(self):
        from PyQt6.QtCore import QSize
        return QSize(self._w, self._h)

    def close(self):
        self.closed = True

    def _log(self, text):
        pass


def make_manager(root, **attrs):
    manager = dg.GroupManager.__new__(dg.GroupManager)
    manager.config = {}
    manager.folder = Path(root) / "groups"
    manager.desktop_dir = Path(root) / "desktop"
    manager.boxes = []
    manager.on_change = None
    manager.on_taken = None
    manager.on_returned = None
    manager._photos = {}
    manager._redraw_ids = set()
    manager._redraw_timer = Timer()
    manager._shutting_down = False
    manager._note = lambda text: None
    manager.warn = lambda text: None
    manager.forget_photos = lambda gid: None
    manager.schedule_redraw = lambda box: None
    for key, value in attrs.items():
        setattr(manager, key, value)
    return manager


class FixesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for folder in ("src", "dst", "desktop", "duplicates"):
            (self.root / folder).mkdir()
        old_duplicates = core.duplicates_dir
        core.duplicates_dir = lambda: self.root / "duplicates"
        self.addCleanup(setattr, core, "duplicates_dir", old_duplicates)
        self.addCleanup(self.tmp.cleanup)

    def test_desktop_groups_uses_real_core_module(self):
        # v5.15 passed tests only because tests patched this alias.
        self.assertIs(dg.core, core)
        self.assertTrue(hasattr(dg.core, "settle"))
        self.assertTrue(hasattr(dg.core, "desktop_dir"))

    def test_tray_exposes_refresh_icon_outside_wndproc(self):
        self.assertTrue(hasattr(core.Tray, "refresh_icon"))

    def test_native_backdrop_call_is_disabled(self):
        # A DwmSetWindowAttribute call on the Qt thread produced 0x8001010d.
        import inspect
        source = inspect.getsource(ui_qt.apply_backdrop)
        self.assertNotIn("DwmSetWindowAttribute", source)
        self.assertFalse(ui_qt.apply_backdrop(1))

    def test_settle_keeps_twin_out_of_the_way(self):
        source = self.root / "src" / "App.lnk"
        target = self.root / "dst" / "App.lnk"
        source.write_text("new")
        target.write_text("old")
        self.assertTrue(core.settle(source, target))
        self.assertFalse(source.exists())
        self.assertEqual(target.read_text(), "old")
        parked = self.root / "duplicates" / "App.lnk"
        self.assertTrue(parked.exists())

    def test_load_config_deduplicates_lists_across_profiles(self):
        path = self.root / "config.json"
        path.write_text('{"profiles": {"a": ["x", "x", "y"], '
                         '"b": ["y", "z"]}, '
                         '"groups": {"a": [{"id": "g", "items": ["z", "z", "x"]}]}, '
                         '"shared": ["s", "s"], "unplaced": ["u", "u"]}',
                         encoding="utf-8")
        old_path = core.CONFIG_PATH
        core.CONFIG_PATH = path
        self.addCleanup(setattr, core, "CONFIG_PATH", old_path)
        config = core.load_config()
        # Boxes win: "x" and "z" belong to the group, so they are removed
        # from desktop profiles.  "y" is kept by the first profile only.
        self.assertEqual(config["profiles"]["a"], ["y"])
        self.assertEqual(config["profiles"]["b"], [])
        self.assertEqual(config["groups"]["a"][0]["items"], ["z", "x"])
        self.assertEqual(config["shared"], ["s"])
        self.assertEqual(config["unplaced"], ["u"])

    def test_box_to_box_move_updates_both_groups(self):
        manager = make_manager(self.root)
        src_folder = self.root / "src"
        dst_folder = self.root / "dst"
        (src_folder / "App.lnk").write_text("icon")
        source = FakeBox({"id": "s", "name": "Utils", "items": ["App.lnk"]}, src_folder)
        target = FakeBox({"id": "t", "name": "PC", "items": []}, dst_folder)
        self.assertTrue(manager.move_between_boxes(source, target, "App.lnk"))
        self.assertTrue((dst_folder / "App.lnk").exists())
        self.assertFalse((src_folder / "App.lnk").exists())
        self.assertEqual(source.group["items"], [])
        self.assertEqual(target.group["items"], ["App.lnk"])

    def test_box_to_box_collision_parks_twin_without_numbered_name(self):
        manager = make_manager(self.root)
        src_folder = self.root / "src"
        dst_folder = self.root / "dst"
        (src_folder / "App.lnk").write_text("new")
        (dst_folder / "App.lnk").write_text("old")
        source = FakeBox({"id": "s", "items": ["App.lnk"]}, src_folder)
        target = FakeBox({"id": "t", "items": []}, dst_folder)
        self.assertTrue(manager.move_between_boxes(source, target, "App.lnk"))
        self.assertEqual(source.group["items"], [])
        self.assertEqual(target.group["items"], [])
        self.assertFalse((dst_folder / "App (2).lnk").exists())
        self.assertTrue((self.root / "duplicates" / "App.lnk").exists())

    def test_drag_out_does_not_add_a_numbered_twin(self):
        returned = []
        manager = make_manager(self.root, on_returned=returned.append)
        folder = self.root / "src"
        desktop = self.root / "desktop"
        (folder / "App.lnk").write_text("icon")
        (desktop / "App.lnk").write_text("already here")
        box = FakeBox({"id": "s", "items": ["App.lnk"]}, folder)
        self.assertTrue(manager.move_to_desktop(box, "App.lnk"))
        self.assertEqual(box.group["items"], [])
        self.assertFalse((desktop / "App (2).lnk").exists())
        self.assertEqual(returned, [])

    def test_box_at_finds_the_topmost_box(self):
        from PyQt6.QtCore import QPoint
        manager = make_manager(self.root)
        bottom = FakeBox({"id": "b"}, self.root, 0, 0, 200, 200)
        top = FakeBox({"id": "t"}, self.root, 50, 50, 200, 200)
        manager.boxes = [bottom, top]
        self.assertIs(manager.box_at(QPoint(60, 60)), top)
        self.assertIs(manager.box_at(QPoint(10, 10)), bottom)
        self.assertIsNone(manager.box_at(QPoint(900, 900)))

    def test_group_shutdown_closes_boxes_and_stops_timers(self):
        manager = make_manager(self.root)
        manager._desk_guard = Timer()
        manager._watchdog = Timer()
        manager._drag_watcher = Timer()
        manager._drop_filter = None
        box = FakeBox({"id": "s"}, self.root)
        manager.boxes = [box]
        manager.shutdown()
        self.assertTrue(box.closed)
        self.assertEqual(manager.boxes, [])
        self.assertTrue(manager._desk_guard.stopped)
        self.assertTrue(manager._watchdog.stopped)
        self.assertTrue(manager._drag_watcher.stopped)
        self.assertTrue(manager._redraw_timer.stopped)
        self.assertTrue(manager._shutting_down)

    def test_deferred_group_callback_is_noop_after_shutdown(self):
        changes = []
        manager = make_manager(self.root, on_change=lambda: changes.append(1))
        manager._desk_guard = Timer()
        manager._watchdog = Timer()
        manager._drag_watcher = Timer()
        manager._drop_filter = None
        manager.shutdown()
        manager.settings_changed()
        self.assertEqual(changes, [])

    def test_app_shutdown_marks_clean_exit_last(self):
        calls = []
        app = ui_qt.App.__new__(ui_qt.App)
        app._exiting = False
        app.busy = threading.Lock()
        app.config = {}
        app._pump = Timer()
        app.group_manager = type("G", (), {"shutdown": lambda self: calls.append("boxes")})()
        app._desk_click = type("D", (), {"uninstall": lambda self: calls.append("hook")})()
        app.watcher = type("W", (), {})()
        app.tray = type("T", (), {"remove": lambda self: calls.append("tray")})()
        old_restore, old_save = ui_qt.restore_all, ui_qt.save_config
        old_mark = core.mark_clean_exit
        ui_qt.restore_all = lambda cfg: calls.append("restore")
        ui_qt.save_config = lambda cfg: calls.append("save")
        core.mark_clean_exit = lambda: calls.append("flag")
        self.addCleanup(setattr, ui_qt, "restore_all", old_restore)
        self.addCleanup(setattr, ui_qt, "save_config", old_save)
        self.addCleanup(setattr, core, "mark_clean_exit", old_mark)
        app.shutdown()
        app.shutdown()
        self.assertEqual(calls.count("restore"), 1)
        self.assertEqual(calls.count("boxes"), 1)
        self.assertEqual(calls[-1], "flag")
        self.assertTrue(app._pump.stopped)

    def test_autosave_writes_in_memory_changes_when_file_unchanged(self):
        path = self.root / "config.json"
        path.write_text("{}", encoding="utf-8")
        old_path = core.CONFIG_PATH
        core.CONFIG_PATH = path
        self.addCleanup(setattr, core, "CONFIG_PATH", old_path)
        app = ui_qt.App.__new__(ui_qt.App)
        app._exiting = False
        app.config = {"theme": "dark"}
        app._saved_snapshot = "stale"
        app._config_mtime = path.stat().st_mtime_ns
        written = []
        old_save = ui_qt.save_config
        ui_qt.save_config = lambda cfg: written.append(dict(cfg))
        self.addCleanup(setattr, ui_qt, "save_config", old_save)
        app.autosave()
        self.assertEqual(written, [{"theme": "dark"}])
        self.assertEqual(app._saved_snapshot, app.config_signature())

    def test_auto_refresh_reapplies_current_icon_set(self):
        app = ui_qt.App.__new__(ui_qt.App)
        app._exiting = False
        app._signature = ("old",)
        app._refresh_deadline = 0.0
        app.desktop_signature = lambda: ("new",)
        calls = []
        app.apply_current = lambda: calls.append("apply")
        app.show_groups = lambda: calls.append("groups")
        old_refresh = ui_qt.refresh_desktop
        ui_qt.refresh_desktop = lambda: calls.append("refresh")
        self.addCleanup(setattr, ui_qt, "refresh_desktop", old_refresh)
        app.auto_refresh()
        self.assertEqual(calls, ["apply", "groups", "refresh"])
        self.assertEqual(app._signature, ("new",))


if __name__ == "__main__":
    unittest.main(verbosity=2)
