#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Per-monitor desktop wallpapers through IDesktopWallpaper (Windows 8+).

Pure standard library, no Qt.  Every public function catches its own errors so
a disconnected monitor, a missing file or a COM failure can never take the
application down.  ``_DesktopWallpaper`` is the single COM seam: tests replace
that class with a fake and exercise the rest of the module unchanged.
"""
import ctypes
import ctypes.wintypes as wintypes
import hashlib
import os
import shutil
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import core

WALLPAPER_DIR = core.APP_DIR / "wallpapers"

_STYLE_POSITIONS = {"center": 0, "tile": 1, "stretch": 2, "fit": 3, "fill": 4}
_IMAGE_EXTS = (".jpg", ".png", ".bmp")
_MAX_BYTES = 25 * 1024 * 1024
_TIMEOUT = 15

_COINIT_APARTMENTTHREADED = 0x00000002
_RPC_E_CHANGED_MODE = -2147417850  # 0x80010106
_CLSCTX_ALL = 0x17
_S_OK = 0
_S_FALSE = 1
_EDD_GET_DEVICE_INTERFACE_NAME = 0x00000001
_MONITOR_DEFAULTTONEAREST = 0x00000002

# CLSID_DesktopWallpaper / IID_IDesktopWallpaper
_CLSID_DESKTOPWALLPAPER = "{C2CF3110-460E-4FC1-B9D0-8A1C0C9CC4BD}"
_IID_IDESKTOPWALLPAPER = "{B92B56A9-8B55-4E14-9A89-0199BBB6F93B}"

# IDesktopWallpaper vtable slots, AFTER IUnknown's QueryInterface/AddRef/Release
# (0-2).  Verified against the Windows SDK IDL (ShObjIdl_core.idl):
#   3 SetWallpaper          4 GetWallpaper
#   5 GetMonitorDevicePathAt 6 GetMonitorDevicePathCount
#   7 GetMonitorRECT        8 SetBackgroundColor
#   9 GetBackgroundColor    10 SetPosition
#   11 GetPosition          12 SetSlideshow
#   13 GetSlideshow         14 SetSlideshowOptions
#   15 GetSlideshowOptions  16 AdvanceSlideshow
#   17 GetStatus            18 Enable
_VT_SET_WALLPAPER = 3
_VT_GET_WALLPAPER = 4
_VT_SET_POSITION = 10
_VT_GET_POSITION = 11
_VT_GET_SLIDESHOW = 13
_VT_RELEASE = 2


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


def _guid(text):
    # A GUID's textual fields are big-endian numbers; ctypes writes the
    # numeric fields into memory in native (little-endian) order for us.
    raw = bytes.fromhex(text.strip("{} ").replace("-", ""))
    return _GUID(int.from_bytes(raw[:4], "big"),
                 int.from_bytes(raw[4:6], "big"),
                 int.from_bytes(raw[6:8], "big"),
                 (ctypes.c_ubyte * 8)(*raw[8:16]))


class _MonitorInfoExW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD),
                ("szDevice", wintypes.WCHAR * 32)]


class _DisplayDeviceW(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD),
                ("DeviceName", wintypes.WCHAR * 32),
                ("DeviceString", wintypes.WCHAR * 128),
                ("StateFlags", wintypes.DWORD),
                ("DeviceID", wintypes.WCHAR * 128),
                ("DeviceKey", wintypes.WCHAR * 128)]


# HRESULT (LONG) STDMETHODCALLTYPE (this, ...)
_RELEASE_PROTO = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)
_SET_WALLPAPER_PROTO = ctypes.WINFUNCTYPE(wintypes.LONG, ctypes.c_void_p,
                                          wintypes.LPCWSTR, wintypes.LPCWSTR)
_GET_WALLPAPER_PROTO = ctypes.WINFUNCTYPE(wintypes.LONG, ctypes.c_void_p,
                                          wintypes.LPCWSTR,
                                          ctypes.POINTER(ctypes.c_void_p))
_SET_POSITION_PROTO = ctypes.WINFUNCTYPE(wintypes.LONG, ctypes.c_void_p,
                                         wintypes.UINT)
_GET_POSITION_PROTO = ctypes.WINFUNCTYPE(wintypes.LONG, ctypes.c_void_p,
                                         ctypes.POINTER(wintypes.UINT))
_GET_SLIDESHOW_PROTO = ctypes.WINFUNCTYPE(wintypes.LONG, ctypes.c_void_p,
                                          ctypes.POINTER(ctypes.c_void_p))

_ole32 = None


def _com():
    """Load and configure ole32 once, with explicit 64-bit-safe signatures."""
    global _ole32
    if _ole32 is None:
        ole = ctypes.WinDLL("ole32", use_last_error=True)
        ole.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        ole.CoInitializeEx.restype = wintypes.LONG
        ole.CoUninitialize.argtypes = []
        ole.CoUninitialize.restype = None
        ole.CoCreateInstance.argtypes = [
            ctypes.POINTER(_GUID), ctypes.c_void_p, wintypes.DWORD,
            ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)]
        ole.CoCreateInstance.restype = wintypes.LONG
        ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        ole.CoTaskMemFree.restype = None
        _ole32 = ole
    return _ole32


class _DesktopWallpaper:
    """Thin ctypes wrapper around IDesktopWallpaper.

    Use as a context manager.  CoInitializeEx is called with
    COINIT_APARTMENTTHREADED; RPC_E_CHANGED_MODE means this thread was already
    initialised (in another mode), so that apartment belongs to its owner and
    must NOT be uninitialised here.
    """

    def __init__(self):
        self._ptr = None
        self._vtable = None
        self._owns_apartment = False

    def __enter__(self):
        ole = _com()
        hr = ole.CoInitializeEx(None, _COINIT_APARTMENTTHREADED)
        if hr in (_S_OK, _S_FALSE):
            self._owns_apartment = True
        elif hr != _RPC_E_CHANGED_MODE:
            # Any other failure leaves COM unusable; do not uninitialise it.
            raise OSError(f"CoInitializeEx failed: 0x{hr & 0xffffffff:08X}")

        clsid = _guid(_CLSID_DESKTOPWALLPAPER)
        iid = _guid(_IID_IDESKTOPWALLPAPER)
        ptr = ctypes.c_void_p()
        hr = ole.CoCreateInstance(ctypes.byref(clsid), None, _CLSCTX_ALL,
                                  ctypes.byref(iid), ctypes.byref(ptr))
        if hr < 0 or not ptr.value:
            if self._owns_apartment:
                ole.CoUninitialize()
                self._owns_apartment = False
            raise OSError(f"CoCreateInstance failed: 0x{hr & 0xffffffff:08X}")
        self._ptr = ptr
        self._vtable = ctypes.cast(
            ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        ole = _com()
        if self._ptr is not None and self._ptr.value:
            try:
                self._call(_VT_RELEASE, _RELEASE_PROTO)()
            except Exception:
                pass
            self._ptr = None
            self._vtable = None
        if self._owns_apartment:
            self._owns_apartment = False
            ole.CoUninitialize()
        return False

    def _call(self, slot, prototype):
        return prototype(self._vtable[slot])

    @staticmethod
    def _check(hr, what):
        if hr < 0:
            raise OSError(f"{what} failed: 0x{hr & 0xffffffff:08X}")

    def set_wallpaper(self, monitor, abs_path):
        """Set one monitor's image; monitor=None means every monitor."""
        method = self._call(_VT_SET_WALLPAPER, _SET_WALLPAPER_PROTO)
        self._check(method(self._ptr, monitor or None, str(abs_path)),
                    "SetWallpaper")

    def get_wallpaper(self, monitor=None):
        """Return the image path for a monitor ('' when none is assigned)."""
        raw = ctypes.c_void_p()
        method = self._call(_VT_GET_WALLPAPER, _GET_WALLPAPER_PROTO)
        self._check(method(self._ptr, monitor or None, ctypes.byref(raw)),
                    "GetWallpaper")
        try:
            return ctypes.wstring_at(raw) if raw.value else ""
        finally:
            if raw.value:
                _com().CoTaskMemFree(raw)

    def set_position(self, pos):
        method = self._call(_VT_SET_POSITION, _SET_POSITION_PROTO)
        self._check(method(self._ptr, int(pos)), "SetPosition")

    def get_position(self):
        value = wintypes.UINT()
        method = self._call(_VT_GET_POSITION, _GET_POSITION_PROTO)
        self._check(method(self._ptr, ctypes.byref(value)), "GetPosition")
        return int(value.value)

    def get_slideshow(self):
        """True when a slideshow image collection is currently assigned."""
        items = ctypes.c_void_p()
        method = self._call(_VT_GET_SLIDESHOW, _GET_SLIDESHOW_PROTO)
        self._check(method(self._ptr, ctypes.byref(items)), "GetSlideshow")
        active = bool(items.value)
        if items.value:
            # IShellItemArray inherits IUnknown: Release is vtable slot 2.
            # The pointer itself is the COM object, NOT a function address --
            # calling it directly is an access violation (seen when opening
            # the Wallpaper page in v5.17/v5.18).
            try:
                vtable = ctypes.cast(
                    items, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                release = _RELEASE_PROTO(vtable[2])
                release(items)
            except Exception:
                pass
        return active


# ---------------------------------------------------------------------------
# monitors
# ---------------------------------------------------------------------------
def _display_device_info(device):
    """(hardware id, friendly label) for a \\\\.\\DISPLAYn name."""
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.EnumDisplayDevicesW.argtypes = [
            wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(_DisplayDeviceW),
            wintypes.DWORD]
        user32.EnumDisplayDevicesW.restype = wintypes.BOOL
        display = _DisplayDeviceW()
        display.cb = ctypes.sizeof(display)
        ok = user32.EnumDisplayDevicesW(
            device, 0, ctypes.byref(display), _EDD_GET_DEVICE_INTERFACE_NAME)
        if not ok:
            return "", ""
        return display.DeviceID.strip(), display.DeviceString.strip()
    except Exception:
        return "", ""


def monitors_info():
    """Currently attached monitors, newest information first; never raises.

    EnumDisplayMonitors gives the live rectangle, MonitorFromPoint plus
    GetMonitorInfoW gives the reliable \\\\.\\DISPLAYn name, and
    EnumDisplayDevicesW supplies the hardware id and a human label.  A monitor
    whose details cannot be read is still returned with hwid='' so its saved
    entry remains reachable by device name.
    """
    result = []
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR,
                                           ctypes.POINTER(_MonitorInfoExW)]
        user32.GetMonitorInfoW.restype = wintypes.BOOL
        user32.EnumDisplayDevicesW.argtypes = [
            wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(_DisplayDeviceW),
            wintypes.DWORD]
        user32.EnumDisplayDevicesW.restype = wintypes.BOOL
        user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        user32.MonitorFromPoint.restype = wintypes.HMONITOR

        callback_type = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
            ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

        def collect(handle, _hdc, rect, _data):
            try:
                bounds = rect.contents
                centre = wintypes.POINT(
                    (bounds.left + bounds.right) // 2,
                    (bounds.top + bounds.bottom) // 2)
                live = user32.MonitorFromPoint(centre, _MONITOR_DEFAULTTONEAREST)
                info = _MonitorInfoExW()
                info.cbSize = ctypes.sizeof(info)
                if live and user32.GetMonitorInfoW(live, ctypes.byref(info)):
                    device = info.szDevice.strip()
                    display_rect = info.rcMonitor
                else:
                    device, display_rect = "", bounds
                if not device:
                    device = str(handle.value or "")
                hwid, label = _display_device_info(device)
                width = max(0, display_rect.right - display_rect.left)
                height = max(0, display_rect.bottom - display_rect.top)
                result.append({"device": device, "hwid": hwid,
                               "label": label or device or hwid,
                               "width": int(width), "height": int(height),
                               "key": hwid or device})
            except Exception:
                pass
            return True

        callback = callback_type(collect)
        user32.EnumDisplayMonitors(None, None, callback, 0)
    except Exception:
        return []
    return result


# ---------------------------------------------------------------------------
# configuration / application
# ---------------------------------------------------------------------------
def supported():
    """True when the Windows wallpaper COM interface can be created."""
    try:
        with _DesktopWallpaper():
            return True
    except Exception:
        return False


def set_style(style):
    """Apply one DWPOS_* style; 'span' is rejected because it breaks per-monitor."""
    try:
        pos = _STYLE_POSITIONS.get(str(style).strip().lower())
    except Exception:
        return False
    if pos is None:
        return False
    try:
        with _DesktopWallpaper() as wallpaper:
            wallpaper.set_position(pos)
        return True
    except Exception:
        return False


def _wallpaper_parts(config):
    raw = config.get("wallpapers") if isinstance(config, dict) else None
    if not isinstance(raw, dict):
        return {}, {}
    sets = raw.get("sets") if isinstance(raw.get("sets"), dict) else {}
    return raw, sets


def _entry_for(set_map, monitor):
    """Exact hwid key first, then device key, then a metadata fallback."""
    hwid = monitor.get("hwid") or ""
    device = monitor.get("device") or ""
    key = monitor.get("key") or hwid or device
    for candidate in (key, hwid, device):
        if candidate and candidate in set_map and isinstance(set_map[candidate], dict):
            return set_map[candidate]
    for entry in set_map.values():
        if not isinstance(entry, dict):
            continue
        if hwid and entry.get("hwid") == hwid:
            return entry
        if device and entry.get("device") == device:
            return entry
    return None


def _entry_file(entry):
    name = entry.get("file") if isinstance(entry, dict) else None
    if not isinstance(name, str) or not name.strip():
        return None
    path = Path(name.strip()).expanduser()
    if not path.is_absolute():
        path = WALLPAPER_DIR / path
    return path


def apply(config, desktop_id=None):
    """Apply the configured wallpapers to all currently attached monitors."""
    outcome = {"applied": [], "skipped": [], "errors": []}
    try:
        raw, sets = _wallpaper_parts(config)
        if not bool(raw.get("enabled")):
            return outcome

        per_desktop = bool(raw.get("per_desktop"))
        chosen = None
        if per_desktop and desktop_id is not None:
            wanted = str(desktop_id)
            candidate = sets.get(wanted)
            if not isinstance(candidate, dict):
                for key, value in sets.items():
                    if str(key).lower() == wanted.lower() and isinstance(value, dict):
                        candidate = value
                        break
            if isinstance(candidate, dict):
                chosen = candidate
        if chosen is None:
            candidate = sets.get("*")
            chosen = candidate if isinstance(candidate, dict) else {}

        targets = []
        for monitor in monitors_info():
            device = monitor.get("device") or monitor.get("key") or "unknown"
            # IDesktopWallpaper identifies a monitor by its device interface
            # path (the same string EnumDisplayDevices returns as DeviceID),
            # NOT by the \\.\DISPLAYn name used by the Win32 display API.
            monitor_id = monitor.get("hwid") or device
            try:
                entry = _entry_for(chosen, monitor)
                if not entry:
                    outcome["skipped"].append(device)
                    continue
                path = _entry_file(entry)
                if path is None:
                    outcome["skipped"].append(device)
                    continue
                if not path.is_file():
                    outcome["errors"].append(device + ": file not found: " + str(path))
                    continue
                targets.append((device, monitor_id, path))
            except Exception as exc:
                outcome["errors"].append(device + ": " + repr(exc))

        # Enabling the feature without choosing any image must not rewrite the
        # user's wallpaper style (or anything else) in Windows.
        if not targets:
            return outcome

        style = raw.get("style", "fill")
        if not set_style(style):
            outcome["errors"].append("invalid wallpaper style: " + str(style))

        for device, monitor_id, path in targets:
            try:
                with _DesktopWallpaper() as wallpaper:
                    wallpaper.set_wallpaper(monitor_id, str(path.resolve()))
                outcome["applied"].append(device)
            except Exception as exc:
                outcome["errors"].append(device + ": " + repr(exc))
    except Exception as exc:
        outcome["errors"].append(repr(exc))
    return outcome


# ---------------------------------------------------------------------------
# cached files
# ---------------------------------------------------------------------------
def _image_ext(data):
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"BM"):
        return ".bmp"
    return ""


