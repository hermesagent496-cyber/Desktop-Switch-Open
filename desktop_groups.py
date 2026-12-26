#!/usr/bin/env pythonw
# -*- coding: utf-8 -*-
"""Group boxes on the desktop - PyQt6 version.
A box is a frameless window with a coloured title bar and a grid of shortcuts.
"""
import ctypes
import hashlib
import math
import os
import re
import shutil
import subprocess
import time
from ctypes import wintypes as wt
from pathlib import Path
import sys
from types import SimpleNamespace
from urllib.parse import unquote

try:
    # Import the core image module only; the Tk photo bridge is loaded lazily
    # by the legacy load_photo helper and is not needed during startup.
    from PIL import Image
except Exception:
    Image = None

# PyQt6 imports
from PyQt6.QtWidgets import (QWidget, QFrame, QLabel, QVBoxLayout, QHBoxLayout,
                             QGridLayout, QApplication, QColorDialog, QSpinBox,
                             QComboBox, QDialog, QDialogButtonBox, QSizePolicy)
from PyQt6.QtCore import (Qt, QPoint, QSize, QRect, QPropertyAnimation, QEasingCurve,
                          pyqtSignal, QTimer, QMimeData, QUrl, QAbstractNativeEventFilter,
                          QEvent)
from PyQt6.QtGui import (QColor, QFont, QPixmap, QPainter, QBrush, QLinearGradient,
                         QPen, QDrag, QIcon, QCursor, QPainterPath, QGuiApplication)
from PyQt6.QtWidgets import QGraphicsDropShadowEffect

try:
    import core
except Exception:
    # Keep a safe fallback: core may already be loaded by the launcher.
    core = sys.modules.get("core")

try:
    import shellicons
except Exception:
    shellicons = None

try:
    import vdesk
except Exception:
    # Native virtual-desktop binding is an enhancement; hide/show still works.
    vdesk = None


def is_dead_shortcut(path):
    """A .lnk whose target was uninstalled (ghost icon).

    Only shortcuts we can resolve are ever called dead - that avoids removing
    valid special/UWP links just because their target is not a plain file.
    """
    path = Path(path)
    if path.suffix.lower() != ".lnk" or shellicons is None or not path.is_file():
        return False
    try:
        target = shellicons.resolve_shortcut(path)
    except Exception:
        return False
    if not target:
        return False
    lowered = target.lower()
    if lowered.startswith(("shell:", "::{", "http:", "https:", "ms-settings:",
                           "ms-store:", "microsoft.windows.")):
        return False
    return not Path(os.path.expandvars(target)).exists()


# Constants
BOX_ALPHA = 0.92
DEFAULT_COLOR = "#c46a1b"
TEXT = "#f6f1ea"
SUBTEXT = "#efe0d2"
ICON_SIZE = 48
PAD = 6
TITLE_H = 34
MIN_SLOTS = 3
MIN_ICON, MAX_ICON = 24, 72
MIN_GAP, MAX_GAP, DEFAULT_GAP = 0, 40, 8
CORNER_RADIUS = 12
SHADOW_BLUR = 20
SHADOW_OFFSET = 4

# Windows API
user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)

GWL_EXSTYLE = -20
WS_EX_NOACTIVATE = 0x08000000
WM_DROPFILES = 0x0233
GA_ROOT = 2
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWCP_ROUND = 2
SW_RESTORE = 9
SW_SHOWNOACTIVATE = 4
DWMWA_SYSTEMBACKDROP_TYPE = 38
DWMSBT_TRANSIENTWINDOW = 3  # Acrylic

# The Windows desktop icons are virtual shell folders: dragging them out of
# Explorer gives an HDROP with a CLSID path (or a shell: URL), not a real file.
# Recognise those here so a Fences-style drag from the desktop can put them
# straight into a box.
SHELL_DROP_GUIDS = {
    "20D04FE0-3AEA-1069-A2D8-08002B30309D": "::computer",
    "645FF040-5081-101B-9F08-00AA002F954E": "::recycle",
    "F02C1A0D-BE21-4350-88B0-7367FC96EF3C": "::network",
    "26EE0668-A00A-44D7-9371-BEB064C98683": "::control",
}
SHELL_DROP_SCHEMES = {
    "shell:mycomputerfolder": "::computer",
    "shell:recyclebinfolder": "::recycle",
    "shell:networkplacesfolder": "::network",
    "shell:controlpanelfolder": "::control",
}
SHELL_DROP_NAMES = {
    "this pc": "::computer", "my computer": "::computer",
    "ο υπολογιστής μου": "::computer", "ο υπολογισης μου": "::computer",
    "recycle bin": "::recycle", "κάδος ανακύκλωσης": "::recycle",
    "καδος ανακυκλωσης": "::recycle",
    "network": "::network", "δίκτυο": "::network", "δικτυο": "::network",
    "control panel": "::control", "πίνακας ελέγχου": "::control",
    "πινακας ελεγχου": "::control",
}
_SHELL_GUID_RE = re.compile(
    r"\{?([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\}?",
    re.IGNORECASE)


def shell_key_from_drop(text):
    """Return ::computer / ::recycle / ... for a shell item, else None."""
    if not text:
        return None
    value = unquote(str(text)).replace("/", "\\")
    match = _SHELL_GUID_RE.search(value)
    if match:
        return SHELL_DROP_GUIDS.get(match.group(1).upper())
    low = value.strip().lower().lstrip("\\").rstrip("\\")
    for scheme, key in SHELL_DROP_SCHEMES.items():
        if low.startswith(scheme):
            return key
    # A bare display name can arrive without a CLSID.  Only treat it as a
    # virtual icon when there is no file/folder path around it, so a real
    # "This PC.lnk" shortcut is still copied as an ordinary file.
    if "\\" in low or ":" in low:
        return None
    return SHELL_DROP_NAMES.get(low)


def drop_items(mime):
    """Split a Qt drop into virtual shell keys and ordinary files."""
    shells, paths = [], []
    for url in mime.urls():
        local = url.toLocalFile()
        key = shell_key_from_drop(local) or shell_key_from_drop(url.toString())
        if key:
            if key not in shells:
                shells.append(key)
        elif local:
            paths.append(local)
    if mime.hasText():
        key = shell_key_from_drop(mime.text())
        if key and key not in shells:
            shells.append(key)
    return shells, paths


def send_to_recycle_bin(paths):
    """Send files to the Windows Recycle Bin instead of deleting them."""
    paths = [str(p) for p in paths if p]
    if not paths:
        return True
    try:
        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [("hwnd", wt.HWND), ("wFunc", wt.UINT),
                        ("pFrom", wt.LPCWSTR), ("pTo", wt.LPCWSTR),
                        ("fFlags", ctypes.c_uint16),
                        ("fAnyOperationsAborted", wt.BOOL),
                        ("hNameMappings", ctypes.c_void_p),
                        ("lpszProgressTitle", wt.LPCWSTR)]

        op = SHFILEOPSTRUCTW()
        op.hwnd = None
        op.wFunc = 3  # FO_DELETE
        op.pFrom = "\0".join(paths) + "\0\0"
        op.pTo = None
        op.fFlags = 0x0040 | 0x0010 | 0x0004 | 0x0400  # UNDO | NOCONFIRM | SILENT | NOERRORUI
        result = shell32.SHFileOperationW(ctypes.byref(op))
        return result == 0
    except Exception:
        return False


# --- Fences-style drag from the real Windows desktop -----------------------
# Explorer has repeatedly proven unreliable at delivering WM_DROPFILES / OLE
# drops to a bottom-most tool window.  Watch the mouse directly instead: when
# a drag starts on one of the four virtual desktop icons and ends over a box,
# put that icon in the box.  Both paths stay active - add_shell_items() ignores
# duplicates, so a drop that also arrives through Qt is harmless.
LVM_FIRST = 0x1000
LVM_HITTEST = 0x1012
LVM_GETITEMTEXTW = 0x1073
LVM_GETITEMCOUNT = LVM_FIRST + 4
LVM_GETITEMPOSITION = LVM_FIRST + 16
LVM_SETITEMPOSITION = LVM_FIRST + 15
LVHT_ONITEM = 0x0002 | 0x0004 | 0x0008
VK_LBUTTON = 0x01
PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020
PROCESS_VM_OPERATION = 0x0008
PROCESS_QUERY_INFORMATION = 0x0400
MEM_COMMIT = 0x1000
MEM_RELEASE = 0x8000


class LVHITTESTINFO(ctypes.Structure):
    _fields_ = [("pt", wt.POINT), ("flags", wt.UINT), ("iItem", ctypes.c_int),
                ("iGroup", ctypes.c_int)]


class LVITEMW(ctypes.Structure):
    _fields_ = [("mask", wt.UINT), ("iItem", ctypes.c_int), ("iSubItem", ctypes.c_int),
                ("state", wt.UINT), ("stateMask", wt.UINT), ("pszText", ctypes.c_void_p),
                ("cchTextMax", ctypes.c_int), ("iImage", ctypes.c_int),
                ("iIndent", ctypes.c_int), ("iGroupId", ctypes.c_int),
                ("cColumns", wt.UINT), ("puColumns", ctypes.POINTER(wt.UINT)),
                ("piColFmt", ctypes.POINTER(ctypes.c_int)), ("iGroup", ctypes.c_int)]


def _find_desktop_listview():
    try:
        prog = user32.FindWindowExW(None, None, "Progman", None)
        view = user32.FindWindowExW(prog, None, "SHELLDLL_DefView", None)
        if not view:
            child = None
            while True:
                child = user32.FindWindowExW(None, child, "WorkerW", None)
                if not child:
                    break
                view = user32.FindWindowExW(child, None, "SHELLDLL_DefView", None)
                if view:
                    break
        if not view:
            return None
        return user32.FindWindowExW(view, None, "SysListView32", None)
    except Exception:
        return None


class _DesktopDragWatcher:
    """Detect dragging a shell icon from Explorer's desktop ListView."""

    def __init__(self, manager):
        self.manager = manager
        self._press = None
        self._lv = None
        self._pid = None
        self.timer = QTimer()
        self.timer.setInterval(60)
        self.timer.timeout.connect(self.poll)

    def start(self):
        self.timer.start()

    def stop(self):
        self.timer.stop()

    def _listview(self):
        try:
            if self._lv and user32.IsWindow(self._lv):
                return self._lv
            lv = _find_desktop_listview()
            if lv:
                self._lv = lv
            return lv
        except Exception:
            return None

    def _item_at(self, x, y):
        """Return the desktop icon's label under a physical screen point."""
        lv = self._listview()
        if not lv:
            return None
        try:
            pt = wt.POINT(x, y)
            user32.ScreenToClient(lv, ctypes.byref(pt))
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(lv, ctypes.byref(pid))
            handle = ctypes.windll.kernel32.OpenProcess(
                PROCESS_VM_READ | PROCESS_VM_WRITE | PROCESS_VM_OPERATION |
                PROCESS_QUERY_INFORMATION, False, pid.value)
            if not handle:
                return None
            k32 = ctypes.windll.kernel32
            hit_remote = text_remote = item_remote = None
            try:
                k32.VirtualAllocEx.restype = ctypes.c_void_p
                k32.VirtualAllocEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                               ctypes.c_size_t, wt.DWORD, wt.DWORD]
                k32.ReadProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                                  ctypes.c_void_p, ctypes.c_size_t,
                                                  ctypes.POINTER(ctypes.c_size_t)]
                k32.WriteProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                                   ctypes.c_void_p, ctypes.c_size_t,
                                                   ctypes.POINTER(ctypes.c_size_t)]
                hit_remote = k32.VirtualAllocEx(handle, None, ctypes.sizeof(LVHITTESTINFO),
                                                MEM_COMMIT, 0x04)
                if not hit_remote:
                    return None
                hit = LVHITTESTINFO()
                hit.pt = pt
                k32.WriteProcessMemory(handle, ctypes.c_void_p(hit_remote),
                                       ctypes.byref(hit), ctypes.sizeof(hit), None)
                user32.SendMessageW(lv, LVM_HITTEST, 0, hit_remote)
                k32.ReadProcessMemory(handle, ctypes.c_void_p(hit_remote),
                                      ctypes.byref(hit), ctypes.sizeof(hit), None)
                if not (hit.flags & LVHT_ONITEM) or hit.iItem < 0:
                    return None

                text_remote = k32.VirtualAllocEx(handle, None, 520, MEM_COMMIT, 0x04)
                item_remote = k32.VirtualAllocEx(handle, None, ctypes.sizeof(LVITEMW),
                                                 MEM_COMMIT, 0x04)
                if not text_remote or not item_remote:
                    return None
                item = LVITEMW()
                item.iItem = hit.iItem
                item.iSubItem = 0
                item.pszText = ctypes.c_void_p(text_remote)
                item.cchTextMax = 260
                k32.WriteProcessMemory(handle, ctypes.c_void_p(item_remote),
                                       ctypes.byref(item), ctypes.sizeof(item), None)
                user32.SendMessageW(lv, LVM_GETITEMTEXTW, hit.iItem, item_remote)
                buf = ctypes.create_unicode_buffer(260)
                k32.ReadProcessMemory(handle, ctypes.c_void_p(text_remote),
                                      ctypes.byref(buf), 520, None)
                return buf.value
            except Exception:
                return None
            finally:
                for remote in (hit_remote, text_remote, item_remote):
                    if remote:
                        try:
                            k32.VirtualFreeEx(handle, ctypes.c_void_p(remote), 0, MEM_RELEASE)
                        except Exception:
                            pass
                try:
                    k32.CloseHandle(handle)
                except Exception:
                    pass
        except Exception:
            return None

    def _box_at(self, x, y):
        for box in reversed(list(self.manager.boxes)):
            try:
                rect = wt.RECT()
                user32.GetWindowRect(int(box.hwnd), ctypes.byref(rect))
                if (rect.left <= x <= rect.right and rect.top <= y <= rect.bottom):
                    return box
            except Exception:
                continue
        return None

    def poll(self):
        try:
            down = bool(user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000)
            pos = wt.POINT()
            user32.GetCursorPos(ctypes.byref(pos))
            x, y = pos.x, pos.y
            if down and self._press is None:
                name = self._item_at(x, y)
                key = shell_key_from_drop(name) if name else None
                if key:
                    self._press = (x, y, key, False)
            elif down and self._press is not None:
                px, py, key, moved = self._press
                if not moved and abs(x - px) + abs(y - py) >= 12:
                    self._press = (px, py, key, True)
            elif not down and self._press is not None:
                _, _, key, moved = self._press
                self._press = None
                if moved:
                    box = self._box_at(x, y)
                    if box is not None:
                        self.manager._log("-> " + key)
                        self.manager.add_shell_items(box, [key])
        except Exception as exc:
            self._press = None
            try:
                self.manager._log("desktop drag watch failed: " + repr(exc))
            except Exception:
                pass


