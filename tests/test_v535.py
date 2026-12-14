#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.35: native box menu, exact drop position and Task View refresh."""
import contextlib
import os
from PyQt6.QtCore import QPoint
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import core       # noqa: E402
import desktop_groups  # noqa: E402
import shellmenu  # noqa: E402
import ui_qt      # noqa: E402


class TaskViewRefreshTests(unittest.TestCase):
    def test_refresh_uses_shell_change_and_dwm_flush(self):
        windll = mock.Mock()
        windll.user32.FindWindowExW.side_effect = [11, 0, 22, 0]
        with mock.patch.object(core, "_SHChangeNotify") as notify, \
                mock.patch.object(core.ctypes, "windll", windll):
            core.refresh_taskview()
        notify.assert_called_once_with(0x08000000, 0, None, None)
        windll.dwmapi.DwmFlush.assert_called_once_with()
        self.assertEqual(windll.user32.RedrawWindow.call_count, 2)

    def test_refresh_never_raises_when_shell_calls_fail(self):
        windll = mock.Mock()
        windll.user32.FindWindowExW.side_effect = OSError("no shell")
        with mock.patch.object(core, "_SHChangeNotify", side_effect=OSError("no shell")), \
                mock.patch.object(core.ctypes, "windll", windll):
            core.refresh_taskview()   # must simply return

    def test_apply_current_refreshes_task_view_after_icon_sync(self):
        class Probe:
            apply_current = ui_qt.App.apply_current

        probe = Probe()
        probe.busy = contextlib.nullcontext()
        probe.current_id = "D1"
        probe.config = {}
        probe.save = mock.Mock()
        probe.rebuild_tabs = mock.Mock()
        probe.hide_icons = mock.Mock()
        with mock.patch.object(ui_qt, "adopt_unplaced", return_value=False), \
                mock.patch.object(ui_qt, "sync_icons") as sync, \
                mock.patch.object(ui_qt, "hide_icons_for", return_value=False), \
                mock.patch.object(ui_qt.core, "refresh_taskview") as refresh:
            probe.apply_current()
        sync.assert_called_once_with(probe.config, "D1")
        refresh.assert_called_once_with()


class DropPositionTests(unittest.TestCase):
    def test_drop_position_is_threaded_to_the_desktop_move(self):
        import inspect
        expected = {
            desktop_groups.GroupBox._finish_tile_drop: ["self", "name", "pos"],
            desktop_groups.GroupBox._finish_drag_out: ["self", "name", "pos"],
            desktop_groups.GroupManager.finish_drag_out: ["self", "box", "name", "pos"],
            desktop_groups.GroupManager._return_icon: ["self", "box", "name", "pos"],
            desktop_groups.GroupManager.move_to_desktop: ["self", "box", "name", "pos"],
        }
        for function, names in expected.items():
            self.assertEqual(list(inspect.signature(function).parameters), names)

    def test_place_without_listview_returns_false(self):
        with mock.patch.object(desktop_groups, "_find_desktop_listview", return_value=None):
            self.assertFalse(desktop_groups.place_desktop_icon("icon.lnk", QPoint(100, 100)))


class ShellMenuTests(unittest.TestCase):
    def _mocked_menu(self, invoke_result, exec_result):
        folder = mock.Mock()
        folder.ParseDisplayName.return_value = 0
        folder.GetUIObjectOf.return_value = 0
        menu = mock.Mock()
        menu.QueryContextMenu.return_value = 3
        menu.InvokeCommand.return_value = invoke_result

        def get_command_string(pcm, cmd, flags, reserved, buf, size):
            buf.value = "open"
            return 0
        menu.GetCommandString.side_effect = get_command_string

        def vtbl(ptr, cls):
            return menu if cls is shellmenu.IContextMenuVtbl else folder

        ole = mock.Mock()
        ole.CoInitializeEx.return_value = 0
        shell = mock.Mock()
        shell.SHGetDesktopFolder.return_value = 0
        shell.SHBindToParent.return_value = 0
        shell.ShellExecuteW.return_value = exec_result
        user = mock.Mock()
        user.CreatePopupMenu.return_value = 1
        user.TrackPopupMenu.return_value = 2
        return [
            mock.patch.object(shellmenu, "ole32", ole),
            mock.patch.object(shellmenu, "shell32", shell),
            mock.patch.object(shellmenu, "user32", user),
            mock.patch.object(shellmenu, "_vtbl", side_effect=vtbl),
            mock.patch.object(shellmenu, "_query_interface", return_value=None),
        ], ole, shell, user

    def test_vtable_includes_menu_message_methods(self):
        names = [f[0] for f in shellmenu.IContextMenu3Vtbl._fields_]
        self.assertEqual(names[-2:], ["HandleMenuMsg", "HandleMenuMsg2"])
        self.assertEqual(shellmenu.IID_ICONTEXTMENU3.Data1, 0xBCFCE0A0)

    def test_failed_invoke_falls_back_to_shell_execute(self):
        patches, ole, shell, user = self._mocked_menu(-1, 42)
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            self.assertTrue(shellmenu.show_context_menu("C:\\x.lnk", 0, 10, 10))
        shell.ShellExecuteW.assert_called_once()
        self.assertEqual(shell.ShellExecuteW.call_args[0][1], "open")
        ole.CoUninitialize.assert_called_once_with()

    def test_failed_invoke_and_execute_reports_failure(self):
        patches, ole, shell, user = self._mocked_menu(-1, 0)
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            self.assertFalse(shellmenu.show_context_menu("C:\\x.lnk", 0, 10, 10))
        self.assertIn("Invoke hr=", shellmenu.LAST_ERROR)

    def test_successful_invoke_needs_no_shell_execute(self):
        patches, ole, shell, user = self._mocked_menu(0, 0)
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            self.assertTrue(shellmenu.show_context_menu("C:\\x.lnk", 0, 10, 10))
        shell.ShellExecuteW.assert_not_called()