def _cached_name(source, ext):
    digest = hashlib.sha256(str(source).encode("utf-8", "replace")).hexdigest()
    return digest[:16] + ext


def _write_cached(source, data):
    ext = _image_ext(data)
    if not ext:
        raise ValueError("only JPEG, PNG and BMP images are supported")
    name = _cached_name(source, ext)
    WALLPAPER_DIR.mkdir(parents=True, exist_ok=True)
    target = WALLPAPER_DIR / name
    if target.is_file():
        return str(target)
    temp = WALLPAPER_DIR / (name + ".tmp")
    try:
        with open(temp, "wb") as handle:
            handle.write(data)
        os.replace(temp, target)
    except Exception:
        try:
            temp.unlink()
        except OSError:
            pass
        raise
    return str(target)


def import_file(path):
    """Validate and cache a local image; result: ok / file / error."""
    try:
        source = Path(os.path.expanduser(str(path))).resolve()
        if not source.is_file():
            raise OSError("file not found: " + str(source))
        size = source.stat().st_size
        if size <= 0:
            raise ValueError("the file is empty")
        if size > _MAX_BYTES:
            raise ValueError("the file is larger than 25 MB")
        data = source.read_bytes()
        if len(data) > _MAX_BYTES:
            raise ValueError("the file is larger than 25 MB")
        return {"ok": True, "file": _write_cached(str(source), data), "error": ""}
    except Exception as exc:
        return {"ok": False, "file": "", "error": str(exc) or repr(exc)}


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects that leave http/https (file:, data:, ...)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _http_url(newurl):
            raise urllib.error.HTTPError(
                req.full_url, code, "unsafe redirect: " + str(newurl), headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _http_url(url):
    try:
        parts = urllib.parse.urlsplit(str(url))
    except Exception:
        return False
    return (parts.scheme.lower() in ("http", "https") and bool(parts.netloc)
            and not any(ch.isspace() for ch in str(url)))


def download(url):
    """Download and cache an image synchronously; safe from a worker thread."""
    outcome = {"ok": False, "file": "", "error": "", "url": str(url)}
    try:
        if not _http_url(url):
            raise ValueError("only http and https URLs are allowed")
        request = urllib.request.Request(
            str(url), headers={"User-Agent": "Desktop Switch wallpaper loader"})
        opener = urllib.request.build_opener(_SafeRedirect())
        with opener.open(request, timeout=_TIMEOUT) as response:
            final_url = response.geturl()
            if not _http_url(final_url):
                raise ValueError("the final URL is not an http/https URL")
            try:
                declared = int(response.headers.get("Content-Length", "0"))
            except (TypeError, ValueError):
                declared = 0
            if declared > _MAX_BYTES:
                raise ValueError("the file is larger than 25 MB")
            data = bytearray()
            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > _MAX_BYTES:
                    raise ValueError("the file is larger than 25 MB")
        if not _http_url(final_url):
            raise ValueError("the final URL is not an http/https URL")
        outcome["url"] = final_url
        outcome["file"] = _write_cached(final_url, bytes(data))
        outcome["ok"] = True
        return outcome
    except Exception as exc:
        outcome["error"] = str(exc) or repr(exc)
        return outcome


def active_wallpapers():
    """Currently displayed image per attached monitor; never raises.

    Keys mirror ``monitors_info()``: the monitor "key" (hardware id when
    available, else device) plus the device name as an alias.  The value is
    what ``GetWallpaper`` reports right now, queried by the hardware id (the
    device interface path), not by the ``\\\\.\\DISPLAYn`` name.
    """
    try:
        monitors = monitors_info()
        if not monitors:
            return {}
        result = {}
        with _DesktopWallpaper() as wallpaper:
            for monitor in monitors:
                if not isinstance(monitor, dict):
                    continue
                hwid = monitor.get("hwid") or ""
                device = monitor.get("device") or ""
                key = monitor.get("key") or hwid or device
                if not key:
                    continue
                # IDesktopWallpaper needs the device interface path (hwid),
                # never the \\.\DISPLAYn name from the Win32 display API.
                monitor_id = hwid or device
                try:
                    path = wallpaper.get_wallpaper(monitor_id) or ""
                except Exception:
                    path = ""
                result[key] = path
                if device and device != key:
                    result[device] = path
        return result
    except Exception:
        return {}


def slideshow_enabled():
    try:
        with _DesktopWallpaper() as wallpaper:
            return bool(wallpaper.get_slideshow())
    except Exception:
        return False


def cleanup_unused(config):
    """Delete only cached image files no set refers to; return their count."""
    removed = 0
    try:
        used = set()
        _raw, sets = _wallpaper_parts(config)
        for set_map in sets.values():
            if not isinstance(set_map, dict):
                continue
            for entry in set_map.values():
                if not isinstance(entry, dict):
                    continue
                name = entry.get("file")
                if isinstance(name, str) and name.strip():
                    used.add(Path(name.strip()).name.lower())
        if not WALLPAPER_DIR.is_dir():
            return 0
        for item in WALLPAPER_DIR.iterdir():
            try:
                if not item.is_file() or item.name.lower() in used:
                    continue
                stem, ext = os.path.splitext(item.name)
                if ext.lower() not in _IMAGE_EXTS or len(stem) != 16:
                    continue
                if any(char not in "0123456789abcdef" for char in stem.lower()):
                    continue
                item.unlink()
                removed += 1
            except OSError:
                continue
    except Exception:
        return removed
    return removed
