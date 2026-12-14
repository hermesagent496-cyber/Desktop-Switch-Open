#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pending release after v5.38, item 1: shell namespace icons in a box
(This PC, Recycle Bin, ...) get the full native Windows context menu on
right-click, like ordinary file shortcuts do.

Previously on_group_menu skipped the native route for every name starting
with "::" and always showed the small two-item Qt menu.  The desktop
IShellFolder parses "::{CLSID}" names fine, so the same shellmenu route
works; the small menu remains only as a fallback when the native route
fails.
"""
import ctypes
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

THIS_PC = "::{20D04FE0-3AEA-1069-A2D8-08002B30309D}"
RECYCLE = "::{645FF040-5081-101B-9F08-00AA002F954E}"


def _on_group_menu_source():
    text = (ROOT / "ui_qt.py").read_text(encoding="utf-8")
    start = text.index("def on_group_menu")
    end = text.index("def remove_group_item_by_id", start)
    return text[start:end]


class WiringTests(unittest.TestCase):
    def test_namespace_names_use_the_native_route(self):
        src = _on_group_menu_source()
        self.assertIn("shellicons.SHELL_ITEMS.get(str(name)", src)
        self.assertIn("shellmenu.show_context_menu(target", src)

    def test_stored_aliases_map_to_clsid_parsing_names(self):
        import shellicons
        self.assertEqual(shellicons.SHELL_ITEMS["::computer"], THIS_PC)
        self.assertEqual(shellicons.SHELL_ITEMS["::recycle"], RECYCLE)

    def test_extra_item_follows_ui_language(self):
        src = _on_group_menu_source()
        self.assertIn('tr("Αφαίρεση από αυτό το κουτί")', src)
        self.assertNotIn('"Remove from this box"', src)

    def test_small_menu_stays_as_fallback(self):
        src = _on_group_menu_source()
        self.assertIn('menu.addAction(tr("Άνοιγμα")', src)
        self.assertIn('menu.addAction(tr("Αφαίρεση από αυτό το κουτί")', src)

    def test_no_corrupted_greek(self):
        src = _on_group_menu_source()
        self.assertNotIn("???", src)
        self.assertNotIn("\ufffd", src)


def _native_menu_count(name):
    """Query the native context menu for *name* without showing it."""
    import shellmenu as sm
    from ctypes import wintypes as wt

    ole32, shell32, user32 = sm.ole32, sm.shell32, sm.user32
    hr = ole32.CoInitializeEx(None, sm.COINIT_APARTMENTTHREADED)
    started = hr in (0, 1)
    if not started and hr != sm.RPC_E_CHANGED_MODE:
        raise unittest.SkipTest("COM init hr=%d" % hr)
    desktop = pidl = parent = child = pcm = None
    menu = None
    try:
        desktop = sm.VOIDP()
        shell32.SHGetDesktopFolder.argtypes = [ctypes.POINTER(sm.VOIDP)]
        shell32.SHGetDesktopFolder.restype = sm.HRESULT
        if shell32.SHGetDesktopFolder(ctypes.byref(desktop)) != 0:
            raise unittest.SkipTest("SHGetDesktopFolder failed")
        pidl = sm.VOIDP()
        folder_vtbl = sm._vtbl(desktop, sm.IShellFolderVtbl)
        if folder_vtbl.ParseDisplayName(
                desktop, None, None, name, None,
                ctypes.byref(pidl), None) != 0:
            raise unittest.SkipTest("ParseDisplayName failed for " + name)
        parent = sm.VOIDP()
        child = sm.VOIDP()
        shell32.SHBindToParent.argtypes = [
            sm.VOIDP, sm.REFIID, ctypes.POINTER(sm.VOIDP),
            ctypes.POINTER(sm.VOIDP)]
        shell32.SHBindToParent.restype = sm.HRESULT
        if shell32.SHBindToParent(
                pidl, ctypes.byref(sm.IID_ISHELLFOLDER),
                ctypes.byref(parent), ctypes.byref(child)) != 0:
            raise unittest.SkipTest("SHBindToParent failed")
        pcm = sm.VOIDP()
        parent_vtbl = sm._vtbl(parent, sm.IShellFolderVtbl)
        if parent_vtbl.GetUIObjectOf(
                parent, 0, 1, ctypes.byref(child),
                ctypes.byref(sm.IID_ICONTEXTMENU), None,
                ctypes.byref(pcm)) != 0:
            raise unittest.SkipTest("GetUIObjectOf failed")
        menu = user32.CreatePopupMenu()
        menu_vtbl = sm._vtbl(pcm, sm.IContextMenuVtbl)
        qr = int(menu_vtbl.QueryContextMenu(pcm, menu, 0, 1, 0x7FFF,
                                            sm.CMF_NORMAL))
        if qr < 0:
            raise unittest.SkipTest("QueryContextMenu hr=%d" % qr)
        user32.GetMenuItemCount.argtypes = [wt.HMENU]
        user32.GetMenuItemCount.restype = ctypes.c_int
        return int(user32.GetMenuItemCount(menu))
    finally:
        if menu:
            try:
                user32.DestroyMenu(menu)
            except Exception:
                pass
        sm._release(pcm, sm.IContextMenuVtbl)
        sm._release(parent, sm.IShellFolderVtbl)
        sm._release(desktop, sm.IShellFolderVtbl)
        try:
            if pidl is not None and pidl.value:
                ole32.CoTaskMemFree(pidl)
        except Exception:
            pass
        if started:
            ole32.CoUninitialize()


@unittest.skipUnless(os.name == "nt", "Windows shell only")
class NativeRouteTests(unittest.TestCase):
    def test_this_pc_has_a_native_menu(self):
        self.assertGreaterEqual(_native_menu_count(THIS_PC), 5)

    def test_recycle_bin_has_a_native_menu(self):
        self.assertGreaterEqual(_native_menu_count(RECYCLE), 5)


class ForegroundDismissTests(unittest.TestCase):
    """Item 2: the native menu must close on a click anywhere else on the
    desktop. TrackPopupMenu only cancels on an outside click while its
    owner window is the foreground window, and box windows are not
    activated by clicks, so show_context_menu must foreground the owner
    before tracking (and post WM_NULL afterwards)."""

    def _show_context_menu_source(self):
        text = (ROOT / "shellmenu.py").read_text(encoding="utf-8")
        start = text.index("def show_context_menu")
        return text[start:]

    def test_owner_is_foregrounded_before_tracking(self):
        src = self._show_context_menu_source()
        fg = src.index("SetForegroundWindow(owner_hwnd)")
        self.assertLess(fg, src.index("TrackPopupMenu("))

    def test_foreground_lock_escape_via_attach_thread_input(self):
        src = self._show_context_menu_source()
        self.assertIn("AttachThreadInput", src)
        self.assertIn("GetWindowThreadProcessId", src)

    def test_wm_null_posted_after_tracking(self):
        src = self._show_context_menu_source()
        track = src.index("TrackPopupMenu(")
        self.assertGreater(src.index("PostMessageW(owner_hwnd"), track)


if __name__ == "__main__":
    unittest.main()
