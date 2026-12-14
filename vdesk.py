#!/usr/bin/env pythonw
# -*- coding: utf-8 -*-
"""Bind a native window to its Windows virtual desktop.

Qt tool windows are visible on every virtual desktop until we hide them.
The documented IVirtualDesktopManager interface moves a top-level HWND to
the GUID of one virtual desktop; Windows then shows and hides the window
together with that desktop, so no stale box can flash on another desktop.

Every call is defensive.  If COM or the interface is unavailable the helper
simply returns False and the existing hide/show logic remains in charge.
"""
import ctypes
import uuid

try:
    from ctypes import wintypes as wt
except Exception:  # pragma: no cover - only on a non-Windows host
    wt = None

CLSID_VIRTUAL_DESKTOP_MANAGER = "{AA509086-5CA9-4C25-8F95-589D3C07B48A}"
# Official IID from the Windows 11 SDK (um/ShObjIdl_core.h, 10.0.26100).
# Older community snippets quote A5CDFF7D-... which this OS rejects with
# E_NOINTERFACE - always verify GUIDs against the installed SDK headers.
IID_IVIRTUAL_DESKTOP_MANAGER = "{A5CD92FF-29BE-454C-8D04-D82879FB3F1B}"
CLSCTX_INPROC_SERVER = 1
S_OK = 0
S_FALSE = 1
RPC_E_CHANGED_MODE = 0x80010106

HRESULT = getattr(ctypes, "HRESULT", ctypes.c_long)
ULONG = getattr(wt, "ULONG", ctypes.c_ulong) if wt is not None else ctypes.c_ulong
HWND = getattr(wt, "HWND", ctypes.c_void_p) if wt is not None else ctypes.c_void_p
BOOL = getattr(wt, "BOOL", ctypes.c_int) if wt is not None else ctypes.c_int
P_VOID = ctypes.c_void_p


class GUID(ctypes.Structure):
    """A Windows GUID in its in-memory (little-endian) layout."""
    _fields_ = [("bytes_le", ctypes.c_ubyte * 16)]


def _guid(value):
    raw = uuid.UUID(str(value)).bytes_le
    return GUID((ctypes.c_ubyte * 16).from_buffer_copy(raw))


P_GUID = ctypes.POINTER(GUID)

_IQueryInterface = ctypes.WINFUNCTYPE(HRESULT, P_VOID, P_GUID,
                                      ctypes.POINTER(P_VOID))
_IAddRef = ctypes.WINFUNCTYPE(ULONG, P_VOID)
_IRelease = ctypes.WINFUNCTYPE(ULONG, P_VOID)
_IIsOnCurrent = ctypes.WINFUNCTYPE(HRESULT, P_VOID, HWND, ctypes.POINTER(BOOL))
_IGetDesktopId = ctypes.WINFUNCTYPE(HRESULT, P_VOID, HWND, P_GUID)
_IMoveToDesktop = ctypes.WINFUNCTYPE(HRESULT, P_VOID, HWND, P_GUID)


class _Vtbl(ctypes.Structure):
    _fields_ = [
        ("QueryInterface", _IQueryInterface),
        ("AddRef", _IAddRef),
        ("Release", _IRelease),
        ("IsWindowOnCurrentVirtualDesktop", _IIsOnCurrent),
        ("GetWindowDesktopId", _IGetDesktopId),
        ("MoveWindowToDesktop", _IMoveToDesktop),
    ]


class _Manager(ctypes.Structure):
    _fields_ = [("lpVtbl", ctypes.POINTER(_Vtbl))]


try:
    ole32 = ctypes.windll.ole32
    user32 = ctypes.windll.user32
except Exception:  # pragma: no cover - non-Windows import safety
    ole32 = None
    user32 = None

_com_ready = False


def _ensure_com():
    global _com_ready
    if ole32 is None:
        return False
    if not _com_ready:
        try:
            hr = ole32.CoInitialize(None)
            # S_FALSE means COM is already initialised in this apartment (Qt
            # and other shell libraries do that on startup).  Rejecting it
            # disabled every binding call in the real application.
            _com_ready = hr in (S_OK, S_FALSE, RPC_E_CHANGED_MODE)
        except Exception:
            return False
    return _com_ready


def _manager():
    """Return (interface, raw pointer) or (None, None)."""
    if not _ensure_com():
        return None, None
    pointer = ctypes.c_void_p()
    try:
        hr = ole32.CoCreateInstance(
            ctypes.byref(_guid(CLSID_VIRTUAL_DESKTOP_MANAGER)),
            None, CLSCTX_INPROC_SERVER,
            ctypes.byref(_guid(IID_IVIRTUAL_DESKTOP_MANAGER)),
            ctypes.byref(pointer))
    except Exception:
        return None, None
    if hr != S_OK or not pointer.value:
        return None, None
    return ctypes.cast(pointer, ctypes.POINTER(_Manager)).contents, pointer


def _release(manager, raw):
    try:
        manager.lpVtbl.contents.Release(raw)
    except Exception:
        pass


def move_window_to_desktop(hwnd, desktop_id):
    """Move a top-level window to a virtual desktop GUID.  Never raises."""
    try:
        handle = int(hwnd)
        desktop = _guid(desktop_id)
    except (TypeError, ValueError, AttributeError):
        return False
    if not handle:
        return False
    manager, raw = _manager()
    if manager is None:
        return False
    try:
        hr = manager.lpVtbl.contents.MoveWindowToDesktop(
            raw, HWND(handle), ctypes.byref(desktop))
        return hr == S_OK
    except Exception:
        return False
    finally:
        _release(manager, raw)


def get_window_desktop_id(hwnd):
    """Return the GUID of the desktop a window is on, or None."""
    try:
        handle = int(hwnd)
    except (TypeError, ValueError):
        return None
    if not handle:
        return None
    manager, raw = _manager()
    if manager is None:
        return None
    desktop = GUID()
    try:
        hr = manager.lpVtbl.contents.GetWindowDesktopId(
            raw, HWND(handle), ctypes.byref(desktop))
        if hr != S_OK:
            return None
        return str(uuid.UUID(bytes_le=bytes(desktop.bytes_le))).upper()
    except Exception:
        return None
    finally:
        _release(manager, raw)


def is_window_on_current_desktop(hwnd):
    """Return None when the API cannot answer, otherwise True/False."""
    try:
        handle = int(hwnd)
    except (TypeError, ValueError):
        return None
    if not handle:
        return None
    manager, raw = _manager()
    if manager is None:
        return None
    answer = BOOL()
    try:
        hr = manager.lpVtbl.contents.IsWindowOnCurrentVirtualDesktop(
            raw, HWND(handle), ctypes.byref(answer))
        return bool(answer.value) if hr == S_OK else None
    except Exception:
        return None
    finally:
        _release(manager, raw)