# ctypes setup
user32.GetAncestor.restype = wt.HWND
user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
shell32.DragAcceptFiles.argtypes = [wt.HWND, wt.BOOL]
user32.SetWindowLongW.restype = ctypes.c_long
user32.SetWindowLongW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_long]
user32.GetWindowLongW.restype = ctypes.c_long
user32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
user32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
shell32.DragQueryFileW.restype = wt.UINT
shell32.DragQueryFileW.argtypes = [wt.HANDLE, wt.UINT, wt.LPWSTR, wt.UINT]
shell32.DragFinish.argtypes = [wt.HANDLE]
user32.FindWindowExW.restype = wt.HWND
user32.FindWindowExW.argtypes = [wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR]
user32.IsWindow.restype = wt.BOOL
user32.IsWindow.argtypes = [wt.HWND]
user32.IsIconic.restype = wt.BOOL
user32.IsIconic.argtypes = [wt.HWND]
user32.IsWindowVisible.restype = wt.BOOL
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.ShowWindow.restype = wt.BOOL
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.ScreenToClient.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.SendMessageW.restype = ctypes.c_ssize_t
user32.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.GetTopWindow.argtypes = [wt.HWND]
user32.GetTopWindow.restype = wt.HWND
user32.GetWindow.argtypes = [wt.HWND, wt.UINT]
user32.GetWindow.restype = wt.HWND
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wt.UINT]
user32.SetWindowPos.restype = wt.BOOL

# --- Show desktop: keep boxes above the wallpaper, below every application ---
GW_HWNDNEXT = 2
GW_HWNDPREV = 3
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_NOOWNERZORDER = 0x0200
_PIN_FLAGS = SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_NOOWNERZORDER


def desktop_layer_hwnd():
    """HWND of the WorkerW (or Progman) that hosts the desktop icons."""
    try:
        child = None
        while True:
            child = user32.FindWindowExW(None, child, "WorkerW", None)
            if not child:
                break
            if user32.FindWindowExW(child, None, "SHELLDLL_DefView", None):
                return int(child)
        prog = user32.FindWindowExW(None, None, "Progman", None)
        return int(prog) if prog else None
    except Exception:
        return None


def pin_above_desktop(hwnd, layer=None):
    """Put a box immediately above the desktop layer, below all applications.

    Show Desktop hides tool windows that sit at the very bottom of the
    Z-order.  Re-inserting them just above the desktop keeps them visible
    without ever covering a real application window.
    """
    try:
        if not hwnd or not user32.IsWindow(hwnd):
            return False
        if layer is None:
            layer = desktop_layer_hwnd()
        if not layer:
            return False
        # SetWindowPos(hwnd, layer) inserts *below* layer.  Insert after the
        # window directly above the layer, so the box lands just above it -
        # never higher, or it would cover the applications.
        before = user32.GetWindow(layer, GW_HWNDPREV)
        if not before:
            return False  # no predecessor: inserting here would cover every app
        if int(before) == int(hwnd):
            return True  # already directly above the desktop
        return bool(user32.SetWindowPos(hwnd, before, 0, 0, 0, 0, _PIN_FLAGS))
    except Exception:
        return False


def monitors():
    rects = []
    def collect(hmonitor, hdc, lprect, lparam):
        rect = lprect.contents
        rects.append((rect.left, rect.top, rect.right, rect.bottom))
        return True
    try:
        MONITORENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HMONITOR, wt.HDC,
                                             ctypes.POINTER(wt.RECT), wt.LPARAM)
        user32.EnumDisplayMonitors.restype = wt.BOOL
        user32.EnumDisplayMonitors.argtypes = [wt.HDC, ctypes.c_void_p,
                                               MONITORENUMPROC, wt.LPARAM]
        user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(collect), 0)
    except Exception:
        return []
    return rects


def screen_bounds():
    try:
        left = user32.GetSystemMetrics(76)
        top = user32.GetSystemMetrics(77)
        width = user32.GetSystemMetrics(78)
        height = user32.GetSystemMetrics(79)
        if width > 0 and height > 0:
            return left, top, left + width, top + height
    except Exception:
        pass
    return 0, 0, 1920, 1080


def work_area(point=None):
    """Rectangle of the monitor the box is on, excluding the taskbar."""
    try:
        screen = QGuiApplication.screenAt(point) if point is not None else None
        if screen is None:
            # Pointer can be dragged past the last monitor - use the monitor
            # the box lives on instead of falling back to the virtual screen
            # (which would let it hide behind the taskbar).
            screen = QGuiApplication.primaryScreen()
        if screen is not None:
            return screen.availableGeometry()
    except Exception:
        pass
    left, top, right, bottom = screen_bounds()
    return QRect(left, top, right - left, bottom - top)


