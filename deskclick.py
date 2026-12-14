#!/usr/bin/env pythonw
# -*- coding: utf-8 -*-
"""Undocumented triple left-click on the desktop.

No menu item, no setting, no message, no documentation.  Three left clicks in
the same small spot on the empty desktop toggle a completely clean desktop;
three more bring everything back.  A low-level mouse hook is used so it works
over Explorer's desktop, outside the Qt widget tree.
"""
import ctypes
import ctypes.wintypes as wt
import os
import time

WH_MOUSE_LL = 14
WM_LBUTTONDOWN = 0x0201
LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)
DESKTOP_CLASSES = ("SysListView32", "SHELLDLL_DefView", "Progman", "WorkerW")
CLICK_WINDOW = 0.75     # seconds
CLICK_RADIUS = 24       # pixels - a real triple-click, not three stray clicks


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", wt.POINT), ("mouseData", wt.DWORD),
                ("flags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.c_void_p)]


class DesktopTripleClick:
    def __init__(self, on_toggle, defer=None):
        self.on_toggle = on_toggle
        self.defer = defer or (lambda fn: fn())
        self._clicks = []
        self._handle = None
        self._proc_ref = HOOKPROC(self._hook_proc)
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.user32.WindowFromPoint.argtypes = [wt.POINT]
        self.user32.WindowFromPoint.restype = wt.HWND
        self.user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
        self.user32.GetWindowThreadProcessId.argtypes = [wt.HWND,
                                                         ctypes.POINTER(wt.DWORD)]
        self.user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC,
                                                  wt.HINSTANCE, wt.DWORD]
        self.user32.SetWindowsHookExW.restype = wt.HHOOK
        self.user32.UnhookWindowsHookEx.argtypes = [wt.HHOOK]
        self.user32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int,
                                               wt.WPARAM, wt.LPARAM]
        self.user32.CallNextHookEx.restype = LRESULT

    def install(self):
        if self._handle is not None:
            return True
        # Low-level hooks are called back in the installing process, so a NULL
        # module handle is correct - and avoids 64-bit HMODULE truncation.
        self._handle = self.user32.SetWindowsHookExW(
            WH_MOUSE_LL, self._proc_ref, None, 0)
        return bool(self._handle)

    def uninstall(self):
        if self._handle is not None:
            try:
                self.user32.UnhookWindowsHookEx(self._handle)
            except Exception:
                pass
            self._handle = None

    def _on_desktop(self, hwnd):
        if not hwnd:
            return False
        owner = wt.DWORD()
        self.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == os.getpid():
            return False                      # our boxes, our settings window
        name = ctypes.create_unicode_buffer(64)
        self.user32.GetClassNameW(hwnd, name, 64)
        return name.value in DESKTOP_CLASSES

    def _hook_proc(self, nCode, wParam, lParam):
        try:
            if nCode >= 0 and wParam == WM_LBUTTONDOWN:
                info = ctypes.cast(lParam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                x, y = info.pt.x, info.pt.y
                hwnd = self.user32.WindowFromPoint(wt.POINT(x, y))
                if self._on_desktop(hwnd):
                    now = time.monotonic()
                    self._clicks = [entry for entry in self._clicks
                                    if now - entry[0] <= CLICK_WINDOW]
                    if not self._clicks or (abs(x - self._clicks[0][1]) <= CLICK_RADIUS
                                            and abs(y - self._clicks[0][2]) <= CLICK_RADIUS):
                        self._clicks.append((now, x, y))
                        if len(self._clicks) >= 3:
                            self._clicks.clear()
                            self.defer(self.on_toggle)
                    else:
                        self._clicks = [(now, x, y)]
        except Exception:
            pass
        return self.user32.CallNextHookEx(self._handle, nCode, wParam, lParam)
