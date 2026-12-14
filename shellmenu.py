#!/usr/bin/env pythonw
# -*- coding: utf-8 -*-
"""Show the real Windows shell context menu for an item inside a box.

Hand-rolled COM through ctypes - no pywin32/comtypes dependency.  We use the
IShellFolder route (SHGetDesktopFolder -> ParseDisplayName -> SHBindToParent ->
GetUIObjectOf) because it works for ordinary files and shortcuts without extra
bind contexts.  If any step fails the caller falls back to its small Qt menu.
"""
import ctypes
from ctypes import wintypes as wt

ole32 = ctypes.windll.ole32
shell32 = ctypes.windll.shell32
user32 = ctypes.windll.user32

HRESULT = ctypes.c_long
VOIDP = ctypes.c_void_p
LRESULT = ctypes.c_ssize_t if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_long


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD),
                ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]


def _guid(text):
    parts = text.strip("{}").split("-")
    raw = "".join(parts).lower()
    data4 = (ctypes.c_ubyte
             * 8)(*[int(raw[i:i + 2], 16) for i in range(16, 32, 2)])
    return GUID(int(parts[0], 16), int(parts[1], 16), int(parts[2], 16), data4)


REFIID = ctypes.POINTER(GUID)

IID_ISHELLFOLDER = _guid("{000214E6-0000-0000-C000-000000000046}")
IID_ICONTEXTMENU = _guid("{000214E4-0000-0000-C000-000000000046}")
IID_ICONTEXTMENU2 = _guid("{000214F4-0000-0000-C000-000000000046}")
IID_ICONTEXTMENU3 = _guid("{BCFCE0A0-EC17-11D0-8D10-00A0C90F2719}")

CMF_NORMAL = 0x00000000
TPM_RETURNCMD = 0x0100
TPM_RIGHTBUTTON = 0x0002
SW_SHOWNORMAL = 1

COINIT_APARTMENTTHREADED = 2
RPC_E_CHANGED_MODE = 0x80010106

GCS_VERBW = 4

WM_INITMENUPOPUP = 0x011F
WM_DRAWITEM = 0x002B
WM_MEASUREITEM = 0x002C
WM_MENUCHAR = 0x0120
MENU_MESSAGES = (WM_INITMENUPOPUP, WM_DRAWITEM, WM_MEASUREITEM, WM_MENUCHAR)
GWLP_WNDPROC = -4

LAST_ERROR = ""


class IShellFolderVtbl(ctypes.Structure):
    _fields_ = [
        ("QueryInterface", ctypes.WINFUNCTYPE(HRESULT, VOIDP, REFIID, ctypes.POINTER(VOIDP))),
        ("AddRef", ctypes.WINFUNCTYPE(wt.ULONG, VOIDP)),
        ("Release", ctypes.WINFUNCTYPE(wt.ULONG, VOIDP)),
        ("ParseDisplayName", ctypes.WINFUNCTYPE(
            HRESULT, VOIDP, wt.HWND, VOIDP, wt.LPCWSTR,
            ctypes.POINTER(wt.ULONG), ctypes.POINTER(VOIDP), ctypes.POINTER(wt.DWORD))),
        ("EnumObjects", ctypes.WINFUNCTYPE(HRESULT, VOIDP, VOIDP, VOIDP, VOIDP, VOIDP)),
        ("BindToObject", ctypes.WINFUNCTYPE(HRESULT, VOIDP, VOIDP, VOIDP, VOIDP, VOIDP)),
        ("BindToStorage", ctypes.WINFUNCTYPE(HRESULT, VOIDP, VOIDP, VOIDP, VOIDP, VOIDP)),
        ("CompareIDs", ctypes.WINFUNCTYPE(HRESULT, VOIDP, VOIDP, VOIDP, VOIDP, VOIDP)),
        ("CreateViewObject", ctypes.WINFUNCTYPE(HRESULT, VOIDP, VOIDP, VOIDP, VOIDP, VOIDP)),
        ("GetAttributesOf", ctypes.WINFUNCTYPE(HRESULT, VOIDP, VOIDP, VOIDP, VOIDP, VOIDP)),
        ("GetUIObjectOf", ctypes.WINFUNCTYPE(
            HRESULT, VOIDP, wt.HWND, wt.UINT, ctypes.POINTER(VOIDP),
            REFIID, ctypes.POINTER(wt.UINT), ctypes.POINTER(VOIDP))),
    ]


class CMINVOKECOMMANDINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("fMask", wt.DWORD), ("hwnd", wt.HWND),
                ("lpVerb", VOIDP), ("lpParameters", ctypes.c_char_p),
                ("lpDirectory", ctypes.c_char_p), ("nShow", ctypes.c_int)]


class IContextMenuVtbl(ctypes.Structure):
    _fields_ = [
        ("QueryInterface", ctypes.WINFUNCTYPE(HRESULT, VOIDP, REFIID, ctypes.POINTER(VOIDP))),
        ("AddRef", ctypes.WINFUNCTYPE(wt.ULONG, VOIDP)),
        ("Release", ctypes.WINFUNCTYPE(wt.ULONG, VOIDP)),
        ("QueryContextMenu", ctypes.WINFUNCTYPE(
            HRESULT, VOIDP, wt.HMENU, wt.UINT, wt.UINT, wt.UINT, wt.UINT)),
        ("InvokeCommand", ctypes.WINFUNCTYPE(
            HRESULT, VOIDP, ctypes.POINTER(CMINVOKECOMMANDINFO))),
        ("GetCommandString", ctypes.WINFUNCTYPE(
            HRESULT, VOIDP, wt.UINT, wt.UINT, ctypes.POINTER(wt.UINT),
            wt.LPWSTR, wt.UINT)),
    ]


class IContextMenu2Vtbl(ctypes.Structure):
    _fields_ = IContextMenuVtbl._fields_ + [
        ("HandleMenuMsg", ctypes.WINFUNCTYPE(
            HRESULT, VOIDP, wt.UINT, wt.WPARAM, wt.LPARAM)),
    ]


class IContextMenu3Vtbl(ctypes.Structure):
    _fields_ = IContextMenu2Vtbl._fields_ + [
        ("HandleMenuMsg2", ctypes.WINFUNCTYPE(
            HRESULT, VOIDP, wt.UINT, wt.WPARAM, wt.LPARAM, ctypes.POINTER(LRESULT))),
    ]


def _vtbl(ptr, cls):
    return ctypes.cast(ctypes.cast(ptr, ctypes.POINTER(VOIDP)).contents,
                       ctypes.POINTER(cls)).contents


def _query_interface(ptr, iid):
    """Return a new IUnknown reference, or None.  Caller releases it."""
    try:
        out = VOIDP()
        vtbl = _vtbl(ptr, IContextMenuVtbl)
        if int(vtbl.QueryInterface(ptr, ctypes.byref(iid), ctypes.byref(out))) == 0 and out.value:
            return out
    except Exception:
        pass
    return None


def _release(ptr, cls):
    try:
        if ptr and getattr(ptr, "value", None):
            _vtbl(ptr, cls).Release(ptr)
    except Exception:
        pass