def clamp_box_position(x, y, width, height, anchor=None):
    """Keep the whole box inside the visible desktop (never behind the tray)."""
    area = work_area(anchor or QPoint(x + width // 2, y + height // 2))
    left, top = area.left(), area.top()
    max_x = max(left, area.right() - width)
    max_y = max(top, area.bottom() - height)
    nx = min(max(x, left), max_x)
    ny = min(max(y, top), max_y)
    return nx, ny


def visible_position(group):
    try:
        x = int(group.get("x", 60))
        y = int(group.get("y", 60))
    except (TypeError, ValueError):
        x, y = 60, 60
    width, height = estimate_size(group)
    return clamp_box_position(x, y, width, height)


def _int_or(value, default):
    """Config values saved by older builds can be null - fall back safely."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def box_metrics(group):
    """Geometry shared by the box window and by free-spot estimation."""
    size = max(MIN_ICON, min(MAX_ICON, _int_or(group.get("size"), ICON_SIZE)))
    gap = max(MIN_GAP, min(MAX_GAP, _int_or(group.get("gap"), DEFAULT_GAP)))
    label_px = max(8, round(size * 0.192))  # 20% below the previous 0.24
    cell_w = size + 14 + gap
    cell_h = size + 42 + gap
    return size, gap, label_px, cell_w, cell_h


def estimate_size(group):
    size, gap, label_px, cell_w, cell_h = box_metrics(group)
    columns = max(1, _int_or(group.get("columns"), 4))
    items = len(group.get("items") or [])
    rows = max(1, math.ceil(max(items, MIN_SLOTS) / columns))
    natural_w = columns * cell_w + 2 * PAD
    natural_h = 40 + rows * cell_h + 2 * PAD
    if group.get("rolled"):
        # A rolled-up box occupies only its title bar.  Placement/clamping
        # must use that height, not the hidden full size.
        return (max(natural_w, _int_or(group.get("w"), natural_w)), TITLE_H)
    return (max(natural_w, _int_or(group.get("w"), natural_w)),
            max(natural_h, _int_or(group.get("h"), natural_h)))


def find_free_spot(groups, new_group, margin=14):
    width, height = estimate_size(new_group)
    # Use the visible work area: the taskbar is not desktop space.
    area = work_area()
    left, top, right, bottom = area.left(), area.top(), area.right(), area.bottom()
    taken = []
    for group in groups:
        gx, gy = visible_position(group)
        gw, gh = estimate_size(group)
        taken.append((gx - margin, gy - margin, gx + gw + margin, gy + gh + margin))

    def clashes(x, y):
        for l, t, r, b in taken:
            if x < r and x + width > l and y < b and y + height > t:
                return True
        return False

    step = 20
    for y in range(top + 40, max(top + 40, bottom - height), step):
        for x in range(left + 40, max(left + 40, right - width), step):
            if not clashes(x, y):
                return clamp_box_position(x, y, width, height)
    return clamp_box_position(left + 40, top + 40, width, height)


def icon_spacing(positions):
    """(dx, dy) of the desktop icon grid, derived from the icons themselves."""
    def axis(values):
        uniq = sorted({int(v) for v in values})
        diffs = [b - a for a, b in zip(uniq, uniq[1:]) if b - a >= 24]
        return min(diffs) if diffs else None

    points = [(int(p[0]), int(p[1])) for p in positions or []]
    sx = axis(p[0] for p in points) or 92
    sy = axis(p[1] for p in points) or 92
    return (max(48, min(int(sx), 180)), max(48, min(int(sy), 180)))


def rects_overlap(a, b):
    """True when (x, y, w, h) rects a and b share any area."""
    return (a[0] < b[0] + b[2] and a[0] + a[2] > b[0]
            and a[1] < b[1] + b[3] and a[1] + a[3] > b[1])


def icon_is_covered(pos, box_rects, cell):
    """True when the icon cell at pos touches any box rectangle."""
    rect = (int(pos[0]), int(pos[1]), int(cell[0]), int(cell[1]))
    return any(rects_overlap(rect, r) for r in box_rects or [])


def find_free_icon_spot(positions, box_rects, area, exclude=None):
    """First grid cell (scanning rows, then columns) that is free.

    positions: top-left logical points of the desktop icons now shown.
    box_rects: (x, y, w, h) of the visible boxes on this desktop.
    area:    (left, top, right, bottom) of the visible work area.
    exclude: a position to ignore (the icon being moved itself).
    Returns (x, y) or None when every cell is taken or covered.
    """
    left, top, right, bottom = (int(v) for v in area)
    points = [(int(p[0]), int(p[1])) for p in positions or []]
    sx, sy = icon_spacing(points)
    if points:
        origin_x = min(p[0] for p in points)
        origin_y = min(p[1] for p in points)
    else:
        origin_x, origin_y = left + 8, top + 8
    origin_x = max(left, min(origin_x, max(left, right - sx)))
    origin_y = max(top, min(origin_y, max(top, bottom - sy)))
    excluded = (int(exclude[0]), int(exclude[1])) if exclude else None
    y = origin_y
    while y + sy <= bottom:
        x = origin_x
        while x + sx <= right:
            occupied = False
            for p in points:
                if excluded is not None and p == excluded:
                    continue
                if abs(p[0] - x) < sx * 0.6 and abs(p[1] - y) < sy * 0.6:
                    occupied = True
                    break
            if not occupied and not icon_is_covered((x, y), box_rects, (sx, sy)):
                return (x, y)
            x += sx
        y += sy
    return None


class OutlinedLabel(QLabel):
    """Word-wrapped label on a soft dark chip - readable on any box colour.

    No text outline: a rounded translucent chip behind the white text gives
    crisp letters even on pale green boxes, without the muddy stroke look.
    """

    def __init__(self, text="", parent=None, font_size=11, colour="#ffffff"):
        super().__init__(text, parent)
        self._font_size = font_size
        self._colour = QColor(colour)
        self._chip = QColor(12, 24, 16, 130)  # soft shadow-like tint, not a hard chip
        self._wrap_width = 0
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font = QFont("Segoe UI", font_size, QFont.Weight.DemiBold)
        self.setFont(font)

    def set_wrap_width(self, px):
        """Pin the wrap width to the cell, not to QLabel's sizeHint."""
        self._wrap_width = max(12, int(px))

    def set_font_size(self, font_size):
        self._font_size = font_size
        font = QFont("Segoe UI", font_size, QFont.Weight.DemiBold)
        self.setFont(font)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = self.font()
        metrics = painter.fontMetrics()
        # Wrap to the available width so long names stay inside the cell.  A
        # single word wider than the cell (KasperskyTDSSKillerPortable.exe,
        # DiskSpeedTest.exe - Shortcut) used to be drawn raw and got clipped
        # mid-word; elide it with an ellipsis instead.
        avail = max(12, (self._wrap_width or self.width()) - 8)
        words = []
        for word in self.text().split():
            if metrics.horizontalAdvance(word) > avail:
                word = metrics.elidedText(word, Qt.TextElideMode.ElideRight, avail)
            words.append(word)
        lines = []
        for word in words:
            if lines and metrics.horizontalAdvance(lines[-1] + " " + word) <= avail:
                lines[-1] = lines[-1] + " " + word
            else:
                lines.append(word)
        line_height = metrics.lineSpacing()
        # Never draw more lines than the label can hold.
        max_lines = max(1, (self.height() - 4) // max(1, line_height))
        if len(lines) > max_lines:
            lines = lines[:max_lines]
            lines[-1] = metrics.elidedText(lines[-1] + " …",
                                           Qt.TextElideMode.ElideRight, avail)
        pad_x, pad_y = 5, 2
        lines = lines or [""]  # an empty box name must not break painting
        chip_w = max(metrics.horizontalAdvance(line) for line in lines) + pad_x * 2
        chip_h = line_height * len(lines) + pad_y * 2
        chip_x = (self.width() - chip_w) / 2
        chip_y = (self.height() - chip_h) / 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(self._chip))
        painter.drawRoundedRect(int(chip_x), int(chip_y), int(chip_w), int(chip_h), 5, 5)

        y = chip_y + pad_y + metrics.ascent()
        painter.setPen(QPen(self._colour))
        for line in lines:
            width = metrics.horizontalAdvance(line)
            painter.drawText(int((self.width() - width) / 2), int(y), line)
            y += line_height


def shade(color, factor):
    try:
        value = color.lstrip("#")
        red, green, blue = (int(value[i:i + 2], 16) for i in (0, 2, 4))
    except (ValueError, IndexError):
        red, green, blue = (47, 59, 82)
    if factor <= 1:
        red, green, blue = (int(c * factor) for c in (red, green, blue))
    else:
        red, green, blue = (min(255, int(c + (255 - c) * (factor - 1)))
                            for c in (red, green, blue))
    return "#%02x%02x%02x" % (red, green, blue)


def rgba(color, alpha):
    """Return an rgba() string from a hex colour and an 0-255 alpha."""
    try:
        value = color.lstrip("#")
        red, green, blue = (int(value[i:i + 2], 16) for i in (0, 2, 4))
    except (ValueError, IndexError):
        red, green, blue = (47, 59, 82)
    return "rgba(%d,%d,%d,%d)" % (red, green, blue, max(0, min(255, alpha)))


def load_photo(path, size=ICON_SIZE):
    """Return a PhotoImage for backward compatibility with manager.py."""
    if Image is None:
        return None
    pil_image = load_pil_image(path, size)
    if pil_image is None:
        return None
    try:
        from PIL import ImageTk
        return ImageTk.PhotoImage(pil_image)
    except Exception:
        return None

def load_pil_image(path, size=ICON_SIZE):
    if shellicons is not None:
        try:
            image = shellicons.image_for(path, size)
            if image is not None:
                return image
        except Exception:
            pass
    # Fallback: use shell32 icon
    info = ctypes.Structure()  # placeholder
    return None


def _box_icon_cache_path(path, size):
    """Disk path for a box icon, keyed by absolute path, stamp and size."""
    stat = photo_stamp(path)
    if stat is None:
        return None
    try:
        app_dir = Path(core.APP_DIR) if core is not None and hasattr(core, "APP_DIR") \
            else Path(__file__).resolve().parent
        raw = f"{Path(path).resolve()}|{stat[0]}|{stat[1]}|{size}".encode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()
        return app_dir / "icon_cache" / "boxes" / (digest + ".png")
    except Exception:
        return None


def cached_pil_image(path, size=ICON_SIZE):
    """Load a box icon from the on-disk cache, filling it on the first use.

    Shell icon extraction is one of the slowest cold-login steps; the cache
    makes later logins paint the boxes from small PNG files instead.
    """
    cache = _box_icon_cache_path(path, size)
    if cache is not None:
        try:
            if cache.is_file() and Image is not None:
                with Image.open(cache) as cached:
                    return cached.convert("RGBA").copy()
        except Exception:
            pass
    if not Path(path).exists():
        return None
    image = load_pil_image(path, size)
    if image is not None and cache is not None:
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            tmp = cache.with_name(cache.stem + f".{os.getpid()}.tmp.png")
            out = image.convert("RGBA") if getattr(image, "mode", None) != "RGBA" else image
            out.save(tmp, "PNG")
            os.replace(tmp, cache)
        except Exception:
            pass
    return image


def photo_stamp(path):
    """(mtime_ns, size) of a file, for cache-busting box icons.

    If a shortcut file is rewritten (new custom icon, new target), its
    stamp changes and the cached pixmap must not be reused.
    """
    try:
        stat = Path(path).stat()
        return stat.st_mtime_ns, stat.st_size
    except Exception:
        return None


def pil_to_pixmap(pil_image, size=None):
    """Convert PIL Image to QPixmap."""
    if pil_image is None:
        return None
    if size:
        pil_image = pil_image.resize((size, size), __import__("PIL.Image").Image.LANCZOS)
    from PIL.ImageQt import ImageQt
    qimage = ImageQt(pil_image)
    return QPixmap.fromImage(qimage)


# ============================================================
# GroupBox - PyQt6 QWidget
# ============================================================

class _Cell(QFrame):
    """A grid cell with real Qt event overrides (monkey-patched methods are
    not reliably called by Qt's virtual event dispatch)."""

    def __init__(self, box, name):
        super().__init__(box.body)
        self.box = box
        self.name = name
        # Forward plain hover moves to the box so it can restore the arrow
        # cursor after a resize.  Without tracking Qt sends no move events
        # while no button is held.
        self.setMouseTracking(True)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            if self.name is None:
                self.box.manager.add_menu(self.box, event)
            else:
                self.box._context_menu(self.name, event)
            return
        if self.name is None:
            self.box.manager.add_menu(self.box, event)
        else:
            self.box._tile_press(event, self.name)

    def mouseReleaseEvent(self, event):
        if self.name is not None:
            self.box._tile_release(event, self.name)


class GroupBox(QWidget):
    """One coloured box with shortcut icons inside it."""

    def __init__(self, manager, group, folder, desktop_id=None):
        super().__init__()
        self.manager = manager
        self.group = group
        self.folder = Path(folder)
        # Windows can keep this window on its own virtual desktop instead of
        # showing it everywhere until we hide it on a desktop switch.
        self._desktop_id = desktop_id
        self._drag_pos = None
        self._drag_name = None
        self._ghost = None
        self._alive = True
        self._drag_active = False
        self._drop_guard_until = 0.0  # ignore the tail of an Explorer drop
        self._resize_edge = None
        self._resize_start = None
        self._mouse_grabbed = False
        self._grid_rows = 0
        self._pending_timers = []
        self._rolled = bool(group.get("rolled", False))
        # Base position the user chose.  Layout shifts (rolling a box open
        # pushes the ones below it down) move the widget but never this value,
        # so closing the box returns everything to where it was.
        self._base_x = int(group.get("x", 80))
        self._base_y = int(group.get("y", 80))

        self.color = group.get("color") or DEFAULT_COLOR
        (self.icon_size, self.gap, self.label_font_size,
         self.cell_w, self.cell_h) = box_metrics(group)
        self.columns = max(1, int(group.get("columns", 4)))

        # Window setup - boxes belong to the desktop, they must never cover
        # the applications the user is working in.
        # No WindowStaysOnBottomHint: Qt fights any native SetWindowPos we do,
        # which pushes the boxes behind the wallpaper when Windows shows the
        # desktop.  We keep them just above the desktop layer ourselves.
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint |
                            Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowOpacity(BOX_ALPHA)
        self.setAcceptDrops(True)
        # Hover feedback is handled in mouseMoveEvent.  Qt does not deliver
        # move events without a pressed button unless tracking is on, which is
        # why a resize cursor used to stay stuck on the box afterwards.
        self.setMouseTracking(True)

        x, y = visible_position(group)
        self.move(x, y)

        # Main layout
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)

        # Title bar
        self.title_bar = QFrame(self)
        self.title_bar.setFixedHeight(TITLE_H)
        self.title_bar.setStyleSheet(f"""
            QFrame {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 {rgba(shade(self.color, 0.85), 210)}, stop:1 {rgba(shade(self.color, 0.6), 210)});
                border-top-left-radius: {CORNER_RADIUS}px;
                border-top-right-radius: {CORNER_RADIUS}px;
                border: 1px solid {rgba(shade(self.color, 1.5), 130)};
                border-bottom: 0;
            }}
        """)
        self.title_bar.setCursor(Qt.CursorShape.SizeAllCursor)

        title_layout = QHBoxLayout(self.title_bar)
        title_layout.setContentsMargins(10, 0, 10, 0)

        self.title_label = OutlinedLabel(group.get("name", "Box"), self.title_bar,
                                         font_size=15, colour="#ffffff")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignVCenter |
                                      Qt.AlignmentFlag.AlignLeft)
        shadow = QGraphicsDropShadowEffect(self.title_label)
        shadow.setBlurRadius(6)
        shadow.setOffset(1, 2)
        shadow.setColor(QColor(0, 0, 0, 220))
        self.title_label.setGraphicsEffect(shadow)
        title_layout.addWidget(self.title_label, 1)

        # The icon-count number used to sit next to the gear.  The user does
        # not want to see it, so keep the attribute for compatibility but hide
        # the widget and never display a value.
        self.badge = QLabel("", self.title_bar)
        self.badge.setVisible(False)
        title_layout.addWidget(self.badge)

        self.roll = QLabel("▼" if self._rolled else "▲", self.title_bar)
        self.roll.setStyleSheet(f"color: {TEXT}; font-size: 11px;")
        self.roll.setCursor(Qt.CursorShape.PointingHandCursor)
        self.roll.setToolTip("Unroll box" if self._rolled else "Roll up box")
        title_layout.addWidget(self.roll)

        self.gear = QLabel("⚙", self.title_bar)
        self.gear.setStyleSheet(f"color: {TEXT}; font-size: 14px;")
        self.gear.setCursor(Qt.CursorShape.PointingHandCursor)
        title_layout.addWidget(self.gear)

        self.main_layout.addWidget(self.title_bar)

        # Body
        self.body = QFrame(self)
        self.body.setMouseTracking(True)
        self.body.setStyleSheet(f"""
            QFrame {{
                background-color: {rgba(self.color, 150)};
                border: 1px solid {rgba(shade(self.color, 1.6), 120)};
                border-top: 0;
                border-bottom-left-radius: {CORNER_RADIUS}px;
                border-bottom-right-radius: {CORNER_RADIUS}px;
            }}
        """)
        self.body_layout = QGridLayout(self.body)
        self.body_layout.setContentsMargins(PAD, PAD, PAD, PAD)
        self.body_layout.setSpacing(2)
        self.main_layout.addWidget(self.body)

        # Shadow effect
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(SHADOW_BLUR)
        shadow.setColor(QColor(0, 0, 0, 80))
        shadow.setOffset(0, SHADOW_OFFSET)
        self.setGraphicsEffect(shadow)

        # Windows API setup
        self.hwnd = None
        self._setup_windows_api()

        # Build content
        self.rebuild()

        # Show
        self.show()
        # Re-apply the native settings once the real window is on screen.
        QTimer.singleShot(0, self._setup_windows_api)

    def _setup_windows_api(self):
        """Setup Windows API for drag & drop and rounded corners."""
        try:
            self.hwnd = int(self.winId())
            # Make unfocusable
            style = user32.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
            user32.SetWindowLongW(self.hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE)
            # Accept drops
            shell32.DragAcceptFiles(self.hwnd, True)
            # Rounded corners (Windows 11)
            try:
                pref = ctypes.c_int(DWMWCP_ROUND)
                dwmapi.DwmSetWindowAttribute(self.hwnd, DWMWA_WINDOW_CORNER_PREFERENCE,
                                             ctypes.byref(pref), ctypes.sizeof(pref))
            except Exception:
                pass
            # Acrylic blur (Windows 11)
            try:
                backdrop = ctypes.c_int(DWMSBT_TRANSIENTWINDOW)
                dwmapi.DwmSetWindowAttribute(self.hwnd, DWMWA_SYSTEMBACKDROP_TYPE,
                                             ctypes.byref(backdrop), ctypes.sizeof(backdrop))
            except Exception:
                pass
            pin_above_desktop(self.hwnd)
            # Bind the native window to the desktop that owns this box.  This
            # is what actually stops the flash on the other virtual desktops;
            # the watcher remains as a fallback when this API is unavailable.
            self.assign_to_desktop()
        except Exception:
            pass

    def assign_to_desktop(self):
        """Bind this box's HWND to its virtual desktop.  Never raises."""
        desktop_id = getattr(self, "_desktop_id", None)
        hwnd = getattr(self, "hwnd", None)
        if not desktop_id or not hwnd or vdesk is None:
            return False
        try:
            ok = vdesk.move_window_to_desktop(hwnd, desktop_id)
        except Exception:
            ok = False
        if not ok:
            self._log("could not bind box window to virtual desktop "
                      + str(desktop_id))
        return ok

    def _apply_rounded_corners(self):
        try:
            if not self.hwnd:
                return
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                self.hwnd, DWMWA_WINDOW_CORNER_PREFERENCE,
                ctypes.byref(ctypes.c_int(DWMWCP_ROUND)), 4)
        except Exception:
            pass

    def _columns_for_width(self, width):
        """How many icon columns fit in a box of this width."""
        inner = max(1, int(width) - 2 * PAD)
        return max(1, min(12, inner // max(1, self.cell_w)))

    def _content_size(self, columns=None):
        """Minimum size needed to show every icon without clipping."""
        columns = columns or self.columns
        slots = max(len(self.group.get("items") or []), MIN_SLOTS)
        rows = max(1, math.ceil(slots / columns))
        return (columns * self.cell_w + 2 * PAD,
                40 + rows * self.cell_h + 2 * PAD)

    def rebuild(self):
        """Rebuild the icon grid."""
        if getattr(self, "_drag_active", False):
            # The user grabbed a cell - often one that was just dropped in.
            # Qt may still own the mouse grab, so deleting cells now crashes.
            # The flag is cleared on release (or by a short fallback timer).
            self.manager.schedule_redraw(self)
            return
        # Clear existing cells before adding new ones, otherwise the old
        # widgets stay until the event loop runs and the grid doubles up.
        while self.body_layout.count():
            item = self.body_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                # A cell may still own the mouse grab from a drag-out, or have
                # a pending _drag_check timer.  Mark it dead first so those
                # callbacks turn into no-ops, then let Qt delete it safely.
                widget._alive = False
                # Hide first: setParent(None) briefly promotes the cell to a
                # top-level window.  If deletion is delayed even one pump the
                # user sees a stray frameless window in the taskbar.
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        items = list(self.group.get("items", []))
        slots = max(len(items), MIN_SLOTS)

        # A user-resized width decides how many columns fit.  Without one, keep
        # the stored column count (the gear dialog can still change it).
        saved_width = _int_or(self.group.get("w"), 0)
        if saved_width:
            columns = self._columns_for_width(saved_width)
            self.group["columns"] = columns
        else:
            columns = max(1, _int_or(self.group.get("columns"), 4))
        self.columns = columns
        rows = max(1, math.ceil(slots / columns))

        for index in range(slots):
            name = items[index] if index < len(items) else None
            self._build_cell(name, index, columns)

        # Any spare width belongs to an empty trailing column, NOT to the gaps
        # between icons.  Without this a wide box stretches the grid and the
        # icons end up metres apart.  Reset every old stretch first because the
        # layout object survives rebuilds.
        for col in range(13):
            self.body_layout.setColumnStretch(col, 0)
        self.body_layout.setColumnStretch(columns, 1)

        # Same for height: spare vertical space goes below the last icon row,
        # never between rows.
        previous_rows = getattr(self, "_grid_rows", 0)
        for row_index in range(0, max(13, previous_rows + 1, rows + 1)):
            self.body_layout.setRowStretch(row_index, 0)
        self.body_layout.setRowStretch(rows, 1)
        self._grid_rows = rows

        # Count is intentionally hidden (see __init__); no setText needed.

        # Keep the user's size, but never smaller than the content requires.
        natural_w = columns * self.cell_w + 2 * PAD
        natural_h = 40 + rows * self.cell_h + 2 * PAD
        width = max(natural_w, saved_width or natural_w)
        height = max(natural_h, _int_or(self.group.get("h"), natural_h))
        # Do NOT lock the minimum to the current grid: a wide box would then
        # be impossible to shrink.  One column/row is the real minimum; on
        # release the grid is rebuilt for the new column count.
        self.body.setVisible(not self._rolled)
        if self._rolled:
            # The full height stays in the config; only the visible window
            # collapses to the title bar.
            self.setMinimumSize(self.cell_w + 2 * PAD, TITLE_H)
            self.resize(width, TITLE_H)
        else:
            self.setMinimumSize(self.cell_w + 2 * PAD, 40 + self.cell_h + 2 * PAD)
            self.resize(width, height)
        x, y = clamp_box_position(self.x(), self.y(), width, self.height())
        self.move(x, y)

    def fit_to_content(self):
        """Snap the box around its icons at the current size/spacing sliders.

        The column layout the user arranged is preserved; only the outer
        margins change.  Without this, shrinking the icons left the old fixed
        w/h in place and the padding looked wrong.
        """
        self.color = self.group.get("color") or DEFAULT_COLOR
        (self.icon_size, self.gap, self.label_font_size,
         self.cell_w, self.cell_h) = box_metrics(self.group)
        columns = max(1, _int_or(self.group.get("columns"), self.columns or 1))
        self.group["columns"] = columns
        # apply_style() rebuilds using these exact dimensions, and rebuild()
        # re-derives the same column count from the stored width.
        self.group["w"], self.group["h"] = self._content_size(columns)
        self.apply_style()
        visible_h = TITLE_H if self._rolled else self.group["h"]
        x, y = clamp_box_position(self.x(), self.y(),
                                  self.group["w"], visible_h)
        self.move(x, y)
        self.group["x"], self.group["y"] = x, y

    def toggle_rolled(self):
        """Roll the box up to its title bar (or back down), and remember it."""
        self._rolled = not self._rolled
        self.group["rolled"] = self._rolled
        self.apply_style()  # rebuild() handles hiding/showing the body
        x, y = clamp_box_position(self.x(), self.y(),
                                  self.width(), self.height())
        self.move(x, y)
        self.group["x"], self.group["y"] = x, y
        # NOTE: do NOT update _base_x/_base_y here.  The box's on-screen
        # position may have been pushed by layout_boxes; the user's chosen
        # base position must survive roll/unroll cycles.
        self.manager.settings_changed()
        # Push boxes that would overlap this one down (and pull them back up
        # when it rolls back).  Runs after the size is known.
        try:
            self.manager.layout_boxes()
        except Exception:
            pass

    def _build_cell(self, name, index, columns):
        """Build a single cell in the grid."""
        row = index // columns
        col = index % columns

        if name is None:
            # Empty cell
            cell = _Cell(self, None)
            cell.index = index
            cell.setStyleSheet(f"""
                QFrame {{
                    background-color: {shade(self.color, 1.18)};
                    border: 1px solid {shade(self.color, 1.35)};
                    border-radius: 6px;
                }}
            """)
            cell.setFixedSize(self.cell_w - 4, self.cell_h - 4)
            layout = QVBoxLayout(cell)
            layout.setContentsMargins(0, 0, 0, 0)
            plus = QLabel("+", cell)
            plus.setStyleSheet(f"color: {shade(self.color, 1.7)}; font-size: 16px;")
            plus.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(plus)
            self.body_layout.addWidget(cell, row, col)
            return

        # Icon cell
        cell = _Cell(self, name)
        cell.index = index
        cell.setStyleSheet(f"background-color: {self.color}; border-radius: 8px;")
        cell.setFixedSize(self.cell_w - 4, self.cell_h - 4)
        layout = QVBoxLayout(cell)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(2)

        # Icon
        photo = self.manager.photo_for(self.group["id"], name, self.icon_size)
        if photo is not None:
            icon = QLabel(cell)
            icon.setPixmap(photo)
            icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            layout.addWidget(icon, 0, Qt.AlignmentFlag.AlignCenter)
        else:
            icon = QLabel(Path(name).stem[:2].upper(), cell)
            icon.setStyleSheet(f"background-color: {shade(self.color, 1.25)}; color: white; "
                               f"font-weight: bold; font-size: 10px; border-radius: 4px;")
            icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon.setFixedSize(self.icon_size, self.icon_size)
            icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            layout.addWidget(icon, 0, Qt.AlignmentFlag.AlignCenter)

        # Label - white bold text with a black outline so it stays readable
        # on any box colour (plain white vanished on light green boxes).
        label = OutlinedLabel(self.manager.label_for(name), cell,
                              font_size=self.label_font_size, colour="#ffffff")
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        label.set_wrap_width(self.cell_w - 12)
        # No alignment: the label must take the remaining cell area so its
        # height (and therefore the number of label lines) is predictable.
        layout.addWidget(label, 1)

        self.body_layout.addWidget(cell, row, col)

    def _guard_after_drop(self):
        """Ignore mouse presses while Explorer's drag is still winding down.

        An external drop can leave a trailing press/release over the tile that
        was just created.  On a box pinned to the screen corner (e.g. PC at
        0,0) the pointer also leaves the window with the slightest movement,
        so that tail was read as a drag-out and the icon bounced back to the
        desktop right after it was added.
        """
        self._drop_guard_until = time.time() + 0.5
        self._press = None
        self._drag_name = None
        self._drag_moved = False
        self._drag_handled = False

    def _tile_press(self, event, name):
        if time.time() < getattr(self, "_drop_guard_until", 0.0):
            return
        now = time.time() * 1000
        last = getattr(self, "_last_press_time", 0)
        last_pos = getattr(self, "_last_press_pos", (0, 0))
        dx = abs(event.globalPosition().x() - last_pos[0])
        dy = abs(event.globalPosition().y() - last_pos[1])
        is_double = (last > 0 and (now - last) < 500 and dx < 10 and dy < 10)
        self._last_press_time = now
        self._last_press_pos = (event.globalPosition().x(), event.globalPosition().y())
        self._press = (event.globalPosition().x(), event.globalPosition().y(), name)
        self._drag_from = (event.globalPosition().x(), event.globalPosition().y())
        self._drag_name = name
        self._drag_moved = False
        self._drag_handled = False
        self._is_double = is_double
        self._drag_active = True
        QTimer.singleShot(600, self._end_drag)   # fallback if release is lost
        QTimer.singleShot(60, lambda: self._drag_check())

    def _end_drag(self):
        """Deferred rebuilds may run again once the button is really up."""
        if getattr(self.manager, "_shutting_down", False):
            return
        if user32.GetAsyncKeyState(0x01) & 0x8000:
            QTimer.singleShot(600, self._end_drag)  # re-arm while still held
            return
        self._drag_active = False

    def _drag_check(self):
        if getattr(self.manager, "_shutting_down", False):
            self._drag_name = None
            return
        if time.time() < getattr(self, "_drop_guard_until", 0.0):
            self._drag_name = None
            return
        if not getattr(self, "_alive", True):
            return
        name = getattr(self, "_drag_name", None)
        if not name:
            return
        if not (user32.GetAsyncKeyState(0x01) & 0x8000):
            # Button released - the cell may never see the release when the
            # pointer is outside the box, so finish the drag here.
            moved = (getattr(self, "_drag_moved", False)
                     or getattr(self, "_ghost", None) is not None)
            ghost, self._ghost = getattr(self, "_ghost", None), None
            if ghost is not None:
                try:
                    ghost.close()
                except Exception:
                    pass
            pos = QCursor.pos()
            outside = not (self.x() <= pos.x() <= self.x() + self.width()
                           and self.y() <= pos.y() <= self.y() + self.height())
            self._drag_name = None
            if moved and outside and not getattr(self, "_is_double", False):
                self._drag_handled = True
                # Let Qt deliver the pending release (and drop the grab)
                # before we touch the group and rebuild the grid.
                self._finish_tile_drop(name, pos)
            elif moved and not outside:
                # Released over another slot - reorder inside the box.
                if self._reorder_tile(name, pos):
                    self._drag_moved = False
                    self._drag_handled = True
            if moved:
                self._is_double = False
            return
        pos = QCursor.pos()
        start = getattr(self, "_drag_from", (pos.x(), pos.y()))
        if abs(pos.x() - start[0]) + abs(pos.y() - start[1]) > 10:
            self._drag_moved = True
            if self._ghost is None:
                self._ghost = self.make_ghost(name)
            if self._ghost:
                self._ghost.move(pos.x() + 10, pos.y() + 10)
        QTimer.singleShot(60, lambda: self._drag_check())

    def _tile_release(self, event, name):
        self._end_drag()
        if time.time() < getattr(self, "_drop_guard_until", 0.0):
            self._press = None
            self._drag_name = None
            return
        press = getattr(self, "_press", None)
        self._press = None
        ghost, self._ghost = getattr(self, "_ghost", None), None
        if ghost is not None:
            try:
                ghost.close()
            except Exception:
                pass
        if not press or not press[2]:
            self._drag_name = None
            return
        name = press[2]
        moved = getattr(self, "_drag_moved", False)
        if moved:
            self._is_double = False
        if getattr(self, "_is_double", False) and not moved:
            self._is_double = False
            self._drag_name = None
            try:
                self._open_tile(name)
            except Exception:
                pass
            return
        # Qt keeps the mouse grab after the pointer leaves the box, so the
        # release usually arrives here - decide inside/outside before returning.
        x, y = int(event.globalPosition().x()), int(event.globalPosition().y())
        outside = not (self.x() <= x <= self.x() + self.width() and
                       self.y() <= y <= self.y() + self.height())
        self._drag_name = None
        if getattr(self, "_drag_handled", False):
            self._drag_handled = False
            return
        if outside:
            self._drag_handled = True
            # Return to the Qt event loop before moving the file and touching
            # the grid - the release event still owns the mouse grab here.
            self._finish_tile_drop(name, QPoint(x, y))
            return
        if moved:
            if self._reorder_tile(name, QPoint(x, y)):
                self._drag_moved = False
                self._drag_handled = True
            return

    def _open_tile(self, name):
        if str(name).startswith("::"):
            self.manager.open_shell(name)
        else:
            try:
                self.manager.launch(self.folder / name)
            except Exception:
                pass

    def _later(self, delay, callback):
        """Deferred callback with a handle that shutdown can cancel."""
        timer = QTimer(self)

        def run():
            if timer in self._pending_timers:
                self._pending_timers.remove(timer)
            timer.deleteLater()
            callback()

        timer.setSingleShot(True)
        timer.timeout.connect(run)
        self._pending_timers.append(timer)
        timer.start(delay)
        return timer

    def _finish_tile_drop(self, name, pos=None):
        """A drop outside this box goes to another box, or back to the desktop.

        Heart of the old bug: every release outside the source box was treated
        as a drag-out, so dragging between two boxes silently returned the
        icon to the desktop (where a "(2)" twin could then be created).
        """
        if getattr(self.manager, "_shutting_down", False):
            return
        target = None
        try:
            target = self.manager.box_at(pos) if pos is not None else None
        except Exception:
            target = None
        if target is not None and target is not self:
            self._log("box move start: " + str(name) + " -> "
                      + str(target.group.get("name")))
            self._later(80, lambda n=name, b=target: self._finish_box_move(n, b))
            return
        self._later(80, lambda n=name, p=pos: self._finish_drag_out(n, p))

    def _finish_box_move(self, name, target):
        if getattr(self.manager, "_shutting_down", False):
            return
        try:
            self.manager.move_between_boxes(self, target, name)
            self._log("box move done: " + str(name) + " -> "
                      + str(target.group.get("name")))
        except Exception as exc:
            self._log("box move failed: " + repr(exc))

    def _finish_drag_out(self, name, pos=None):
        if getattr(self.manager, "_shutting_down", False):
            return
        self._log("drag-out start: " + str(name))
        try:
            self.manager.finish_drag_out(self, name, pos)
        except Exception as exc:
            self._log("drag out failed: " + repr(exc))

    def _cell_index_at(self, global_pos):
        """Index of the grid slot under the cursor, including empty slots."""
        cells = self.body.findChildren(_Cell)
        best_index, best_distance = -1, None
        for cell in cells:
            origin = cell.mapToGlobal(QPoint(0, 0))
            rect = QRect(origin, cell.size())
            if rect.contains(global_pos):
                return int(getattr(cell, "index", -1))
            centre = QPoint(rect.left() + rect.width() // 2,
                            rect.top() + rect.height() // 2)
            distance = (abs(centre.x() - global_pos.x())
                        + abs(centre.y() - global_pos.y()))
            if best_distance is None or distance < best_distance:
                best_distance, best_index = distance, int(getattr(cell, "index", -1))
        if best_distance is not None and best_distance <= self.cell_w + self.cell_h:
            return best_index
        return -1

    def _reorder_tile(self, name, global_pos):
        """Move an icon to the slot it was dropped on."""
        target = self._cell_index_at(global_pos)
        if target < 0:
            return False
        items = self.group.setdefault("items", [])
        if name not in items:
            return False
        source = items.index(name)
        if source == target:
            return False
        items.pop(source)
        items.insert(min(target, len(items)), name)
        self._log("reordered " + str(name) + " -> slot " + str(target))
        self.manager.settings_changed()
        return True

    def _context_menu(self, name, pos):
        if self.manager.on_menu:
            point = QCursor.pos()
            # core's menu handler only needs screen coordinates
            event = SimpleNamespace(x_root=point.x(), y_root=point.y())
            self.manager.post_to_tk(self.manager.on_menu, self, name, event)

    def make_ghost(self, name):
        ghost = QWidget()
        ghost.setWindowFlags(Qt.WindowType.FramelessWindowHint |
                            Qt.WindowType.Tool)
        ghost.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        ghost.setWindowOpacity(0.85)
        photo = self.manager.photo_for(self.group["id"], name, self.icon_size)
        if photo is not None:
            label = QLabel(ghost)
            label.setPixmap(photo)
            label.setStyleSheet(f"background-color: {self.color};")
        else:
            label = QLabel(Path(name).stem[:12], ghost)
            label.setStyleSheet(f"background-color: {self.color}; color: {TEXT};")
        layout = QVBoxLayout(ghost)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(label)
        ghost.show()
        self._ghost = ghost
        return ghost

    def window_ok(self):
        return bool(getattr(self, "_alive", True) and self.isVisible())

    # The settings dialog in desktopswitch.pyw still uses the old Tk window
    # helpers.  Keep them working while the box itself is a Qt window.
    @property
    def win(self):
        return self

    def winfo_x(self):
        return self.x()

    def winfo_y(self):
        return self.y()

    def winfo_exists(self):
        return 1 if self.window_ok() else 0

    def _log(self, text):
        try:
            log_path = Path(self.manager.folder).parent / "desktopswitch.log"
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write(str(self.group.get("name", "box")) + ": " + str(text) + "\n")
        except Exception:
            pass

    def _drop_paths(self, handle):
        """Read the file names from a native WM_DROPFILES handle."""
        paths = []
        try:
            count = shell32.DragQueryFileW(ctypes.c_void_p(handle), 0xFFFFFFFF, None, 0)
            for index in range(count):
                length = shell32.DragQueryFileW(ctypes.c_void_p(handle), index, None, 0)
                buffer = ctypes.create_unicode_buffer(length + 1)
                shell32.DragQueryFileW(ctypes.c_void_p(handle), index, buffer, length + 1)
                paths.append(buffer.value)
        except Exception as exc:
            self._log("reading dropped files failed: " + repr(exc))
        return paths

    def _route_drop_paths(self, paths):
        """Handle classic WM_DROPFILES, including virtual desktop shell icons."""
        shells, files = [], []
        for path in paths:
            key = shell_key_from_drop(path)
            if key:
                if key not in shells:
                    shells.append(key)
            else:
                files.append(path)
        if files or shells:
            self._guard_after_drop()
        if files:
            self._log("drop -> " + ", ".join(Path(p).name for p in files))
            self.manager.post_to_tk(self.add_files, files)
        if shells:
            self._log("drop -> " + ", ".join(shells))
            self.manager.post_to_tk(self.manager.add_shell_items, self, shells)

    def _nativeEventDisabled(self, eventType, message):
        """Explorer's classic file drop (WM_DROPFILES) lands here."""
        if eventType == b"windows_generic_MSG":
            try:
                msg = ctypes.cast(int(message), ctypes.POINTER(wt.MSG)).contents
                if msg.message == 0x0233:  # WM_DROPFILES
                    paths = self._drop_paths(msg.wParam)
                    try:
                        shell32.DragFinish(ctypes.c_void_p(msg.wParam))
                    except Exception:
                        pass
                    self._route_drop_paths(paths)
                    return True, 0

            except Exception as exc:
                self._log("drop message failed: " + repr(exc))
        return super().nativeEvent(eventType, message)

    def dragEnterEvent(self, event):
        shells, paths = drop_items(event.mimeData())
        if shells or paths:
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        shells, paths = drop_items(event.mimeData())
        if shells or paths:
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def _cell_at(self, pos):
        widget = self.childAt(pos)
        while widget is not None and widget is not self:
            if isinstance(widget, _Cell):
                return widget
            widget = widget.parentWidget()
        return None

    def dropEvent(self, event):
        shells, paths = drop_items(event.mimeData())
        if not shells and not paths:
            super().dropEvent(event)
            return
        event.acceptProposedAction()
        self._guard_after_drop()
        cell = self._cell_at(event.position().toPoint())
        target = cell.name if cell is not None else None
        if target == "::recycle" and paths:
            # Dropping a file onto the Recycle Bin tile behaves like the real
            # desktop bin: recycle it, do not put a copy inside this box.
            names = ", ".join(Path(p).name for p in paths)
            ok = send_to_recycle_bin(paths)
            self._log(("recycled -> " if ok else "recycle failed -> ") + names)
            return
        if paths:
            self._log("drop -> " + ", ".join(Path(p).name for p in paths))
            self.manager.post_to_tk(self.add_files, paths)
        if shells:
            self._log("drop -> " + ", ".join(shells))
            self.manager.post_to_tk(self.manager.add_shell_items, self, shells)

    def add_files(self, paths):
        """Copy dropped/picked items into the box and show them.

        Files *and folders* are accepted.  An icon dropped from either desktop
        (the user's or the shared Public Desktop) must leave the desktop:
        Fences-style, the box owns it.  Items picked from anywhere else are
        copied, as before.
        """
        added, problems = [], []
        changed = False
        try:
            from core import public_desktop_dir
            desktop_folders = {p for p in (self.manager.desktop_dir,
                                           public_desktop_dir()) if p is not None}
            self.folder.mkdir(parents=True, exist_ok=True)
            for path_text in paths:
                source = Path(path_text)
                target = self.folder / source.name
                from_desktop = source.parent in desktop_folders
                if not source.exists():
                    # A second delivery of the same drop (or an icon already
                    # moved by an earlier drop) is not an error.
                    if target.exists():
                        continue
                    problems.append(Path(path_text).name + ": the file is gone")
                    continue
                if not source.is_file() and not source.is_dir():
                    problems.append(source.name + ": not a file or folder")
                    continue
                is_folder = source.is_dir()
                if not target.exists():
                    try:
                        if from_desktop:
                            shutil.move(str(source), str(target))
                        elif is_folder:
                            shutil.copytree(str(source), str(target))
                        else:
                            shutil.copy2(str(source), str(target))
                    except OSError as exc:
                        problems.append(source.name + ": " + str(exc))
                        continue
                elif from_desktop:
                    # Already in this box (e.g. an earlier copy from the Public
                    # Desktop): park the incoming original instead of deleting
                    # it.  settle() keeps the twin in profiles\_duplicates.
                    try:
                        if core is not None and hasattr(core, "settle"):
                            parked = bool(core.settle(source, target))
                        else:
                            duplicates = self.manager.folder.parent / "_duplicates"
                            duplicates.mkdir(parents=True, exist_ok=True)
                            shutil.move(str(source),
                                        str(free_name(duplicates / source.name)))
                            parked = True
                        if not parked:
                            problems.append(source.name + ": could not park the twin")
                            continue
                        self._log("parked desktop original -> " + source.name)
                    except OSError as exc:
                        problems.append(source.name + ": " + str(exc))
                        continue
                changed = True
                items = self.group.setdefault("items", [])
                if source.name not in items:
                    items.append(source.name)
                    added.append(source.name)
            if changed:
                self.manager.forget_photos(self.group.get("id"))
                # Coalesce with the settings_changed() rebuild below.  A drop
                # lands from Explorer while a mouse drag may still be active;
                # creating/deleting cells in that same burst is unsafe.
                self.manager.schedule_redraw(self)
            if added:
                if self.manager.on_taken:
                    self.manager.on_taken(list(added))
                self.manager.settings_changed()
            if problems:
                self._log("could not add " + " | ".join(problems))
                self.manager.warn(
                    "These could not be put in the box:" + "\n\n"
                    + "\n".join(problems))
        except Exception as exc:
            self._log("add_files failed: " + repr(exc))
        return added

    def apply_style(self):
        self.color = self.group.get("color") or DEFAULT_COLOR
        (self.icon_size, self.gap, self.label_font_size,
         self.cell_w, self.cell_h) = box_metrics(self.group)
        self.columns = max(1, int(self.group.get("columns", 4)))
        self.roll.setText("▼" if self._rolled else "▲")
        self.roll.setToolTip("Unroll box" if self._rolled else "Roll up box")
        bottom_radius = (f"border-bottom-left-radius: {CORNER_RADIUS}px;"
                         f"border-bottom-right-radius: {CORNER_RADIUS}px;"
                         if self._rolled else "")
        # Update title bar
        self.title_bar.setStyleSheet(f"""
            QFrame {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 {rgba(shade(self.color, 0.85), 210)}, stop:1 {rgba(shade(self.color, 0.6), 210)});
                border-top-left-radius: {CORNER_RADIUS}px;
                border-top-right-radius: {CORNER_RADIUS}px;
                border: 1px solid {rgba(shade(self.color, 1.5), 130)};
                border-bottom: 0;
                {bottom_radius}
            }}
        """)
        self.body.setStyleSheet(f"""
            QFrame {{
                background-color: {rgba(self.color, 150)};
                border: 1px solid {rgba(shade(self.color, 1.6), 120)};
                border-top: 0;
                border-bottom-left-radius: {CORNER_RADIUS}px;
                border-bottom-right-radius: {CORNER_RADIUS}px;
            }}
        """)
        self.rebuild()

    def close(self):
        self._alive = False
        self._end_mouse_grab()
        if self._ghost:
            self._ghost.close()
            self._ghost = None
        super().close()

    def event(self, event):
        # Qt6 delivers the double-click to the child QFrame under the pointer;
        # catch it here so the title behaves like the old CustomTkinter box.
        if event.type() == QEvent.Type.MouseButtonDblClick:
            try:
                pos = event.position().toPoint()
                if self.roll.geometry().contains(pos):
                    return True
                if pos.y() < TITLE_H:
                    self._drag_pos = None
                    self.manager.gear(self)
                    return True
            except Exception:
                pass
        return super().event(event)

    def _edge_at(self, pos):
        """Which resize grip the pointer is over (edges/corners only)."""
        margin = 9
        w, h = self.width(), self.height()
        left = pos.x() <= margin
        right = pos.x() >= w - margin
        top = pos.y() <= margin
        bottom = pos.y() >= h - margin
        if top and right:
            edge = "tr"
        elif top and left:
            edge = "tl"
        elif bottom and right:
            edge = "br"
        elif bottom and left:
            edge = "bl"
        elif top:
            edge = "t"
        elif right:
            edge = "r"
        elif left:
            edge = "l"
        elif bottom:
            edge = "b"
        else:
            edge = None
        if self._rolled:
            # A rolled box is only a title bar - keep horizontal resizing,
            # otherwise dragging the bottom edge would pop it open by accident.
            if edge and "l" in edge:
                return "l"
            if edge and "r" in edge:
                return "r"
            return None
        return edge

    def _update_cursor(self, pos, edge=None):
        """Show the right cursor for the pointer, with an optional known grip.

        Keeping this in one place means hover and the end of a resize always
        agree: the plain body of a box must end up with the normal arrow.
        """
        if edge is None:
            if not QRect(0, 0, self.width(), self.height()).contains(pos):
                self.unsetCursor()
                return
            if (self.roll.geometry().contains(pos)
                    or self.gear.geometry().contains(pos)):
                self.setCursor(Qt.CursorShape.PointingHandCursor)
                return
            edge = self._edge_at(pos)
        if edge in ("r", "l"):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif edge in ("t", "b"):
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        elif edge in ("tr", "bl"):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif edge in ("br", "tl"):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif pos.y() < TITLE_H:
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            self.unsetCursor()

    def _grab_mouse(self):
        """Route every move/release to this box until a drag finishes."""
        if self._mouse_grabbed:
            return
        try:
            self.grabMouse()
            self._mouse_grabbed = True
        except Exception:
            pass

    def _end_mouse_grab(self):
        if self._mouse_grabbed:
            self._mouse_grabbed = False
            try:
                self.releaseMouse()
            except Exception:
                pass

    # Mouse events for dragging and resizing the window
    def mousePressEvent(self, event):
        pos = event.position().toPoint()
        if event.button() == Qt.MouseButton.RightButton:
            if pos.y() < TITLE_H:
                self.manager.title_menu(self, event)
            return
        if event.button() == Qt.MouseButton.LeftButton:
            if self.roll.geometry().contains(pos):
                self.toggle_rolled()
                return
            edge = self._edge_at(pos)
            if edge:
                self._resize_edge = edge
                self._resize_start = (
                    event.globalPosition().toPoint(),
                    self.width(), self.height(), self.x(), self.y())
                self._drag_pos = None
                self._grab_mouse()
                return
            if self.gear.geometry().contains(pos):
                self.manager.gear(self)
                return
            if pos.y() < TITLE_H:
                global_pos = event.globalPosition().toPoint()
                # Qt does not always deliver a double-click to frameless tool
                # windows, so detect two quick presses on the title ourselves.
                now = time.time() * 1000
                last = getattr(self, "_title_press_time", 0)
                last_x, last_y = getattr(self, "_title_press_pos", (0, 0))
                if (last and now - last < 500
                        and abs(global_pos.x() - last_x) < 10
                        and abs(global_pos.y() - last_y) < 10):
                    self._title_press_time = 0
                    self._drag_pos = None
                    self.manager.gear(self)
                    return
                self._title_press_time = now
                self._title_press_pos = (global_pos.x(), global_pos.y())
                self._drag_pos = global_pos - self.pos()
                self._grab_mouse()

    def contextMenuEvent(self, event):
        if event.pos().y() < TITLE_H:
            self.manager.title_menu(self, event)
        else:
            super().contextMenuEvent(event)

    def mouseMoveEvent(self, event):
        pos = event.position().toPoint()
        if event.buttons() & Qt.MouseButton.LeftButton:
            if self._resize_edge and self._resize_start:
                start, start_w, start_h, start_x, start_y = self._resize_start
                delta = event.globalPosition().toPoint() - start
                # Only one column/row is the true minimum.  Using the *current*
                # column count here would lock a wide box at its current width
                # and make it impossible to shrink it again.
                min_w = self.cell_w + 2 * PAD
                min_h = TITLE_H if self._rolled else 40 + self.cell_h + 2 * PAD
                edge = self._resize_edge
                x, y, w, h = start_x, start_y, start_w, start_h
                if "r" in edge:
                    w = max(min_w, start_w + delta.x())
                if "l" in edge:
                    w = max(min_w, start_w - delta.x())
                    x = start_x + (start_w - w)
                if "b" in edge:
                    h = max(min_h, start_h + delta.y())
                if "t" in edge:
                    h = max(min_h, start_h - delta.y())
                    y = start_y + (start_h - h)
                anchor = QPoint(start_x + start_w // 2, start_y + start_h // 2)
                x, y = clamp_box_position(x, y, w, h, anchor)
                self.setGeometry(x, y, w, h)
                self._update_cursor(pos, edge)
                return
            if self._drag_pos:
                global_pos = event.globalPosition().toPoint()
                x, y = clamp_box_position(
                    global_pos.x() - self._drag_pos.x(),
                    global_pos.y() - self._drag_pos.y(),
                    self.width(), self.height())
                self.move(x, y)
                return
        # Hover feedback for the title-bar buttons and the resize grips.
        self._update_cursor(pos)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if self._resize_edge:
                self._resize_edge = None
                self._resize_start = None
                if self._rolled:
                    # Only the width changed.  Keep the stored full height so
                    # rolling back down restores the previous size.
                    columns = self._columns_for_width(self.width())
                    w = columns * self.cell_w + 2 * PAD
                    self.group["columns"] = columns
                    self.group["w"] = int(w)
                    self.resize(w, TITLE_H)
                    x, y = clamp_box_position(self.x(), self.y(), w, TITLE_H)
                    self.move(x, y)
                    self.group["x"], self.group["y"] = x, y
                    self._base_x, self._base_y = x, y
                    self._end_mouse_grab()
                    self._update_cursor(self.mapFromGlobal(QCursor.pos()))
                    self.manager.settings_changed()
                    return
                # Snap to whole columns/rows so the box never keeps a useless
                # empty band around the icons after a resize.
                columns = self._columns_for_width(self.width())
                slots = max(len(self.group.get("items") or []), MIN_SLOTS)
                rows = max(1, math.ceil(slots / columns))
                w = columns * self.cell_w + 2 * PAD
                h = 40 + rows * self.cell_h + 2 * PAD
                self.group["columns"] = columns
                self.group["w"], self.group["h"] = int(w), int(h)
                self.resize(w, h)
                x, y = clamp_box_position(self.x(), self.y(), w, h)
                self.move(x, y)
                self.group["x"], self.group["y"] = x, y
                self._base_x, self._base_y = x, y
                self._end_mouse_grab()
                self._update_cursor(self.mapFromGlobal(QCursor.pos()))
                self.manager.settings_changed()
                return
            if self._drag_pos:
                x, y = clamp_box_position(self.x(), self.y(),
                                          self.width(), self.height())
                self.move(x, y)
                self.group["x"] = x
                self.group["y"] = y
                self._base_x, self._base_y = x, y
                self.manager.settings_changed()
            self._drag_pos = None
        self._end_mouse_grab()
        self._update_cursor(self.mapFromGlobal(QCursor.pos()))

    def mouseDoubleClickEvent(self, event):
        pos = event.position().toPoint()
        if self.roll.geometry().contains(pos):
            return
        if pos.y() < TITLE_H:
            self.manager.gear(self)


# ============================================================
# GroupManager
# ============================================================

class _DropEventFilter(QAbstractNativeEventFilter):
    """Route Explorer's WM_DROPFILES messages to the box underneath.

    Qt normally handles drops through QDropEvent, but Windows Explorer still
    sends the classic message to windows registered with DragAcceptFiles.
    Keeping this on the application (instead of overriding QWidget.nativeEvent)
    avoids disturbing Qt's own HWND creation.
    """

    def __init__(self, manager):
        super().__init__()
        self.manager = manager

    def nativeEventFilter(self, eventType, message):
        try:
            et = bytes(eventType)
        except Exception:
            et = b""
        if et != b"windows_generic_MSG":
            return False, 0
        try:
            msg = ctypes.cast(int(message), ctypes.POINTER(wt.MSG)).contents
            if msg.message == 0x0233:  # WM_DROPFILES
                box = self.manager.box_for_hwnd(int(msg.hWnd))
                if box is None:
                    return False, 0
                paths = box._drop_paths(int(msg.wParam))
                try:
                    shell32.DragFinish(ctypes.c_void_p(msg.wParam))
                except Exception:
                    pass
                box._log("native drop -> " + ", ".join(Path(p).name for p in paths))
                box._route_drop_paths(paths)
                return True, 0
        except Exception:
            return False, 0
        return False, 0


class GroupManager:
    """Creates the boxes of the active virtual desktop."""

    def __init__(self, root, config, app_dir, on_change, on_menu=None,
                 desktop_dir=None, on_gear=None, on_title_delete=None,
                 on_add_files=None, on_taken=None, on_returned=None):
        self.root = root
        self.config = config
        self.desktop_dir = Path(desktop_dir) if desktop_dir else None
        self.folder = Path(app_dir) / "groups"
        self.on_change = on_change
        self.on_menu = on_menu
        self.on_gear = on_gear
        self.on_title_delete = on_title_delete
        self.on_add_files = on_add_files
        self.on_taken = on_taken
        self.on_returned = on_returned
        self._cleanup_ticks = 0
        self._shutting_down = False
        self.boxes = []
        self._tk_queue = []
        # Rebuilds caused by a drag-out are coalesced and deferred.  Deleting
        # the cell that still holds Qt's mouse grab can crash Qt natively.
        self._redraw_ids = set()
        self._redraw_timer = QTimer()
        self._redraw_timer.setSingleShot(True)
        self._redraw_timer.setInterval(30)
        self._redraw_timer.timeout.connect(self._flush_redraw)
        # The taskbar's "Show desktop" button can minimise the app's owned
        # tool windows together with the applications.  Boxes belong to the
        # desktop, so watch for that and put them straight back.
        self._desk_guard = QTimer()
        self._desk_guard.setInterval(150)
        self._desk_guard.timeout.connect(self._keep_boxes_on_desktop)
        self._desk_guard.start()
        self.current_desktop = None
        self._photos = {}
        self._screens = None
        self._watchdog = None
        self._drop_filter = None
        self._drag_watcher = None
        try:
            app = QApplication.instance()
            if app is not None:
                self._drop_filter = _DropEventFilter(self)
                app.installNativeEventFilter(self._drop_filter)
                self._drag_watcher = _DesktopDragWatcher(self)
                self._drag_watcher.start()
        except Exception:
            pass

    def box_for_hwnd(self, hwnd):
        for box in self.boxes:
            try:
                if int(box.hwnd) == int(hwnd):
                    return box
            except Exception:
                continue
        return None

    def box_at(self, global_pos):
        """Box under a screen point (topmost wins), or None."""
        try:
            point = QPoint(int(global_pos.x()), int(global_pos.y()))
        except Exception:
            try:
                point = QPoint(int(global_pos[0]), int(global_pos[1]))
            except Exception:
                return None
        for box in reversed(list(self.boxes)):
            try:
                rect = QRect(box.mapToGlobal(QPoint(0, 0)), box.size())
                if rect.contains(point):
                    return box
            except Exception:
                continue
        return None

    def _log(self, text):
        try:
            log_path = self.folder.parent / "desktopswitch.log"
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write("desktop drag: " + str(text) + "\n")
        except Exception:
            pass

    def _clean_dead_shortcuts(self):
        """Quarantine .lnk files whose app was uninstalled (ghost icons).

        The shortcut file is moved to C:\\Opencode projects\\Desktop_switch\\dead_shortcuts, so it
        can be restored; it is never silently deleted.  Returns True if any
        config group changed.
        """
        groups = self.config.get("groups") or {}
        dead_dir = self.folder.parent / "dead_shortcuts"
        changed = False
        for desktop_id, boxes in list(groups.items()):
            for group in boxes or []:
                folder = self.folder / str(group.get("id", ""))
                original = list(group.get("items") or [])
                keep = []
                for name in original:
                    if str(name).startswith("::"):
                        keep.append(name)
                        continue
                    path = folder / name
                    if not path.exists():
                        changed = True
                        continue
                    if is_dead_shortcut(path):
                        try:
                            dead_dir.mkdir(parents=True, exist_ok=True)
                            destination = free_name(dead_dir / name)
                            shutil.move(str(path), str(destination))
                            print(f"dead shortcut quarantined: {name} -> {destination}")
                        except Exception as exc:
                            print(f"could not quarantine {name}: {exc}")
                            keep.append(name)
                        changed = True
                        continue
                    keep.append(name)
                if keep != original:
                    group["items"] = keep
                    changed = True
        return changed

    def layout_boxes(self):
        """Shift boxes vertically so that rolling one open does not cover another.

        Boxes keep the horizontal position the user chose.  Only the vertical
        position is adjusted, and only when two boxes overlap horizontally:
        the one whose base position is lower gets pushed down to sit just
        below the one above it.  When the upper box rolls back up, the lower
        one returns to its base position.  Nothing is persisted, so the
        user's chosen layout is never lost.
        """
        boxes = [b for b in self.boxes if getattr(b, "_alive", True)]
        if len(boxes) < 2:
            return
        GAP = 10
        ordered = sorted(boxes, key=lambda b: (getattr(b, "_base_y", 0),
                                               getattr(b, "_base_x", 0)))
        placed = []   # (box, x, y, w, h)
        for box in ordered:
            bx = getattr(box, "_base_x", box.group.get("x", 0))
            by = getattr(box, "_base_y", box.group.get("y", 0))
            # Correct the raw base coordinates against the current work area
            # before stacking, so a smaller screen cannot leave a box off-screen.
            bx, by = visible_position({**box.group, "x": bx, "y": by})
            bw = max(1, box.width())
            bh = max(1, box.height())
            cy = by
            for (_, px, py, pw, ph) in placed:
                if bx < px + pw + 4 and px < bx + bw + 4:
                    if py + ph + GAP > cy:
                        cy = py + ph + GAP
            bx, cy = clamp_box_position(bx, cy, bw, bh)
            box.move(bx, cy)
            placed.append((box, bx, cy, bw, bh))

    def _rescue_desktop_icon(self, name, folder):
        """Bring an icon back from the desktop into its configured box.

        The watchdog returns every icon to the desktop when the program dies.
        If that happens while a new instance is starting, the box folder can
        still be empty when show_for() checks it.  Re-home the icon instead of
        silently forgetting the box entry.
        """
        if not name or str(name).startswith("::"):
            return False
        try:
            from core import public_desktop_dir
            bases = [p for p in (self.desktop_dir, public_desktop_dir()) if p]
        except Exception:
            bases = [p for p in (self.desktop_dir,) if p]
        for base in bases:
            source = base / name
            if not source.exists():
                continue
            try:
                folder.mkdir(parents=True, exist_ok=True)
                target = folder / name
                if target.exists():
                    # Keep the configured name authoritative; park the twin.
                    if core is not None and hasattr(core, "settle"):
                        if not core.settle(source, target):
                            self._log("could not park twin for " + name)
                            return False
                    self._log("rescued desktop icon kept aside -> " + name)
                    return True
                shutil.move(str(source), str(target))
                self._log("rescued desktop icon -> " + name)
                return True
            except OSError as exc:
                self._log("could not rescue " + name + ": " + repr(exc))
                return False
        return False

    def show_for(self, desktop_id):
        if self._shutting_down:
            return
        dead_cleaned = self._clean_dead_shortcuts()
        if (self.boxes and self.current_desktop == desktop_id
                and self.config.get("groups_on", False)):
            wanted = {group.get("id") for group in
                      (self.config.get("groups") or {}).get(desktop_id, [])}
            existing = {box.group.get("id") for box in self.boxes}
            if wanted == existing:
                self.refresh_current()
                return
        self.hide_all()
        self.current_desktop = desktop_id
        if not self.config.get("groups_on", False):
            return
        groups = (self.config.get("groups") or {}).get(desktop_id, [])
        cleaned = dead_cleaned
        for group in groups:
            folder = self.folder / group["id"]
            keep = []
            for name in group.get("items", []):
                if str(name).startswith("::") or (folder / name).exists():
                    keep.append(name)
                elif self._rescue_desktop_icon(name, folder):
                    keep.append(name)
                else:
                    cleaned = True
            group["items"] = keep
        for group in groups:
            folder = self.folder / group["id"]
            folder.mkdir(parents=True, exist_ok=True)
            try:
                self.boxes.append(GroupBox(self, group, folder, desktop_id))
            except Exception as exc:
                print(f"box {group.get('name')} failed: {exc}")
                continue
        if self.boxes:
            if self._watchdog is None:
                self._watchdog = QTimer()
                self._watchdog.setInterval(2000)
                self._watchdog.timeout.connect(self._tick)
            self._watchdog.start()
        try:
            self.layout_boxes()
        except Exception:
            pass
        if cleaned:
            self.settings_changed()

    def raise_boxes(self):
        for box in self.boxes:
            try:
                box.raise_()
            except Exception:
                pass

    def _keep_boxes_on_desktop(self):
        """Survive the taskbar's "Show desktop": boxes stay above the wallpaper.

        The real button does not minimise tool windows - it reorders the
        Z-order so the desktop covers anything at the very bottom.  Qt's
        bottom hint used to fight every native fix, so the boxes are now kept
        just above the desktop layer instead (below all real applications).
        """
        targets = {}
        for box in list(self.boxes):
            hwnd = getattr(box, "hwnd", None)
            if hwnd and user32.IsWindow(hwnd):
                targets[int(hwnd)] = hwnd
        if not targets:
            return
        for hwnd in targets.values():
            try:
                if user32.IsIconic(hwnd):
                    user32.ShowWindow(hwnd, SW_RESTORE)
                elif not user32.IsWindowVisible(hwnd):
                    user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
            except Exception:
                continue
        layer = desktop_layer_hwnd()
        if not layer:
            return
        for hwnd in targets.values():
            pin_above_desktop(hwnd, layer)

    def refresh_current(self):
        if self._shutting_down:
            return
        if not self.current_desktop:
            return
        if not self.config.get("groups_on", False):
            self.hide_all()
            return
        groups = (self.config.get("groups") or {}).get(self.current_desktop, [])
        existing = {box.group.get("id"): box for box in self.boxes}
        wanted = {group["id"] for group in groups}
        if existing and wanted == set(existing):
            for group in groups:
                box = existing.get(group["id"])
                if box is None:
                    continue
                box.group = group
                self.schedule_redraw(box)
            return
        self.show_for(self.current_desktop)

    def hide_all(self):
        if self._watchdog is not None:
            try:
                self._watchdog.stop()
            except Exception:
                pass
        for box in self.boxes:
            try:
                box.close()
            except Exception:
                pass
        self.boxes = []

    def shutdown(self):
        """Stop every timer and close the boxes before the process exits.

        restore_all() puts the files back but never touched the box windows,
        and the keep-on-desktop timer kept showing them again.
        """
        self._shutting_down = True
        for box in list(self.boxes):
            for timer in list(getattr(box, "_pending_timers", [])):
                try:
                    timer.stop()
                except Exception:
                    pass
        try:
            self._desk_guard.stop()
        except Exception:
            pass
        try:
            self._redraw_timer.stop()
        except Exception:
            pass
        if getattr(self, "_drag_watcher", None) is not None:
            try:
                self._drag_watcher.stop()
            except Exception:
                pass
        if getattr(self, "_watchdog", None) is not None:
            try:
                self._watchdog.stop()
            except Exception:
                pass
        if getattr(self, "_drop_filter", None) is not None:
            try:
                app = QApplication.instance()
                if app is not None:
                    app.removeNativeEventFilter(self._drop_filter)
            except Exception:
                pass
        self.hide_all()

    def _tick(self):
        """Keep boxes visible and move them back if the monitor layout changed."""
        # An app can be uninstalled while we are running; re-scan every minute.
        self._cleanup_ticks += 1
        if self._cleanup_ticks >= 30:
            self._cleanup_ticks = 0
            try:
                if self._clean_dead_shortcuts():
                    self.settings_changed()
            except Exception as exc:
                print(f"dead shortcut scan failed: {exc}")
        current = monitors()
        if current != getattr(self, "_screens", None):
            first_time = getattr(self, "_screens", None) is None
            self._screens = current
            if not first_time:
                for box in list(self.boxes):
                    try:
                        x, y = visible_position(box.group)
                        box.move(x, y)
                        box.group["x"] = x
                        box.group["y"] = y
                    except Exception:
                        continue
                self.settings_changed()
        for box in list(self.boxes):
            try:
                if not box.isVisible():
                    box.show()
            except Exception:
                continue
        # A drag or a box removal can leave behind a small frameless top-level
        # QWidget on the desktop.  Close any that we do not own.  Only plain
        # QWidget instances are touched - real boxes, ghosts in use and dialogs
        # are separate and are tracked explicitly.
        try:
            owned = {id(box) for box in self.boxes}
            ghosts = {id(box._ghost) for box in self.boxes
                      if getattr(box, "_ghost", None) is not None}
            for widget in QApplication.topLevelWidgets():
                if type(widget) is not QWidget or not widget.isVisible():
                    continue
                if id(widget) in owned or id(widget) in ghosts:
                    continue
                widget.close()
        except Exception:
            pass

    def photo_for(self, group_id, name, size=None):
        if str(name).startswith("::"):
            key = (group_id, name, size)
            if key not in self._photos:
                photo = None
                if shellicons is not None:
                    try:
                        pil_image = shellicons.image_for(name, size or ICON_SIZE)
                        if pil_image is not None:
                            photo = pil_to_pixmap(pil_image, size or ICON_SIZE)
                    except Exception:
                        photo = None
                self._photos[key] = photo
            return self._photos[key]
        path = Path(self.folder) / group_id / name
        # The file stamp is part of the key: when the shortcut file is
        # rewritten (new custom icon or target), the old pixmap is stale.
        key = (group_id, name, size, photo_stamp(path))
        if key not in self._photos:
            for old in [k for k in self._photos
                        if len(k) == 4 and k[0] == group_id
                        and k[1] == name and k[2] == size]:
                self._photos.pop(old, None)
            pil_image = cached_pil_image(path, size or ICON_SIZE) if path.exists() else None
            if pil_image is not None:
                photo = pil_to_pixmap(pil_image, size or ICON_SIZE)
            else:
                photo = None
            self._photos[key] = photo
            if photo is None:
                print(f"no icon for {name}: exists={path.exists()}")
        return self._photos[key]

    def forget_photos(self, group_id):
        for key in [k for k in self._photos if k[0] == group_id]:
            self._photos.pop(key, None)

    def redraw(self, box):
        gid = box.group.get("id")
        for candidate in list(self.boxes):
            if candidate.group.get("id") == gid:
                candidate.group = box.group
                try:
                    candidate.rebuild()
                except Exception:
                    pass
                return
        if box.window_ok() if hasattr(box, 'window_ok') else True:
            try:
                box.rebuild()
            except Exception:
                pass

    def post_to_tk(self, callback, *args):
        """Run a callback on the next turn of Qt's own event loop.

        In 4.0 there is no Tk and no hybrid bridge: one QApplication owns the
        single loop, so work from drops, drag-outs and menus is simply posted
        with QTimer.singleShot(0, ...).  Deferring one turn avoids re-entering
        the widget that is still handling the mouse/drop event.
        """
        QTimer.singleShot(0, lambda cb=callback, a=args: self._run_posted(cb, a))

    def _run_posted(self, callback, args):
        if self._shutting_down:
            return
        try:
            callback(*args)
        except Exception as exc:
            self._log("posted callback failed: " + repr(exc))

    def drain_tk_queue(self):
        """Kept for compatibility; nothing to drain in a single-loop app."""
        pending, self._tk_queue = self._tk_queue, []
        for callback, args in pending:
            self._run_posted(callback, args)

    def finish_drag_out(self, box, name, pos=None):
        """Return an icon to the desktop on the Qt loop, outside Qt events."""
        self.post_to_tk(self._return_icon, box, name, pos)

    def _return_icon(self, box, name, pos=None):
        ok = self.move_to_desktop(box, name, pos)
        box._log("drag-out done: " + str(name) + " ok=" + repr(ok))

    def move_between_boxes(self, source, target, name):
        """Move a tile into another box; keep config and filenames in sync."""
        src_items = source.group.setdefault("items", [])
        dst_items = target.group.setdefault("items", [])
        name = str(name)
        if name.startswith("::"):
            # Shell tiles are global; only the box membership changes.
            if name in src_items:
                src_items.remove(name)
            if name not in dst_items:
                dst_items.append(name)
            self.forget_photos(source.group.get("id"))
            self.forget_photos(target.group.get("id"))
            self.schedule_redraw(source)
            self.schedule_redraw(target)
            self.settings_changed()
            return True

        origin = Path(source.folder) / name
        if not origin.exists():
            if name in src_items:
                src_items.remove(name)
            self.forget_photos(source.group.get("id"))
            self.schedule_redraw(source)
            self.settings_changed()
            return False

        destination = Path(target.folder) / name
        collided = destination.exists()
        placed = False
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            if core is not None and hasattr(core, "settle"):
                # settle() parks a colliding twin in profiles\_duplicates
                # instead of inventing "name (2)" that confuses the config.
                moved = bool(core.settle(origin, destination))
                placed = moved and not collided and destination.exists()
            else:
                if collided:
                    destination = free_name(destination)
                shutil.move(str(origin), str(destination))
                moved = True
                placed = True
        except OSError as exc:
            self._note("could not move " + name + ": " + repr(exc))
            self.warn("«" + name + "» could not be moved into «"
                      + str(target.group.get("name")) + "».")
            return False
        if not moved:
            return False
        if name in src_items:
            src_items.remove(name)
        # Only a file that actually landed in the target folder belongs in
        # the target config - use its real name (free_name may have renamed it).
        if placed and destination.name not in dst_items:
            dst_items.append(destination.name)
        self.forget_photos(source.group.get("id"))
        self.forget_photos(target.group.get("id"))
        self.schedule_redraw(source)
        self.schedule_redraw(target)
        self.settings_changed()
        return True

    def schedule_redraw(self, box):
        """Rebuild once the pending mouse/drag callbacks have returned.

        move_to_desktop() is called from a Qt timer while the cell that was
        dragged still owns the mouse grab.  Rebuilding there deletes that very
        widget, which can end in a native Qt fail-fast (0xC0000409).
        """
        self._redraw_ids.add(box.group.get("id"))
        self._redraw_timer.start()

    def _flush_redraw(self):
        if self._shutting_down:
            return
        gids = list(self._redraw_ids)
        self._redraw_ids.clear()
        for gid in gids:
            for box in list(self.boxes):
                if box.group.get("id") == gid:
                    try:
                        box.rebuild()
                    except Exception:
                        pass

    def move_to_desktop(self, box, name, pos=None):
        items = box.group.setdefault("items", [])
        folder = Path(box.folder)

        if str(name).startswith("::"):
            if name in items:
                items.remove(name)
            try:
                import core as _core
                _core.set_shell_visible(name, True)
            except Exception:
                pass
            self.forget_photos(box.group.get("id"))
            self.schedule_redraw(box)
            self.settings_changed()
            return True

        source = folder / name
        if not source.exists():
            if name in items:
                items.remove(name)
            self.forget_photos(box.group.get("id"))
            self.schedule_redraw(box)
            self.settings_changed()
            return False

        if not self.desktop_dir:
            self.warn("The desktop folder could not be found, so «" + name
                      + "» stays in the box.")
            return False
        desktop = Path(self.desktop_dir)
        try:
            desktop.mkdir(parents=True, exist_ok=True)
            target = desktop / name
            collided = target.exists()
            park_twin = collided and core is not None and hasattr(core, "settle")
            if park_twin:
                moved = bool(core.settle(source, target))
            else:
                if collided:
                    target = free_name(target)
                shutil.move(str(source), str(target))
                moved = True
            if not moved:
                self.warn("«" + name + "» could not go back to the desktop; "
                          "it is still in the box.")
                return False
            if park_twin:
                # A twin was kept in profiles\_duplicates.  Drop the stale
                # config entry instead of adding a phantom "(2)" icon that
                # another virtual desktop would then own but never show.
                if name in items:
                    items.remove(name)
                self.forget_photos(box.group.get("id"))
                self.schedule_redraw(box)
                self.settings_changed()
                return True
        except OSError as exc:
            self._note("could not return " + name + ": " + repr(exc))
            self.warn("«" + name + "» could not go back to the desktop:\n"
                      + str(exc) + "\n\nIt is still inside the box.")
            return False

        if name in items:
            items.remove(name)
        self.forget_photos(box.group.get("id"))
        try:
            self.schedule_redraw(box)
        except Exception:
            pass
        if self.on_returned:
            try:
                self.on_returned(target.name)
            except Exception:
                pass
        try:
            if core is not None and hasattr(core, "refresh_desktop"):
                core.refresh_desktop()
        except Exception:
            pass
        self.settings_changed()
        try:
            if pos is not None:
                label = target.name

                def _attempt(attempts_left):
                    try:
                        if attempts_left < 0:
                            return
                        if place_desktop_icon(label, pos):
                            return
                        if attempts_left <= 0:
                            return
                        delay = {3: 150, 2: 400, 1: 800}.get(attempts_left, 800)
                        QTimer.singleShot(delay, lambda al=attempts_left - 1: _attempt(al))
                    except Exception:
                        _log_core_msg("place_desktop_icon callback failed")

                QTimer.singleShot(150, lambda: _attempt(3))
        except Exception:
            _log_core_msg("place_desktop_icon scheduling failed")
        return True

    def warn(self, text):
        """Show a note without blocking the Qt loop during an Explorer drag.

        A modal QMessageBox opened straight from a drop callback runs a nested
        event loop while Windows is still inside DoDragDrop.  Shell calls made
        during that nested loop fail with 0x8001010d and can kill the process.
        Waiting past the drop guard and keeping the dialog non-modal avoids it.
        """
        if self._shutting_down:
            return
        from PyQt6.QtCore import Qt as _Qt
        from PyQt6.QtWidgets import QMessageBox as _Box

        def show():
            if self._shutting_down:
                return
            dialog = _Box(None)
            dialog.setWindowTitle("Desktop Switch")
            dialog.setText(text)
            dialog.setIcon(_Box.Icon.Warning)
            dialog.setWindowModality(_Qt.WindowModality.NonModal)
            dialog.setAttribute(_Qt.WidgetAttribute.WA_DeleteOnClose, True)
            dialog.show()

        QTimer.singleShot(900, show)

    def recover_orphans(self):
        if not self.desktop_dir or not self.folder.is_dir():
            return []
        known = {group.get("id") for groups in (self.config.get("groups") or {}).values()
                 for group in groups}
        moved = []
        for folder in sorted(self.folder.iterdir()):
            if not folder.is_dir() or folder.name in known:
                continue
            moved += release_group({"id": folder.name}, folder, Path(self.desktop_dir))
        if moved:
            print(f"recovered {len(moved)} orphan icon(s)")
        return moved

    def _note(self, text):
        try:
            log_path = Path(self.folder).parent / "desktopswitch.log"
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write("box: " + str(text) + "\n")
        except Exception:
            pass

    def label_for(self, name):
        if str(name).startswith("::"):
            return self.SHELL_LABELS.get(name, str(name).lstrip(":"))
        return Path(name).stem

    def open_shell(self, name):
        if shellicons is None:
            return
        target = shellicons.SHELL_TARGETS.get(name)
        if not target:
            return
        try:
            subprocess.Popen(["explorer.exe", target], close_fds=True)
        except OSError:
            pass

    def item_path(self, box, name):
        if str(name).startswith("::") and shellicons is not None:
            return shellicons.SHELL_TARGETS.get(name, name)
        return Path(box.folder) / name

    def launch(self, path):
        try:
            os.startfile(str(path))
        except OSError as exc:
            print(f"could not open {path}: {exc}")

    def context(self, box, name, event):
        if self.on_menu:
            self.post_to_tk(self.on_menu, box, name, event)

    def gear(self, box):
        if self.on_gear:
            self.post_to_tk(self.on_gear, box)

    def add_menu(self, box, event):
        from PyQt6.QtWidgets import QMenu
        menu = QMenu()
        pending = []

        def defer(callback):
            pending.append(callback)

        menu.addAction("Add shortcuts to this box...",
                       lambda: defer(lambda: self.add_dialog(box)))
        menu.addSeparator()
        menu.addAction("Add the Recycle Bin",
                       lambda: defer(lambda: self.add_shell_item(box, "recycle")))
        menu.addAction("Add This PC",
                       lambda: defer(lambda: self.add_shell_item(box, "computer")))
        menu.addSeparator()
        menu.addAction("Colour and size...",
                       lambda: defer(lambda: self.gear(box)))
        menu.exec(QCursor.pos())
        # Tk dialogs must not run nested inside Qt's menu event loop.
        for callback in pending:
            self.post_to_tk(callback)

    def add_dialog(self, box):
        if self.on_add_files:
            self.on_add_files(box)

    SHELL_ITEMS = {
        "recycle": ("Recycle Bin.lnk", "shell:RecycleBinFolder",
                    "%SystemRoot%\\System32\\imageres.dll,-55"),
        "computer": ("This PC.lnk", "shell:MyComputerFolder",
                     "%SystemRoot%\\System32\\imageres.dll,-109"),
    }

    def add_shell_items(self, box, keys):
        """Put Windows shell icons in a box and take them off the desktop."""
        items = box.group.setdefault("items", [])
        valid = set(SHELL_DROP_GUIDS.values())
        added = []
        for key in keys:
            if key not in valid or key in items:
                continue
            items.append(key)
            added.append(key)
            try:
                import core as _core
                _core.set_shell_visible(key, False)
            except Exception:
                pass
        if not added:
            return
        self.forget_photos(box.group["id"])
        box.rebuild()
        if self.on_taken:
            self.on_taken(list(added))
        self.settings_changed()

    def add_shell_item(self, box, kind):
        key = {"recycle": "::recycle", "computer": "::computer",
               "network": "::network", "control": "::control"}.get(kind)
        if key is not None:
            self.add_shell_items(box, [key])

    def title_menu(self, box, event):
        from PyQt6.QtWidgets import QMenu
        menu = QMenu()
        pending = []

        def defer(callback):
            pending.append(callback)

        menu.addAction("Add shortcuts to this box...",
                       lambda: defer(lambda: self.add_dialog(box)))
        menu.addAction("Add Recycle Bin to this box",
                       lambda: defer(lambda: self.add_shell_item(box, "recycle")))
        menu.addAction("Add This PC to this box",
                       lambda: defer(lambda: self.add_shell_item(box, "computer")))
        menu.addAction("Add Network to this box",
                       lambda: defer(lambda: self.add_shell_item(box, "network")))
        menu.addAction("Add Control Panel to this box",
                       lambda: defer(lambda: self.add_shell_item(box, "control")))
        menu.addSeparator()
        if self.on_gear:
            menu.addAction("Colour and size...",
                           lambda: defer(lambda: self.on_gear(box)))
        menu.addSeparator()
        if self.on_title_delete:
            menu.addAction("Remove this box",
                           lambda: defer(lambda: self.on_title_delete(box)))
        menu.exec(QCursor.pos())
        for callback in pending:
            self.post_to_tk(callback)

    def log_drop(self, box, paths):
        try:
            line = (str(box.group.get("name")) + ": drop -> "
                    + (", ".join(Path(p).name for p in paths) or "nothing") + "\n")
            (Path(self.folder).parent / "desktopswitch.log").open(
                "a", encoding="utf-8").write(line)
        except Exception:
            pass

    def settings_changed(self):
        if self._shutting_down:
            return
        if self.on_change:
            self.on_change()

    def refresh_box(self, box):
        box.apply_style()
        box.rebuild()

    def fit_box(self, box):
        """Gear-dialog sliders: keep the window locked to the icon metrics."""
        box.fit_to_content()
        self.settings_changed()

    SHELL_LABELS = {"::recycle": "Recycle Bin", "::computer": "This PC",
                    "::network": "Network", "::control": "Control Panel"}


def _log_core_msg(text):
    try:
        if core is not None and hasattr(core, "log"):
            core.log(text)
    except Exception:
        pass


def list_desktop_icons():
    """[(label, x, y), ...] for every desktop icon, logical screen pixels.

    Mirror of the read-back half of place_desktop_icon: labels and positions
    are read from the Explorer listview through remote memory.  Never raises;
    returns [] when the listview cannot be read.
    """
    result = []
    try:
        lv = _find_desktop_listview()
        if not lv:
            return result
        dpr = 1.0
        try:
            dpi = int(user32.GetDpiForSystem())
            if dpi > 0:
                dpr = dpi / 96.0
        except Exception:
            try:
                screen = QGuiApplication.primaryScreen()
                if screen is not None:
                    dpr = float(screen.devicePixelRatio() or 1.0)
            except Exception:
                dpr = 1.0
        if dpr <= 0:
            dpr = 1.0
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(lv, ctypes.byref(pid))
        if not pid.value:
            return result
        handle = ctypes.windll.kernel32.OpenProcess(
            PROCESS_VM_READ | PROCESS_VM_WRITE | PROCESS_VM_OPERATION |
            PROCESS_QUERY_INFORMATION, False, pid.value)
        if not handle:
            return result
        k32 = ctypes.windll.kernel32
        item_remote = text_remote = pos_remote = None
        try:
            k32.VirtualAllocEx.restype = ctypes.c_void_p
            k32.VirtualAllocEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                           ctypes.c_size_t, wt.DWORD, wt.DWORD]
            k32.ReadProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                              ctypes.c_void_p, ctypes.c_size_t,
                                              ctypes.POINTER(ctypes.c_size_t)]
            k32.WriteProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                               ctypes.c_void_p, ctypes.c_size_t,
                                               ctypes.POINTER(ctypes.c_size_t)]
            k32.VirtualFreeEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                          ctypes.c_size_t, wt.DWORD]

            count = int(user32.SendMessageW(lv, LVM_GETITEMCOUNT, 0, 0) or 0)
            for i in range(max(0, count)):
                item_remote = k32.VirtualAllocEx(handle, None, ctypes.sizeof(LVITEMW),
                                                  MEM_COMMIT, 0x04)
                text_remote = k32.VirtualAllocEx(handle, None, 520, MEM_COMMIT, 0x04)
                if not item_remote or not text_remote:
                    break
                item = LVITEMW()
                item.iItem = i
                item.iSubItem = 0
                item.pszText = ctypes.c_void_p(text_remote)
                item.cchTextMax = 260
                k32.WriteProcessMemory(handle, ctypes.c_void_p(item_remote),
                                       ctypes.byref(item), ctypes.sizeof(item), None)
                user32.SendMessageW(lv, LVM_GETITEMTEXTW, i, item_remote)
                buf = ctypes.create_unicode_buffer(260)
                k32.ReadProcessMemory(handle, ctypes.c_void_p(text_remote),
                                      ctypes.byref(buf), 520, None)
                k32.VirtualFreeEx(handle, ctypes.c_void_p(text_remote), 0, MEM_RELEASE)
                k32.VirtualFreeEx(handle, ctypes.c_void_p(item_remote), 0, MEM_RELEASE)
                text_remote = item_remote = None
                name = buf.value
                if not name:
                    continue
                pos_remote = k32.VirtualAllocEx(handle, None, ctypes.sizeof(wt.POINT),
                                                 MEM_COMMIT, 0x04)
                if not pos_remote:
                    break
                user32.SendMessageW(lv, LVM_GETITEMPOSITION, i, pos_remote)
                client_pt = wt.POINT()
                k32.ReadProcessMemory(handle, ctypes.c_void_p(pos_remote),
                                      ctypes.byref(client_pt), ctypes.sizeof(client_pt), None)
                k32.VirtualFreeEx(handle, ctypes.c_void_p(pos_remote), 0, MEM_RELEASE)
                pos_remote = None
                user32.ClientToScreen(lv, ctypes.byref(client_pt))
                result.append((name, int(round(client_pt.x / dpr)),
                               int(round(client_pt.y / dpr))))
        except Exception:
            _log_core_msg("list_desktop_icons failed")
            return result
        finally:
            for remote in (item_remote, text_remote, pos_remote):
                if remote:
                    try:
                        k32.VirtualFreeEx(handle, ctypes.c_void_p(remote), 0, MEM_RELEASE)
                    except Exception:
                        pass
            try:
                k32.CloseHandle(handle)
            except Exception:
                pass
    except Exception:
        _log_core_msg("list_desktop_icons failed")
        return result
    return result


