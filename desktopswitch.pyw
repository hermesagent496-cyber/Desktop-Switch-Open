#!/usr/bin/env pythonw
# -*- coding: utf-8 -*-
"""Desktop Switch - launcher entry point.

The desktop shortcut points at this file, so it stays.  All work now happens
in three single-purpose modules:

* ``core.py``           - pure logic (config, icons, virtual desktops, tray)
* ``ui_qt.py``          - the whole interface on one Qt event loop
* ``desktop_groups.py`` - the desktop boxes

There is no Tkinter left and no bridge between two GUI toolkits.
"""
import ctypes
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


# ---------------------------------------------------------------------------
# Startup diagnostics: written before the heavy imports, so a cold Windows
# login can be measured phase by phase.  Plain append only, no dependency on
# core/ui_qt being importable yet.
# ---------------------------------------------------------------------------
_BOOT_T0 = time.perf_counter()

if getattr(sys, "frozen", False) or "__compiled__" in globals():
    _BOOT_APP_DIR = (Path(os.environ.get("LOCALAPPDATA", str(Path(sys.executable).parent)))
                     / "Desktop Switch")
else:
    _BOOT_APP_DIR = Path(__file__).resolve().parent


def _process_age_ms():
    """Milliseconds since Windows created this process (best effort)."""
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.GetProcessTimes.argtypes = [ctypes.c_void_p,
                                        ctypes.POINTER(ctypes.c_ulonglong),
                                        ctypes.POINTER(ctypes.c_ulonglong),
                                        ctypes.POINTER(ctypes.c_ulonglong),
                                        ctypes.POINTER(ctypes.c_ulonglong)]
        creation = ctypes.c_ulonglong()
        exit_time = ctypes.c_ulonglong()
        kernel = ctypes.c_ulonglong()
        user = ctypes.c_ulonglong()
        if k32.GetProcessTimes(k32.GetCurrentProcess(), ctypes.byref(creation),
                               ctypes.byref(exit_time), ctypes.byref(kernel),
                               ctypes.byref(user)):
            created = creation.value / 10_000_000 - 11644473600
            return int((time.time() - created) * 1000)
    except Exception:
        pass
    return int((time.perf_counter() - _BOOT_T0) * 1000)


def boot_log(stage):
    """Append one startup timing line next to desktopswitch.log."""
    try:
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        since = int((time.perf_counter() - _BOOT_T0) * 1000)
        age = _process_age_ms()
        _BOOT_APP_DIR.mkdir(parents=True, exist_ok=True)
        with open(_BOOT_APP_DIR / "desktopswitch.log", "a", encoding="utf-8") as handle:
            handle.write(f"{stamp}  startup timing: {stage} "
                         f"(process +{age} ms, script +{since} ms)\n")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Early single-instance guard.  Check the mutex BEFORE importing PyQt6, so the
# fallback Run-key copy exits in milliseconds instead of loading the whole UI
# a second time while Windows is still logging in.
# ---------------------------------------------------------------------------
_EARLY_MUTEX = None


def _early_single_instance():
    global _EARLY_MUTEX
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool,
                                          ctypes.c_wchar_p]
        _EARLY_MUTEX = kernel32.CreateMutexW(None, False, "Local\\DesktopSwitchApp")
        return ctypes.get_last_error() != 183
    except Exception:
        return True


if __name__ == "__main__":
    boot_log("launcher entry")
    if not _early_single_instance():
        boot_log("already running - exiting early")
        if "--autostart" not in sys.argv:
            try:
                ctypes.windll.user32.MessageBoxW(
                    None, "Desktop Switch is already running.", "Desktop Switch", 0x40)
            except Exception:
                pass
        raise SystemExit(0)

    from ui_qt import main  # noqa: E402

    boot_log("ui_qt imported")
    try:
        main(boot_t0=_BOOT_T0, boot_log=boot_log, instance_owned=True)
    except TypeError:
        # Compatibility with an older ui_qt module during an in-place update.
        main()