def show_context_menu(path, hwnd, x, y, extra_label=None, on_extra=None):
    """Open the native context menu for *path* at screen point (x, y).

    Optionally append one custom command (used for "Remove from this box").
    Returns False when the shell verb did not run, so the caller can show its
    small Qt menu instead of leaving a dead menu on screen.
    """
    desktop = VOIDP()
    pidl = VOIDP()
    parent = VOIDP()
    child = VOIDP()
    pcm = VOIDP()
    pcm2 = None
    pcm3 = None
    menu = None
    owner_hwnd = int(hwnd or 0)
    com_started = False
    old_wndproc = None
    subclass_set = False
    wndproc_ref = None
    global LAST_ERROR
    LAST_ERROR = ""
    try:
        # COM: accept an existing apartment of either threading model.  Only
        # balance the calls that actually initialised COM here.
        coinit = getattr(ole32, "CoInitializeEx", None)
        try:
            if callable(coinit):
                hr = int(coinit(None, COINIT_APARTMENTTHREADED))
            else:
                hr = int(ole32.CoInitialize(None))
        except Exception as exc:
            LAST_ERROR = "COM init: " + repr(exc)
            return False
        if hr in (0, 1):                      # S_OK / S_FALSE
            com_started = True
        elif hr == RPC_E_CHANGED_MODE:        # already initialised as MTA
            com_started = False
        else:
            LAST_ERROR = "COM init hr=0x{:08X}".format(hr & 0xFFFFFFFF)
            return False

        shell32.SHGetDesktopFolder.argtypes = [ctypes.POINTER(VOIDP)]
        shell32.SHGetDesktopFolder.restype = HRESULT
        if shell32.SHGetDesktopFolder(ctypes.byref(desktop)) != 0:
            LAST_ERROR = "SHGetDesktopFolder"
            return False

        folder_vtbl = _vtbl(desktop, IShellFolderVtbl)
        if folder_vtbl.ParseDisplayName(desktop, None, None, str(path), None,
                                        ctypes.byref(pidl), None) != 0:
            LAST_ERROR = "ParseDisplayName"
            return False

        shell32.SHBindToParent.argtypes = [VOIDP, REFIID, ctypes.POINTER(VOIDP),
                                          ctypes.POINTER(VOIDP)]
        shell32.SHBindToParent.restype = HRESULT
        if shell32.SHBindToParent(pidl, ctypes.byref(IID_ISHELLFOLDER),
                                  ctypes.byref(parent), ctypes.byref(child)) != 0:
            LAST_ERROR = "SHBindToParent"
            return False

        parent_vtbl = _vtbl(parent, IShellFolderVtbl)
        if parent_vtbl.GetUIObjectOf(parent, owner_hwnd, 1, ctypes.byref(child),
                                     ctypes.byref(IID_ICONTEXTMENU), None,
                                     ctypes.byref(pcm)) != 0:
            LAST_ERROR = "GetUIObjectOf"
            return False

        menu = user32.CreatePopupMenu()
        if not menu:
            LAST_ERROR = "CreatePopupMenu"
            return False
        menu_vtbl = _vtbl(pcm, IContextMenuVtbl)
        query_result = int(menu_vtbl.QueryContextMenu(
            pcm, menu, 0, 1, 0x7FFF, CMF_NORMAL))
        if query_result < 0:
            LAST_ERROR = "QueryContextMenu hr=0x{:08X}".format(query_result & 0xFFFFFFFF)
            return False
        last_shell_id = query_result & 0xFFFF

        extra_id = 0
        if extra_label and on_extra:
            try:
                extra_id = last_shell_id + 1
                user32.AppendMenuW.argtypes = [wt.HMENU, wt.UINT, ctypes.c_size_t, wt.LPCWSTR]
                user32.AppendMenuW(menu, 0x00000008, 0, None)       # MF_SEPARATOR
                user32.AppendMenuW(menu, 0x00000000, extra_id, str(extra_label))
            except Exception as exc:
                LAST_ERROR = "AppendMenuW: " + repr(exc)
                return False

        # Forward owner-drawn/submenu messages only through interfaces the
        # shell object actually advertised.  Calling a missing vtable slot
        # would crash the whole application, so never guess.
        pcm3 = _query_interface(pcm, IID_ICONTEXTMENU3)
        if pcm3 is None:
            pcm2 = _query_interface(pcm, IID_ICONTEXTMENU2)
        if owner_hwnd and (pcm3 is not None or pcm2 is not None):
            try:
                WNDPROC = ctypes.WINFUNCTYPE(
                    LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

                def _wndproc(h, msg, wp, lp):
                    try:
                        if msg in MENU_MESSAGES:
                            if pcm3 is not None:
                                try:
                                    result = LRESULT(0)
                                    vtbl = _vtbl(pcm3, IContextMenu3Vtbl)
                                    if int(vtbl.HandleMenuMsg2(
                                            pcm3, msg, wp, lp,
                                            ctypes.byref(result))) == 0:
                                        return int(result.value)
                                except Exception:
                                    pass
                            if pcm2 is not None:
                                try:
                                    vtbl = _vtbl(pcm2, IContextMenu2Vtbl)
                                    if int(vtbl.HandleMenuMsg(pcm2, msg, wp, lp)) == 0:
                                        return 0
                                except Exception:
                                    pass
                    except Exception:
                        pass
                    try:
                        if old_wndproc:
                            return int(user32.CallWindowProcW(
                                old_wndproc, h, msg, wp, lp))
                    except Exception:
                        pass
                    try:
                        return int(user32.DefWindowProcW(h, msg, wp, lp))
                    except Exception:
                        return 0

                user32.CallWindowProcW.argtypes = [
                    VOIDP, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
                user32.CallWindowProcW.restype = LRESULT
                user32.DefWindowProcW.argtypes = [
                    wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
                user32.DefWindowProcW.restype = LRESULT
                wndproc_ref = WNDPROC(_wndproc)
                callback = ctypes.cast(wndproc_ref, VOIDP).value
                set_long_ptr = getattr(user32, "SetWindowLongPtrW", None)
                if callable(set_long_ptr):
                    set_long_ptr.argtypes = [wt.HWND, ctypes.c_int, VOIDP]
                    set_long_ptr.restype = VOIDP
                    old_wndproc = set_long_ptr(owner_hwnd, GWLP_WNDPROC, callback)
                if not old_wndproc:
                    set_long = getattr(user32, "SetWindowLongW", None)
                    if callable(set_long):
                        set_long.argtypes = [wt.HWND, ctypes.c_int, VOIDP]
                        set_long.restype = VOIDP
                        old_wndproc = set_long(owner_hwnd, GWLP_WNDPROC, callback)
                subclass_set = bool(old_wndproc)
            except Exception:
                subclass_set = False
                old_wndproc = None
                wndproc_ref = None

        # TrackPopupMenu only cancels on an outside click while its owner
        # window is the foreground window. Box windows must not steal
        # activation from the desktop, so bring the owner forward here
        # (classic MSDN pattern, attaching to the foreground thread when
        # the foreground lock would otherwise refuse).
        if owner_hwnd:
            try:
                user32.SetForegroundWindow.argtypes = [wt.HWND]
                user32.SetForegroundWindow.restype = wt.BOOL
                user32.BringWindowToTop.argtypes = [wt.HWND]
                user32.BringWindowToTop.restype = wt.BOOL
                user32.GetForegroundWindow.argtypes = []
                user32.GetForegroundWindow.restype = wt.HWND
                user32.GetWindowThreadProcessId.argtypes = [
                    wt.HWND, ctypes.POINTER(wt.DWORD)]
                user32.GetWindowThreadProcessId.restype = wt.DWORD
                user32.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
                user32.AttachThreadInput.restype = wt.BOOL
                kernel32 = ctypes.windll.kernel32
                kernel32.GetCurrentThreadId.argtypes = []
                kernel32.GetCurrentThreadId.restype = wt.DWORD
                fg_hwnd = user32.GetForegroundWindow()
                fg_thread = (user32.GetWindowThreadProcessId(fg_hwnd, None)
                             if fg_hwnd else 0)
                cur_thread = kernel32.GetCurrentThreadId()
                attached = False
                if fg_thread and fg_thread != cur_thread:
                    attached = bool(user32.AttachThreadInput(
                        cur_thread, fg_thread, True))
                try:
                    user32.BringWindowToTop(owner_hwnd)
                    user32.SetForegroundWindow(owner_hwnd)
                finally:
                    if attached:
                        user32.AttachThreadInput(cur_thread, fg_thread, False)
            except Exception:
                pass

        user32.TrackPopupMenu.argtypes = [
            wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT, wt.HWND, VOIDP]
        user32.TrackPopupMenu.restype = ctypes.c_int
        cmd = int(user32.TrackPopupMenu(
            menu, TPM_RETURNCMD | TPM_RIGHTBUTTON, int(x), int(y), 0, owner_hwnd, None))

        if owner_hwnd:
            try:
                user32.PostMessageW.argtypes = [
                    wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
                user32.PostMessageW.restype = wt.BOOL
                user32.PostMessageW(owner_hwnd, 0x0000, 0, 0)  # WM_NULL
            except Exception:
                pass

        if cmd and cmd == extra_id:
            on_extra()
            return True
        if not cmd:
            return True                      # user dismissed the menu

        info = CMINVOKECOMMANDINFO()
        info.cbSize = ctypes.sizeof(CMINVOKECOMMANDINFO)
        info.fMask = 0
        info.hwnd = owner_hwnd
        info.lpVerb = VOIDP(cmd - 1)          # MAKEINTRESOURCEA(cmd - idCmdFirst)
        info.nShow = SW_SHOWNORMAL
        try:
            hr_invoke = int(menu_vtbl.InvokeCommand(pcm, ctypes.byref(info)))
        except Exception as exc:
            LAST_ERROR = "InvokeCommand: " + repr(exc)
            hr_invoke = -1
        if hr_invoke >= 0:
            return True

        # Some shell extensions report failure even though the verb is valid.
        # Resolve the canonical verb and ask the shell to execute it.
        verb = ""
        try:
            buffer = ctypes.create_unicode_buffer(260)
            ghr = int(menu_vtbl.GetCommandString(
                pcm, wt.UINT(cmd - 1), wt.UINT(GCS_VERBW), None,
                buffer, wt.UINT(260)))
            if ghr == 0:
                verb = buffer.value
        except Exception:
            verb = ""
        if not verb:
            verb = "open"
        try:
            shell32.ShellExecuteW.argtypes = [
                wt.HWND, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, ctypes.c_int]
            shell32.ShellExecuteW.restype = VOIDP
            result = shell32.ShellExecuteW(
                owner_hwnd, verb, str(path), None, None, SW_SHOWNORMAL)
            success = int(result) if result else 0
        except Exception as exc:
            LAST_ERROR = "ShellExecuteW: " + repr(exc)
            return False
        if success <= 32:
            LAST_ERROR = "verb '{}' failed (Invoke hr=0x{:08X}, exec={})".format(
                verb, hr_invoke & 0xFFFFFFFF, success)
            return False
        return True
    except Exception as exc:
        LAST_ERROR = repr(exc)
        return False
    finally:
        if subclass_set and old_wndproc:
            try:
                set_long_ptr = getattr(user32, "SetWindowLongPtrW", None)
                if callable(set_long_ptr):
                    set_long_ptr.argtypes = [wt.HWND, ctypes.c_int, VOIDP]
                    set_long_ptr.restype = VOIDP
                    set_long_ptr(owner_hwnd, GWLP_WNDPROC, old_wndproc)
                else:
                    set_long = user32.SetWindowLongW
                    set_long.argtypes = [wt.HWND, ctypes.c_int, VOIDP]
                    set_long.restype = VOIDP
                    set_long(owner_hwnd, GWLP_WNDPROC, old_wndproc)
            except Exception:
                pass
        wndproc_ref = None
        if menu:
            try:
                user32.DestroyMenu(menu)
            except Exception:
                pass
        _release(pcm3, IContextMenu3Vtbl)
        _release(pcm2, IContextMenu2Vtbl)
        _release(pcm, IContextMenuVtbl)
        _release(parent, IShellFolderVtbl)
        _release(desktop, IShellFolderVtbl)
        try:
            if pidl.value:
                ole32.CoTaskMemFree(pidl)
        except Exception:
            pass
        if com_started:
            try:
                ole32.CoUninitialize()
            except Exception:
                pass