def place_desktop_icon(label, pos):
    """Place a desktop icon by label at logical coordinates (px).

    Returns True only if the position was read back within tolerance.
    Never raises.
    """
    try:
        if not label or pos is None:
            return False
        lv = _find_desktop_listview()
        if not lv:
            return False
        try:
            lx, ly = int(pos.x()), int(pos.y())
        except Exception:
            try:
                lx, ly = int(pos[0]), int(pos[1])
            except Exception:
                return False
        # The app is System-DPI-aware, so Windows scales every monitor with
        # the system DPI.  Use that factor instead of the monitor's native one.
        dpr = 1.0
        try:
            dpi = int(user32.GetDpiForSystem())
            if dpi > 0:
                dpr = dpi / 96.0
        except Exception:
            try:
                screen = QGuiApplication.screenAt(QPoint(lx, ly))
                if screen is not None:
                    dpr = float(screen.devicePixelRatio() or 1.0)
            except Exception:
                dpr = 1.0
        if dpr <= 0:
            dpr = 1.0
        px = int(round(lx * dpr))
        py = int(round(ly * dpr))
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(lv, ctypes.byref(pid))
        if not pid.value:
            return False
        handle = ctypes.windll.kernel32.OpenProcess(
            PROCESS_VM_READ | PROCESS_VM_WRITE | PROCESS_VM_OPERATION |
            PROCESS_QUERY_INFORMATION, False, pid.value)
        if not handle:
            return False
        k32 = ctypes.windll.kernel32
        hit_remote = text_remote = item_remote = pos_remote = None
        try:
            k32.VirtualAllocEx.restype = ctypes.c_void_p
            k32.VirtualAllocEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                           ctypes.c_size_t, wt.DWORD, wt.DWORD]
            k32.ReadProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                              ctypes.c_void_p, ctypes.c_size_t,
                                              ctypes.POINTER(ctypes.c_size_t)]
            k32.WriteProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                               ctypes.c_void_p, ctypes.c_size_t,
                                               ctypes.POINTER(ctypes.c_size_t)]
            k32.VirtualFreeEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                          ctypes.c_size_t, wt.DWORD]

            count = int(user32.SendMessageW(lv, LVM_GETITEMCOUNT, 0, 0) or 0)
            if count <= 0:
                return False

            wanted = str(label)
            wanted_noext = ""
            try:
                wanted_noext = Path(wanted).stem
            except Exception:
                wanted_noext = ""
            index_found = -1
            for i in range(count):
                item_remote = k32.VirtualAllocEx(handle, None, ctypes.sizeof(LVITEMW),
                                                 MEM_COMMIT, 0x04)
                text_remote = k32.VirtualAllocEx(handle, None, 520, MEM_COMMIT, 0x04)
                if not item_remote or not text_remote:
                    break
                item = LVITEMW()
                item.iItem = i
                item.iSubItem = 0
                item.pszText = ctypes.c_void_p(text_remote)
                item.cchTextMax = 260
                k32.WriteProcessMemory(handle, ctypes.c_void_p(item_remote),
                                       ctypes.byref(item), ctypes.sizeof(item), None)
                user32.SendMessageW(lv, LVM_GETITEMTEXTW, i, item_remote)
                buf = ctypes.create_unicode_buffer(260)
                k32.ReadProcessMemory(handle, ctypes.c_void_p(text_remote),
                                      ctypes.byref(buf), 520, None)
                try:
                    k32.VirtualFreeEx(handle, ctypes.c_void_p(text_remote), 0, MEM_RELEASE)
                except Exception:
                    pass
                text_remote = None
                try:
                    k32.VirtualFreeEx(handle, ctypes.c_void_p(item_remote), 0, MEM_RELEASE)
                except Exception:
                    pass
                item_remote = None
                name = buf.value
                if name == wanted or (wanted_noext and name == wanted_noext):
                    index_found = i
                    break
            if index_found < 0:
                return False

            pt = wt.POINT(px, py)
            user32.ScreenToClient(lv, ctypes.byref(pt))
            lparam = ((int(pt.y) & 0xFFFF) << 16) | (int(pt.x) & 0xFFFF)
            user32.SendMessageW(lv, LVM_SETITEMPOSITION, index_found, lparam)

            pos_remote = k32.VirtualAllocEx(handle, None, ctypes.sizeof(wt.POINT),
                                            MEM_COMMIT, 0x04)
            if not pos_remote:
                return False
            user32.SendMessageW(lv, LVM_GETITEMPOSITION, index_found, pos_remote)
            out_pt = wt.POINT()
            k32.ReadProcessMemory(handle, ctypes.c_void_p(pos_remote),
                                  ctypes.byref(out_pt), ctypes.sizeof(out_pt), None)
            dx = abs(int(out_pt.x) - int(pt.x))
            dy = abs(int(out_pt.y) - int(pt.y))
            if dx <= 2 and dy <= 2:
                return True
            return False
        except Exception:
            _log_core_msg("place_desktop_icon failed for " + str(label))
            return False
        finally:
            for remote in (hit_remote, text_remote, item_remote, pos_remote):
                if remote:
                    try:
                        k32.VirtualFreeEx(handle, ctypes.c_void_p(remote), 0, MEM_RELEASE)
                    except Exception:
                        pass
            try:
                k32.CloseHandle(handle)
            except Exception:
                pass
    except Exception:
        _log_core_msg("place_desktop_icon failed for " + str(label))
        return False


def release_group(group, folder, desktop_dir):
    """Put every shortcut of a box back on the desktop before deleting it."""
    moved = []
    folder = Path(folder)
    desktop = Path(desktop_dir)
    if not folder.is_dir():
        return moved
    desktop.mkdir(parents=True, exist_ok=True)
    for item in sorted(folder.iterdir()):
        if not item.is_file():
            continue
        target = desktop / item.name
        collided = target.exists()
        try:
            if core is not None and hasattr(core, "settle"):
                # A name collision parks the twin in profiles\_duplicates;
                # it is not on the desktop, so do not report it as released.
                if not core.settle(item, target):
                    continue
                if not collided:
                    moved.append(target.name)
            else:
                target = free_name(target)
                shutil.move(str(item), str(target))
                moved.append(target.name)
        except OSError:
            continue
    try:
        folder.rmdir()
    except OSError:
        pass
    return moved


def free_name(path):
    path = Path(path)
    if not path.exists():
        return path
    for index in range(2, 1000):
        candidate = path.with_name("%s (%d)%s" % (path.stem, index, path.suffix))
        if not candidate.exists():
            return candidate
    return path


def apply_style(self):
    pass  # Placeholder - style is applied in __init__ and rebuild


# Stub for compatibility
def GroupBox_window_ok(box):
    return True
