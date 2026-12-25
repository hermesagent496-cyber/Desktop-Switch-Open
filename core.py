#!/usr/bin/env pythonw
# -*- coding: utf-8 -*-
"""Desktop Switch - give every Windows 11 virtual desktop its own icons.

Windows shows one and the same Desktop folder on every virtual desktop.
This little program keeps a separate set of shortcuts per virtual desktop and
moves them in and out of the Desktop folder when you switch, so each virtual
desktop looks different.

Standard library only. Run by double-clicking "Desktop Switch.lnk".
"""
import ctypes
import ctypes.wintypes as wintypes
import datetime
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import uuid
import webbrowser
import winreg

# Never load packages from another program's virtual environment: they can be
# built for a different Python and break the icons.
sys.path[:] = [entry for entry in sys.path if "local-operator" not in entry.lower()]
from pathlib import Path

APP_NAME = "Desktop Switch"
APP_VERSION = "5.41"
COPYRIGHT = chr(169) + " copyright by Theodor Nikoles"
MAIL_TO = "gia2efarmoges@gmail.com"
SHARED_TAB = "Shared icons"
INFO_TAB = "Info"
INFO_TEXT = [
    "Desktop Switch {version} — η επιφάνεια εργασίας σου, όπως θα έπρεπε να είναι!",
    "",
    "Τα Windows σου δίνουν πολλαπλές εικονικές επιφάνειες — αλλά η ίδια ακαταστασία εικονιδίων σε ακολουθεί παντού. Το Desktop Switch το αλλάζει αυτό: κάθε επιφάνεια γίνεται ο δικός σου χώρος, με τα δικά της εικονίδια, τα δικά της κουτιά και τη δική της ταπετσαρία.",
    "",
    "Γιατί να το δοκιμάσεις;",
    "• Μία επιφάνεια για τη δουλειά, μία για τα προσωπικά, μία για τα παιχνίδια — κάθε μία με τα δικά της εικονίδια, και αλλάζεις χώρο με ένα Ctrl+Win+βέλος.",
    "• Κοινόχρηστα εικονίδια όπου τα χρειάζεσαι: ό,τι βάλεις στα «Κοινόχρηστα» εμφανίζεται σε όλες τις επιφάνειες.",
    "• Κουτιά στυλ Fences πάνω στην επιφάνεια: ομαδοποιείς εικονίδια, μεγαλώνουν μόνα τους, με δικό σου χρώμα και μέγεθος — και κάθε επιφάνεια κρατά τα δικά της κουτιά.",
    "• Ταπετσαρία ανά επιφάνεια και ανά οθόνη: κάθε χώρος με τη δική του εικόνα, όπως ακριβώς τον φαντάζεσαι.",
    "• Ρίξε (drag) οτιδήποτε από τον Explorer πάνω στην επιφάνεια ή μέσα σε κουτί — το Desktop Switch το τοποθετεί μόνο του στη σωστή θέση.",
    "• Ασφάλεια πρώτα: τα εικονίδια δεν διαγράφονται ποτέ, ένα watchdog τα επαναφέρει όλα αν κλείσει η εφαρμογή απότομα, και οι ρυθμίσεις σου κρατούν αυτόματα αντίγραφα ασφαλείας.",
    "",
    "Ελληνικά, από τον κατασκευαστή του — και η φόρμα επικοινωνίας είναι ακριβώς από κάτω, για απορίες και προτάσεις.",
    "Όλα τοπικά, χωρίς internet, χωρίς λογαριασμούς, χωρίς διαφημίσεις.",
]

EXE_DIR = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
           else Path(__file__).resolve().parent)
# Packaged (MSIX Store) installs live in a read-only folder, so packaged runs
# keep ALL user data in a writable per-user dir; source runs are unchanged.
APP_DIR = (Path(os.environ.get("LOCALAPPDATA", str(EXE_DIR))) / "Desktop Switch"
           if getattr(sys, "frozen", False) else EXE_DIR)
APP_ICON = EXE_DIR / "icons" / "Desktop_Switch.ico"
CONFIG_PATH = APP_DIR / "config.json"
PROFILES_DIR = APP_DIR / "profiles"
LOG_PATH = APP_DIR / "desktopswitch.log"
STATE_PATH = APP_DIR / "state.json"
RUN_VALUE = "DesktopSwitch"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
TASK_NAME = "DesktopSwitch Early Start"
# MSIX/Store installs declare a windows.startupTask extension (see the
# packaged manifest).  Only the packaged app itself may enable/disable it,
# so packaged runs use the WinRT StartupTask API instead of the Run key.
STARTUP_TASK_ID = "DesktopSwitchStartup"
STARTUP_TASK_MARKER = APP_DIR / "startup_task_checked.flag"
# Packaged (Store) builds run a 14-day all-features trial, then ask for the
# one-time purchase.  Source/GitHub builds are unlimited (anyone may build
# the open code themselves); the trial therefore only applies when frozen.
# The start date lives in the user's own config, so deleting the whole data
# folder also resets the trial - accepted for this simple first version.
TRIAL_DAYS = 14
STORE_PRODUCT_ID = ""  # filled in from Partner Center after name reservation

# One-click starter scenarios.  They only fill desktops that have no icons and
# no boxes yet, so an existing setup is never overwritten.  Matching is based
# on shortcut names found in the Windows Start Menu; nothing is invented.
PRESET_KINDS = ("work", "personal", "gaming")
PRESET_LABELS = {"work": "Εργασία", "personal": "Προσωπικά", "gaming": "Gaming"}
PRESET_KEYWORDS = {
    "gaming": ("steam", "epic", "battle", "rockstar", "ubisoft", "xbox",
               "geforce", "nvidia", "twitch", "minecraft", "riot", "playstation",
               "game", "discord"),
    "work": ("word", "excel", "powerpoint", "outlook", "office", "teams",
             "zoom", "slack", "chrome", "edge", "firefox", "pdf", "acrobat",
             "dropbox", "onedrive", "terminal", "vscode", "visual studio",
             "notepad", "obs studio"),
    "personal": ("spotify", "netflix", "youtube", "instagram", "facebook",
                 "messenger", "whatsapp", "telegram", "photos", "music",
                 "itunes", "gallery", "camera", "vlc"),
}


def preset_for_name(name):
    """Return the preset a Start Menu shortcut name belongs to, or None."""
    low = str(name).lower()
    for kind in ("gaming", "work", "personal"):
        for word in PRESET_KEYWORDS[kind]:
            if word in low:
                return kind
    return None


def preset_plan(config, guids, start_names):
    """Describe what each scenario would do.  Pure - changes nothing."""
    plan = []
    for index, kind in enumerate(PRESET_KINDS):
        if index >= len(guids):
            break
        desktop_id = guids[index]
        existing_profiles = (config.get("profiles") or {}).get(desktop_id) or []
        existing_groups = (config.get("groups") or {}).get(desktop_id) or []
        plan.append({
            "index": index,
            "kind": kind,
            "desktop_id": desktop_id,
            "names": [name for name in start_names if preset_for_name(name) == kind],
            "has_data": bool(existing_profiles or existing_groups),
        })
    return plan
VD_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\VirtualDesktops"
SHELL_ICON_KEY = chr(92).join([
    "Software", "Microsoft", "Windows", "CurrentVersion", "Explorer", "HideDesktopIcons", "NewStartPanel"])
SHELL_ICON_GUIDS = ("{20D04FE0-3AEA-1069-A2D8-08002B30309D}",    # This PC
                    "{645FF040-5081-101B-9F08-00AA002F954E}")    # Recycle Bin
SHELL_FOLDERS = (r"Software\Microsoft\Windows\CurrentVersion\Explorer"
                 r"\User Shell Folders")
POLL_SECONDS = 0.15
MAX_LOG_BYTES = 250_000
# Crash-safety markers.  A hidden watchdog watches the main process and puts
# every icon back if it disappears without a clean "Exit" from the tray.
SESSION_FILE = APP_DIR / "session.pid"
CLEAN_EXIT_FILE = APP_DIR / "clean_exit.flag"
RECOVERED_FILE = APP_DIR / "crash_recovered.flag"
RESTORE_IN_PROGRESS_FILE = APP_DIR / "restore_in_progress.flag"


def _init_data_dir():
    """Packaged runs: create the data dir and migrate data left next to the
    exe by older packaged builds (one time, only when no data exists yet)."""
    if APP_DIR == EXE_DIR:
        return
    try:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        if CONFIG_PATH.exists() or not (EXE_DIR / "config.json").is_file():
            return
        for name in ("config.json", "state.json"):
            src = EXE_DIR / name
            if src.is_file():
                shutil.copy2(src, APP_DIR / name)
        for name in ("profiles", "groups", "wallpapers"):
            src = EXE_DIR / name
            if src.is_dir():
                shutil.copytree(src, APP_DIR / name, dirs_exist_ok=True)
    except Exception:
        pass  # data-dir init must never crash the app at import


_init_data_dir()

# Module-local DLL instances: assigning argtypes to ctypes.windll changes the
# process-wide function object and can break other libraries in this process.
_SHELL32 = ctypes.WinDLL("shell32", use_last_error=True)
_SHChangeNotify = _SHELL32.SHChangeNotify
_SHChangeNotify.argtypes = [wintypes.LONG, wintypes.DWORD,
                            wintypes.LPCWSTR, wintypes.LPCWSTR]
_SHChangeNotify.restype = None
_USER32 = ctypes.WinDLL("user32", use_last_error=True)
_USER32.SendMessageTimeoutW.argtypes = [
    wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
    wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
_USER32.SendMessageTimeoutW.restype = ctypes.c_ssize_t


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------
def log(message):
    try:
        if LOG_PATH.exists() and LOG_PATH.stat().st_size > MAX_LOG_BYTES:
            # one previous log is kept instead of throwing the history away
            try:
                os.replace(LOG_PATH, LOG_PATH.with_suffix(".log.1"))
            except OSError:
                LOG_PATH.unlink()
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(LOG_PATH, "a", encoding="utf-8") as handle:
            handle.write(f"{stamp}  {message}\n")
    except OSError:
        pass


def desktop_dir():
    """The real Desktop folder (it can be redirected, e.g. into OneDrive)."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SHELL_FOLDERS) as key:
            raw, _ = winreg.QueryValueEx(key, "Desktop")
        path = Path(os.path.expandvars(raw))
        if path.is_dir():
            return path
    except OSError:
        pass
    return Path(os.path.expanduser("~")) / "Desktop"


def pythonw_path():
    exe = Path(sys.executable)
    if exe.name.lower() == "python.exe":
        candidate = exe.with_name("pythonw.exe")
        if candidate.exists():
            return candidate
    return exe


def refresh_desktop():
    """Ask Explorer to re-read the Desktop folder (icons update by themselves
    anyway, this only makes it instant)."""
    try:
        SHCNE_UPDATEDIR = 0x00001000
        SHCNF_PATHW = 0x0005
        _SHChangeNotify(SHCNE_UPDATEDIR, SHCNF_PATHW, str(desktop_dir()), None)
    except Exception:                                  # pragma: no cover
        pass


def refresh_taskview():
    """Nudge Explorer/DWM after an icon or wallpaper change.

    Windows uses one desktop window for every virtual desktop, so a Task View
    thumbnail can stay stale after we swap the icon set or the wallpaper.  All
    three calls below are read-only refreshes: no desktop is created, removed
    or activated, and nothing is written to the config or the registry.
    """
    try:
        # SHCNE_ASSOCCHANGED / SHCNF_IDLIST: rebuild shell caches and thumbnails.
        _SHChangeNotify(0x08000000, 0x0000, None, None)
    except Exception:                                  # pragma: no cover
        pass
    try:
        ctypes.windll.dwmapi.DwmFlush()
    except Exception:                                  # pragma: no cover
        pass
    try:
        user32 = ctypes.windll.user32
        redraw = 0x0001 | 0x0080 | 0x0100               # INVALIDATE | ALLCHILDREN | UPDATENOW
        for cls in ("Progman", "WorkerW"):
            hwnd = 0
            while True:
                hwnd = user32.FindWindowExW(None, hwnd, cls, None)
                if not hwnd:
                    break
                user32.RedrawWindow(hwnd, None, None, redraw)
    except Exception:                                  # pragma: no cover
        pass


ADVANCED_KEY = chr(92).join(["Software", "Microsoft", "Windows", "CurrentVersion",
                              "Explorer", "Advanced"])


def _desktop_view():
    """The window that owns the desktop icon grid."""
    for parent_class in ("Progman", "WorkerW"):
        parent = None
        while True:
            if parent_class == "Progman":
                parent = ctypes.windll.user32.FindWindowW("Progman", None)
                candidates = [parent] if parent else []
            else:
                parent = ctypes.windll.user32.FindWindowExW(None, parent, "WorkerW", None)
                candidates = [parent] if parent else []
            for candidate in candidates:
                view = ctypes.windll.user32.FindWindowExW(candidate, None,
                                                          "SHELLDLL_DefView", None)
                if view:
                    return view
            if parent_class == "Progman" or not parent:
                break
    return None


def desktop_icons_hidden():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, ADVANCED_KEY) as key:
            return bool(winreg.QueryValueEx(key, "HideIcons")[0])
    except OSError:
        return False


def set_desktop_icons_hidden(hidden):
    """Show or hide the normal desktop icons. Returns True if it changed."""
    if desktop_icons_hidden() == bool(hidden):
        return False
    view = _desktop_view()
    timed_out = False
    if view:
        # WM_COMMAND with a bounded wait: an unresponsive Explorer must never
        # block the UI thread.  The registry write below is the fallback.
        result = ctypes.c_size_t()
        try:
            answered = _USER32.SendMessageTimeoutW(
                view, 0x0111, 0x7402, 0, 0x0002, 1000, ctypes.byref(result))
        except Exception:
            answered = 0
        if not answered:
            timed_out = True
            log("desktop icon toggle timed out; writing the registry setting directly")
    if timed_out or desktop_icons_hidden() != bool(hidden):
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, ADVANCED_KEY, 0,
                                    winreg.KEY_ALL_ACCESS) as key:
                winreg.SetValueEx(key, "HideIcons", 0, winreg.REG_DWORD,
                                  1 if hidden else 0)
            _SHChangeNotify(0x08000000, 0x1000, None, None)
        except OSError as exc:
            log(f"could not change the desktop icon setting: {exc}")
            return False
    log(f"desktop icons {'hidden' if hidden else 'shown'}")
    return True


def read_virtual_desktops():
    """Return (list_of_desktop_ids, index_of_current) or None."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, VD_KEY) as key:
            ids, _ = winreg.QueryValueEx(key, "VirtualDesktopIDs")
            current, _ = winreg.QueryValueEx(key, "CurrentVirtualDesktop")
    except OSError:
        return None
    try:
        if not ids or len(ids) % 16 or not current:
            return None
        guids = [str(uuid.UUID(bytes_le=ids[i:i + 16])).upper()
                 for i in range(0, len(ids), 16)]
        current_id = str(uuid.UUID(bytes_le=current)).upper()
    except (ValueError, TypeError):
        return None
    if current_id not in guids:
        return None
    return guids, guids.index(current_id)


def read_virtual_desktop_names():
    r"""Return the names Windows gives to virtual desktops, keyed by GUID.

    Windows stores a custom name under ``...\VirtualDesktops\Desktops\{GUID}``.
    Desktops without a custom name simply have no entry (or an empty one), so
    callers can fall back to ``Desktop 1``, ``Desktop 2`` etc.
    """
    names = {}
    base = VD_KEY + r"\Desktops"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base) as key:
            count = winreg.QueryInfoKey(key)[0]
            for index in range(count):
                try:
                    sub_name = winreg.EnumKey(key, index)
                    with winreg.OpenKey(key, sub_name) as sub:
                        raw, _ = winreg.QueryValueEx(sub, "Name")
                except OSError:
                    continue
                name = str(raw).strip() if raw else ""
                if not name:
                    continue
                guid = sub_name.strip("{}").upper()
                names[guid] = name
    except OSError:
        pass
    return names


# --------------------------------------------------------------------------
# config
# --------------------------------------------------------------------------
def _as_int(value, default, lo=None, hi=None):
    """A config number that may be null or text; never crash on bad input."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    if lo is not None:
        number = max(lo, number)
    if hi is not None:
        number = min(hi, number)
    return number


def _clean_wallpapers(raw):
    """Persistent wallpaper settings: one set per desktop, '*' shared by all.

    Entries are kept verbatim even when their monitor is currently unplugged -
    the wallpaper has to come back when that screen is connected again.
    """
    clean = {"enabled": False, "style": "fill", "per_desktop": False,
             "refresh_on_start": False, "target": "*", "sets": {"*": {}}}
    if not isinstance(raw, dict):
        return clean
    for flag in ("enabled", "per_desktop", "refresh_on_start"):
        if isinstance(raw.get(flag), bool):
            clean[flag] = raw[flag]
    target = raw.get("target")
    if isinstance(target, str) and target.strip():
        clean["target"] = target.strip()
    style = raw.get("style")
    if (isinstance(style, str) and style.strip().lower()
            in ("fill", "fit", "stretch", "tile", "center")):
        clean["style"] = style.strip().lower()
    sets = raw.get("sets")
    if isinstance(sets, dict):
        cleaned = {}
        for desktop_id, monitors in sets.items():
            if not isinstance(monitors, dict):
                continue
            entries = {}
            for monitor_key, entry in monitors.items():
                if not isinstance(entry, dict):
                    continue
                item = {}
                for field in ("device", "hwid", "label", "file", "source",
                              "url", "kind"):
                    value = entry.get(field)
                    item[field] = value if isinstance(value, str) else ""
                if item["kind"] not in ("file", "url"):
                    item["kind"] = ("url" if item["url"] and not item["file"]
                                    else "file")
                entries[str(monitor_key)] = item
            cleaned[str(desktop_id)] = entries
        cleaned.setdefault("*", {})
        clean["sets"] = cleaned
    return clean


def _clean_config(data):
    """Turn whatever a file holds into a usable config, ignoring wrong types.

    One place does the checking, so a settings file loaded by hand behaves
    exactly like config.json does at start-up - all of it, not only the parts
    somebody remembered to copy.
    """
    config = {"autoswitch": True, "profiles": {}, "exclusive": {},
              "groups_on": False, "hide_icons": {}, "groups": {},
              "language": "en", "mail_text": "", "shared": [],
              "mail_sender_name": "", "mail_sender_email": "",
              "trial_start": "",
              "shared_migrated": True, "unplaced": [],
              "wallpapers": {"enabled": False, "style": "fill",
                             "per_desktop": False, "refresh_on_start": False,
                             "target": "*", "sets": {"*": {}}}}
    if isinstance(data, dict):
        if isinstance(data.get("autoswitch"), bool):
            config["autoswitch"] = data["autoswitch"]
        if isinstance(data.get("exclusive"), dict):
            config["exclusive"] = {k: bool(v) for k, v in data["exclusive"].items()}
        if isinstance(data.get("groups_on"), bool):
            config["groups_on"] = data["groups_on"]
        # hide_icons may be a legacy bool (applies to all desktops) or a
        # per-desktop dict {desktop_id: bool}.  Normalise to a dict.
        raw_hide = data.get("hide_icons")
        if isinstance(raw_hide, bool):
            if raw_hide:
                # legacy "hide everywhere" -> mark every known desktop
                config["hide_icons"] = {"_all": True}
            else:
                config["hide_icons"] = {}
        elif isinstance(raw_hide, dict):
            config["hide_icons"] = {str(k): bool(v) for k, v in raw_hide.items()}
        if isinstance(data.get("mail_text"), str):
            config["mail_text"] = data["mail_text"]
        for key in ("mail_sender_name", "mail_sender_email", "trial_start"):
            if isinstance(data.get(key), str):
                config[key] = data[key]
        if isinstance(data.get("groups"), dict):
            for desktop_id, groups in data["groups"].items():
                if not isinstance(groups, list):
                    continue
                clean = []
                for group in groups:
                    if not isinstance(group, dict) or "id" not in group:
                        continue
                    clean.append({"id": str(group.get("id")),
                                  "name": str(group.get("name", "Box")),
                                  "items": list(dict.fromkeys(
                                      str(x) for x in group.get("items", [])
                                      if isinstance(x, str))),
                                  "x": _as_int(group.get("x"), 80),
                                  "y": _as_int(group.get("y"), 80),
                                  "columns": _as_int(group.get("columns"), 4, 1, 12),
                                  "color": str(group.get("color") or ""),
                                  "size": _as_int(group.get("size"), 40, 24, 72),
                                   "gap": _as_int(group.get("gap"), 8, 0, 40),
                                   "w": _as_int(group.get("w"), 0, 0),
                                   "h": _as_int(group.get("h"), 0, 0),
                                   "rolled": bool(group.get("rolled", False))})
                config["groups"][desktop_id] = clean
        if isinstance(data.get("profiles"), dict):
            for desktop_id, names in data["profiles"].items():
                if isinstance(names, list):
                    config["profiles"][desktop_id] = list(dict.fromkeys(
                        n for n in names if isinstance(n, str)))
        if isinstance(data.get("shared"), list):
            config["shared"] = list(dict.fromkeys(
                n for n in data["shared"] if isinstance(n, str)))
        if isinstance(data.get("unplaced"), list):
            config["unplaced"] = list(dict.fromkeys(
                n for n in data["unplaced"] if isinstance(n, str)))
        if isinstance(data.get("shared_migrated"), bool):
            config["shared_migrated"] = data["shared_migrated"]
        # the window and the theme were being written but never read back, so
        # every start forgot them; keep them here
        if data.get("theme") in ("navy", "fluent", "light", "dark"):
            config["theme"] = data["theme"]
        if data.get("language") in ("el", "en"):
            config["language"] = data["language"]
        if isinstance(data.get("window"), dict):
            window = {}
            for key in ("w", "h", "x", "y"):
                try:
                    window[key] = int(data["window"][key])
                except (KeyError, TypeError, ValueError):
                    pass
            if window:
                window["max"] = bool(data["window"].get("max"))
                config["window"] = window
        config["wallpapers"] = _clean_wallpapers(data.get("wallpapers"))

    # A box owns the copy of an icon inside its own folder, so two boxes on
    # different desktops may legitimately list the same file name.  Never
    # de-duplicate between boxes: that emptied a whole box when another box
    # happened to contain the same shortcuts.  Only desktop profiles share
    # the one desktop folder, and boxes win there (prune_boxed_icons() follows
    # the same rule at runtime).
    boxed = set()
    for groups in config["groups"].values():
        for group in groups:
            boxed.update(group["items"])
    owner = set(boxed)
    for desktop_id, names in list(config["profiles"].items()):
        kept = []
        for name in names:
            if name in owner:
                continue
            owner.add(name)
            kept.append(name)
        config["profiles"][desktop_id] = kept
    return config


def repair_box_items(config, groups_root=None):
    """Put a box's icons back from the files the box already owns.

    The folder is the authoritative store for a box.  If a config lost the
    whole item list while the files are still on disk (for example during a
    watchdog restore), the box would look empty even though nothing was
    deleted.  Rebuild only a *completely* empty list: a partly filled box may
    be in the middle of a legitimate drag, and icons the user deliberately
    removed must not come back.
    """
    root = Path(groups_root) if groups_root is not None else APP_DIR / "groups"
    changed = False
    for boxes in (config.get("groups") or {}).values():
        for group in boxes or []:
            if group.get("items"):
                continue
            folder = root / str(group.get("id", ""))
            if not folder.is_dir():
                continue
            files = sorted((item.name for item in folder.iterdir()
                            if item.is_file() and item.name.lower() != "desktop.ini"),
                           key=str.lower)
            if not files:
                continue
            group["items"] = files
            changed = True
            log("restored " + str(len(files)) + " icon(s) for box "
                + str(group.get("name", "?")))
    return changed


def load_config():
    data = {}
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            log(f"config unreadable, trying the backup: {exc}")
            for spare in (APP_DIR / "config.backup.json",
                          APP_DIR / "config.backup2.json"):
                try:
                    data = json.loads(spare.read_text(encoding="utf-8"))
                    log("recovered settings from " + spare.name)
                    break
                except (OSError, ValueError):
                    continue
    config = _clean_config(data)
    if not isinstance(data, dict):
        config["shared_migrated"] = False

    # the first time this version runs, everything already on the desktop is
    # marked as shared, so nothing disappears
    if not config["shared_migrated"]:
        owned = set()
        for names in config["profiles"].values():
            owned.update(names)
        for groups in config["groups"].values():
            for group in groups:
                owned.update(group.get("items", []))
        folder = desktop_dir()
        if folder.exists():
            for item in folder.iterdir():
                if item.name not in owned and item.name not in config["shared"]:
                    config["shared"].append(item.name)
        config["shared_migrated"] = True
    return config


BACKUP_PATH = APP_DIR / "config.backup.json"


def save_config(config):
    """Write the settings, keeping the two previous versions as a safety net."""
    try:
        if CONFIG_PATH.exists():
            older = APP_DIR / "config.backup2.json"
            if BACKUP_PATH.exists():
                older.write_text(BACKUP_PATH.read_text(encoding="utf-8"),
                                 encoding="utf-8")
            BACKUP_PATH.write_text(CONFIG_PATH.read_text(encoding="utf-8"),
                                   encoding="utf-8")
    except OSError:
        pass
    temp = CONFIG_PATH.with_suffix(".json.tmp")
    temp.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, CONFIG_PATH)


def config_from_file(path):
    """Read a settings file written by "Save settings to a file".

    Everything comes back: the desktops, the boxes with their place, colour and
    size, the flags, the theme and the window. The whole file goes through the
    same check as config.json, so nothing is dropped on the way in.
    Returns (config, the date the file says it was saved).
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    incoming = data.get("config") if isinstance(data, dict) else None
    if not isinstance(incoming, dict):
        incoming = data if isinstance(data, dict) else None
    if not isinstance(incoming, dict) or "profiles" not in incoming:
        raise ValueError("this is not a Desktop Switch settings file")
    config = _clean_config(incoming)
    # a hand-loaded file must never trigger the "everything is shared" pass
    config["shared_migrated"] = True
    saved = ""
    if isinstance(data, dict) and isinstance(data.get("saved"), str):
        saved = data["saved"]
    return config, saved


def profile_dir(desktop_id):
    folder = PROFILES_DIR / desktop_id
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def parked_dir():
    """Icons hidden while an "only my icons" desktop is active."""
    return PROFILES_DIR / "_shared"


def public_parked_dir():
    return PROFILES_DIR / "_public"


def start_menu_dir():
    """Where Windows keeps the shortcuts of installed programs."""
    for base in (os.environ.get("APPDATA"), os.environ.get("ProgramData")):
        if not base:
            continue
        folder = Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        if folder.is_dir():
            return folder
    return Path(os.path.expanduser("~"))


def public_desktop_dir():
    """The "all users" desktop folder."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SHELL_FOLDERS) as key:
            raw, _ = winreg.QueryValueEx(key, "Common Desktop")
        path = Path(os.path.expandvars(raw))
        if path.is_dir():
            return path
    except OSError:
        pass
    return Path(r"C:\Users\Public\Desktop")


def load_state():
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(state):
    temp = STATE_PATH.with_suffix(".json.tmp")
    temp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    os.replace(temp, STATE_PATH)


def hide_shell_icons(hide):
    """Hide (or show again) This PC and Recycle Bin. False = nothing to do.
    
    Only the two classic icons (This PC, Recycle Bin) are managed here.
    The manager uses a separate function (set_shell_visible) for all four
    shell icons. This function is the authoritative one for the two icons
    that sync_icons cares about (exclusive desktop + hide_icons).
    """
    state = load_state()
    remembered = state.get("shell_icons") or {}
    if hide and remembered:
        return False
    if not hide and not remembered:
        # we hid nothing, so we have nothing to put back. Forcing the icons
        # visible here would undo a choice the user made themselves.
        return False
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, SHELL_ICON_KEY, 0,
                            winreg.KEY_ALL_ACCESS) as key:
        if hide:
            remembered = {}
            for guid in SHELL_ICON_GUIDS:
                try:
                    remembered[guid] = winreg.QueryValueEx(key, guid)[0]
                except FileNotFoundError:
                    remembered[guid] = None
                winreg.SetValueEx(key, guid, 0, winreg.REG_DWORD, 1)
        else:
            for guid, value in remembered.items():
                if value is None:
                    try:
                        winreg.DeleteValue(key, guid)
                    except FileNotFoundError:
                        pass
                else:
                    winreg.SetValueEx(key, guid, 0, winreg.REG_DWORD, int(value))
            remembered = {}
    if remembered:
        state["shell_icons"] = remembered
    else:
        state.pop("shell_icons", None)
    save_state(state)
    try:
        _SHChangeNotify(0x08000000, 0x1000, None, None)
    except Exception:
        pass
    return True


# --------------------------------------------------------------------------
# the icon mover
# --------------------------------------------------------------------------
def unique_path(target):
    """A free name next to target, so nothing is ever overwritten."""
    if not target.exists():
        return target
    stem, suffix = target.stem, target.suffix
    for index in range(2, 1000):
        candidate = target.with_name(f"{stem} ({index}){suffix}")
        if not candidate.exists():
            return candidate
    raise OSError("no free name for " + str(target))


# the older name, kept because desktop_groups and the lists call it
_unique = unique_path


def duplicates_dir():
    folder = PROFILES_DIR / "_duplicates"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def settle(source, target):
    """Move source to target, but never create a second icon of the same name.

    If something with that name is already there, the incoming file is kept
    aside in profiles/_duplicates instead of becoming "name (2)" - and it is
    written in the log, so an icon never disappears without an explanation.
    """
    source, target = Path(source), Path(target)
    if source == target:
        return False
    if target.exists():
        stray = duplicates_dir() / target.name
        index = 2
        while stray.exists():
            stray = duplicates_dir() / (target.stem + " (" + str(index) + ")" + target.suffix)
            index += 1
        log("kept " + source.name + " aside in profiles\\_duplicates ("
            + target.name + " was already there)")
        return _move(source, stray)
    return _move(source, target)


def _move(source, target):
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(target))
        return True
    except OSError as exc:
        log(f"could not move {source} -> {target}: {exc}")
        return False


def _settle_or_log(source, target):
    """settle() with a visible error when a move could not be made."""
    moved = settle(source, target)
    if not moved:
        log("icon move failed, config and files may differ: "
            + str(source) + " -> " + str(target))
    return moved


def sync_icons(config, desktop_id):
    """Show exactly the icons that belong to this virtual desktop."""
    if restore_in_progress():
        return False
    desktop = desktop_dir()
    desktop.mkdir(parents=True, exist_ok=True)
    profiles = config.get("profiles", {})
    only_mine = bool(config.get("exclusive", {}).get(desktop_id))
    mine = set(profiles.get(desktop_id, []))
    park, public_park = parked_dir(), public_parked_dir()
    public = public_desktop_dir()
    changed = False

    # 1. icons that belong to another virtual desktop leave the Desktop folder
    for other_id, names in profiles.items():
        if other_id == desktop_id:
            continue
        for name in names:
            item = desktop / name
            if item.exists():
                changed |= _settle_or_log(item, profile_dir(other_id) / name)

    if only_mine:
        # 2a. icons this desktop owns may wait in a parking folder
        for name in mine:
            for folder, home in ((park, desktop), (public_park, public)):
                item = folder / name
                if item.exists() and not (home / name).exists():
                    changed |= _move(item, home)
    else:
        # 2b. nothing is hidden - everything parked goes back where it came from
        for folder, home in ((park, desktop), (public_park, public)):
            if folder.is_dir():
                for item in list(folder.iterdir()):
                    target = home / item.name
                    if target.exists():
                        continue
                    changed |= _move(item, target)

    # 3. this desktop's own copies come onto the Desktop
    for name in mine:
        item = profile_dir(desktop_id) / name
        if not item.exists():
            continue
        if (desktop / name).exists() or (public / name).exists():
            continue
        changed |= _settle_or_log(item, desktop / name)

    # 4. "only my icons": hide everything that is not this desktop's own
    if only_mine:
        for item in list(desktop.iterdir()):
            if item.name in mine or item.name.lower() == "desktop.ini":
                continue
            changed |= _settle_or_log(item, park / item.name)
        if public.is_dir():
            for item in list(public.iterdir()):
                if item.name in mine or item.name.lower() == "desktop.ini":
                    continue
                changed |= _settle_or_log(item, public_park / item.name)

    # 5. a profile folder keeps only its own icons; strays go back to the desktop
    for other_id, names in ({} if only_mine else profiles).items():
        folder = profile_dir(other_id)
        if not folder.is_dir():
            continue
        wanted = set(names)
        for item in list(folder.iterdir()):
            if item.name in wanted:
                continue
            if (desktop / item.name).exists():
                changed |= _settle_or_log(item, duplicates_dir() / item.name)
            else:
                changed |= _settle_or_log(item, desktop / item.name)

    # This PC and the Recycle Bin are hidden only by the user's own choice (the
    # manager's right-click menu). Hiding them here as well fought with that
    # choice, and "hide the normal desktop icons" already hides everything.

    if changed:
        refresh_desktop()
        log(f"applied icon set for {desktop_id}")
    return changed


def home_desktop():
    """The first virtual desktop: where unsorted icons live by default."""
    snapshot = read_virtual_desktops()
    if not snapshot:
        return None
    return snapshot[0][0]


def adopt_unplaced(config):
    """An icon that is neither shared nor placed belongs to the first desktop."""
    if restore_in_progress():
        return False
    home = home_desktop()
    if not home:
        return False
    profiles = config.setdefault("profiles", {})
    owned = set(config.get("shared", []))
    for names in profiles.values():
        owned.update(names)
    for groups in config.get("groups", {}).values():
        for group in groups:
            owned.update(group.get("items", []))
    # an icon the user took off every desktop stays off: it waits in
    # profiles\_not_placed and is listed in "All icons"
    owned.update(config.get("unplaced", []))
    if home not in profiles:
        profiles[home] = []
    changed = False
    folder = PROFILES_DIR / "_not_placed"
    if folder.is_dir():
        for item in list(folder.iterdir()):
            if item.name in owned or item.name.lower() == "desktop.ini":
                continue
            profiles[home].append(item.name)
            owned.add(item.name)
            changed = True
            target = profile_dir(home) / item.name
            if not target.exists():
                settle(item, target)

    # everything new on the desktop belongs to the first desktop
    folder = desktop_dir()
    if folder.is_dir():
        for item in folder.iterdir():
            if item.name in owned or item.name.lower() == "desktop.ini":
                continue
            profiles[home].append(item.name)
            owned.add(item.name)
            changed = True

    # the shared "all users" desktop: it stays where Windows put it (other
    # users see that folder too), it is only written down so it can be managed
    public = public_desktop_dir()
    if public.is_dir():
        for item in public.iterdir():
            if item.name in owned or item.name.lower() == "desktop.ini":
                continue
            profiles[home].append(item.name)
            owned.add(item.name)
            changed = True
    return changed


def configure_new_desktops(config, guids=None):
    """Give a newly created virtual desktop an empty profile.

    Desktops the user already configured keep their values; only missing keys
    are filled.  A brand-new GUID gets no profile icons, no boxes, exclusive
    mode and hidden loose icons - so nothing is placed there until the user
    adds it themselves.
    """
    if guids is None:
        snapshot = read_virtual_desktops()
        guids = snapshot[0] if snapshot else []
    profiles = config.setdefault("profiles", {})
    groups = config.setdefault("groups", {})
    exclusive = config.setdefault("exclusive", {})
    hidden = config.get("hide_icons")
    if not isinstance(hidden, dict):
        hidden = {} if hidden is None else {"_all": bool(hidden)}
        config["hide_icons"] = hidden
    changed = False
    for desktop_id in guids or []:
        if desktop_id not in profiles:
            profiles[desktop_id] = []
            changed = True
        if desktop_id not in groups:
            groups[desktop_id] = []
            changed = True
        if desktop_id not in exclusive:
            exclusive[desktop_id] = True
            changed = True
        if desktop_id not in hidden:
            hidden[desktop_id] = True
            changed = True
    return changed


def hide_icons_for(config, desktop_id=None):
    """Effective 'hide loose icons' flag for a desktop (per-desktop, with a
    global fallback for legacy configs)."""
    raw = config.get("hide_icons", False)
    if isinstance(raw, bool):
        return bool(raw)
    if isinstance(raw, dict):
        if desktop_id is not None and desktop_id in raw:
            return bool(raw[desktop_id])
        if "_all" in raw:
            return bool(raw["_all"])
    return False


def restore_all(config):
    """Put every icon back on the desktop - used when the program closes."""
    desktop = desktop_dir()
    public = public_desktop_dir()
    changed = False
    for folder, home in ((parked_dir(), desktop), (public_parked_dir(), public)):
        if folder.is_dir():
            for item in list(folder.iterdir()):
                target = home / item.name
                if target.exists():
                    continue
                changed |= _move(item, target)
    # Orphaned profile folders (from desktops deleted in Windows) must be
    # restored too - not only the GUIDs still listed in config.
    skip = {"_shared", "_public", "_duplicates", "_not_placed"}
    if PROFILES_DIR.is_dir():
        for folder in PROFILES_DIR.iterdir():
            if not folder.is_dir() or folder.name in skip:
                continue
            for item in list(folder.iterdir()):
                target = desktop / item.name
                if target.exists() or (public / item.name).exists():
                    continue
                changed |= _move(item, target)
    hide_shell_icons(False)
    set_desktop_icons_hidden(False)
    if changed:
        refresh_desktop()
        log("restored every icon (program closed)")
    return changed

# --------------------------------------------------------------------------
# autostart
# --------------------------------------------------------------------------
RECYCLE_CLSID = "{645FF040-5081-101B-9F08-00AA002F954E}"
HIDE_ICONS_KEY = (r"Software\Microsoft\Windows\CurrentVersion\Explorer"
                  r"\HideDesktopIcons")


def recycle_bin_hidden():
    for sub in ("NewStartPanel", "ClassicStartMenu"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                HIDE_ICONS_KEY + "\\" + sub) as key:
                if winreg.QueryValueEx(key, RECYCLE_CLSID)[0]:
                    return True
        except OSError:
            continue
    return False


def set_recycle_bin_hidden(hidden):
    for sub in ("NewStartPanel", "ClassicStartMenu"):
        path = HIDE_ICONS_KEY + "\\" + sub
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path) as key:
                winreg.SetValueEx(key, RECYCLE_CLSID, 0, winreg.REG_DWORD,
                                  1 if hidden else 0)
        except OSError as exc:
            log(f"could not change the Recycle Bin icon: {exc}")
    try:
        _SHChangeNotify(0x08000000, 0, None, None)
    except Exception:
        pass


def _is_frozen():
    return bool(getattr(sys, "frozen", False))


async def _packaged_startup_action(action):
    """Run one StartupTask operation; returns the resulting state or None
    when this package declares no task with our id."""
    from winsdk.windows.applicationmodel import StartupTask, StartupTaskState
    tasks = await StartupTask.get_for_current_package_async()
    task = next((t for t in tasks if t.task_id == STARTUP_TASK_ID), None)
    if task is None:
        return None
    if action == "enable":
        if task.state in (StartupTaskState.ENABLED,
                          StartupTaskState.ENABLED_BY_POLICY):
            return task.state
        if task.state == StartupTaskState.DISABLED_BY_USER:
            return task.state
        return await task.request_enable_async()
    if action == "disable":
        task.disable()
        return task.state
    return task.state


def _packaged_startup(action):
    """Best-effort packaged startup-task operation (frozen builds only).

    Returns the StartupTaskState, or None when unavailable (source runs,
    portable builds without package identity, winsdk missing) so callers
    can fall back to the classic Run key behaviour.
    """
    if not _is_frozen():
        return None
    try:
        import asyncio
        return asyncio.run(asyncio.wait_for(
            _packaged_startup_action(action), timeout=15))
    except Exception as exc:
        log(f"packaged startup task {action} skipped: {exc!r}")
        return None


def ensure_packaged_startup_task():
    """First packaged run only: enable our startup task (no prompt spam).

    A user who later turns it off in Settings or Task Manager is never
    re-enabled behind their back: the marker file and the
    DISABLED_BY_USER state both stop this from running again.
    """
    if not _is_frozen() or STARTUP_TASK_MARKER.exists():
        return
    state = _packaged_startup("enable")
    try:
        STARTUP_TASK_MARKER.write_text("1", encoding="ascii")
    except OSError:
        pass
    if state is not None:
        log(f"packaged startup task state after first-run enable: {state!r}")


def trial_status(start_text, today=None):
    """Pure trial maths: (days_left, expired) for a stored start date.

    The trial day itself counts as day 1, so TRIAL_DAYS days of use are
    allowed.  An unreadable start date is treated as "just started".
    """
    today = today or datetime.date.today()
    try:
        start = datetime.date.fromisoformat(str(start_text)[:10])
    except ValueError:
        return TRIAL_DAYS, False
    days_left = TRIAL_DAYS - (today - start).days
    return max(days_left, 0), days_left <= 0


def ensure_trial_started(config, today=None, save=None):
    """Packaged builds only: stamp the first-run date once and report
    (days_left, expired).  Source builds always report (None, False)."""
    if not _is_frozen():
        return None, False
    today = today or datetime.date.today()
    start_text = config.get("trial_start") or ""
    if not start_text:
        config["trial_start"] = today.isoformat()
        if save is not None:
            try:
                save()
            except Exception as exc:
                log(f"trial start save skipped: {exc!r}")
        log("packaged trial started: " + config["trial_start"])
        start_text = config["trial_start"]
    days_left, expired = trial_status(start_text, today)
    if expired:
        log("packaged trial expired (started " + str(start_text) + ")")
    return days_left, expired


def store_url():
    if STORE_PRODUCT_ID:
        return "https://apps.microsoft.com/detail/" + STORE_PRODUCT_ID
    return ""


def autostart_enabled():
    if _is_frozen():
        state = _packaged_startup("state")
        if state is not None:
            # StartupTaskState: DISABLED=0, DISABLED_BY_USER=1,
            # ENABLED=2, DISABLED_BY_POLICY=3, ENABLED_BY_POLICY=4
            return int(state) in (2, 4)
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_VALUE)
        return True
    except OSError:
        return False


def _ps_q(value):
    """Quote a path for PowerShell without letting it expand anything."""
    return "'" + str(value).replace("'", "''") + "'"


def _sync_logon_task(enabled):
    """Start early at logon from a high-priority Task Scheduler task.

    The normal Run key stays as a fallback.  Hidden PowerShell is used only
    when the setting changes, never on every launch.
    """
    try:
        name = _ps_q(TASK_NAME)
        if enabled:
            if getattr(sys, "frozen", False):
                exe = Path(sys.executable).resolve()
                arg = "--autostart"
            else:
                exe = pythonw_path()
                arg = '"' + str(Path(__file__).resolve()) + '" --autostart'
            user = _ps_q(os.environ.get("USERDOMAIN", "")
                         + "\\" + os.environ.get("USERNAME", ""))
            cmd = (
                "$a=New-ScheduledTaskAction -Execute " + _ps_q(exe)
                + " -Argument '" + arg.replace("'", "''") + "';"
                + "$t=New-ScheduledTaskTrigger -AtLogOn -User $u;"
                + "$s=New-ScheduledTaskSettingsSet -Priority 1 "
                + "-AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
                + "-ExecutionTimeLimit 0;"
                + "Register-ScheduledTask -TaskName " + name
                + " -Action $a -Trigger $t -Settings $s -User $u "
                + "-RunLevel Limited -Force | Out-Null"
            )
            cmd = "$u=" + user + ";" + cmd
        else:
            cmd = ("Unregister-ScheduledTask -TaskName " + name
                   + " -Confirm:$false -ErrorAction SilentlyContinue")
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=0x08000000, timeout=25, check=False)
    except Exception as exc:
        log("logon task update failed: " + repr(exc))


def set_autostart(enabled):
    if _is_frozen():
        state = _packaged_startup("enable" if enabled else "disable")
        if state is not None:
            try:
                STARTUP_TASK_MARKER.write_text("1", encoding="ascii")
            except OSError:
                pass
            log(f"packaged startup task {'enable' if enabled else 'disable'}"
                f" -> {state!r}")
            return
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as key:
        if enabled:
            if getattr(sys, "frozen", False):
                # inside "Desktop Switch.exe" there is no .pyw to run - and
                # __file__ points into a temporary folder that disappears
                command = f'"{Path(sys.executable).resolve()}" --autostart'
            else:
                command = f'"{pythonw_path()}" "{Path(__file__).resolve()}" --autostart'
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, RUN_VALUE)
            except FileNotFoundError:
                pass
    _sync_logon_task(enabled)


def only_one_instance():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    mutex = kernel32.CreateMutexW(None, False, "Local\\DesktopSwitchApp")
    return ctypes.get_last_error() != 183, mutex


# --------------------------------------------------------------------------
# crash safety: a tiny hidden guardian plus markers on disk
# --------------------------------------------------------------------------
def pid_alive(pid):
    """True while a Windows process with this id is still running."""
    k32 = None
    handle = None
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = ctypes.c_void_p
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        handle = k32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED_INFO
        if not handle:
            return False
        code = wintypes.DWORD()
        k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p,
                                           ctypes.POINTER(wintypes.DWORD)]
        k32.GetExitCodeProcess(handle, ctypes.byref(code))
        return code.value == 259  # STILL_ACTIVE
    except Exception:
        return False
    finally:
        if handle and k32 is not None:
            try:
                k32.CloseHandle(handle)
            except Exception:
                pass


def restore_in_progress():
    """True while the hidden watchdog is moving icons back to the desktop."""
    try:
        raw = RESTORE_IN_PROGRESS_FILE.read_text(encoding="ascii").strip()
    except OSError:
        return False
    if not raw:
        return True
    try:
        return pid_alive(int(raw))
    except (TypeError, ValueError):
        return True


def start_watchdog():
    """Launch the watchdog hidden; it restores icons if this process dies."""
    if getattr(sys, "frozen", False):
        # Packaged build: watchdog ships as a sibling exe next to the app.
        target = EXE_DIR / "watchdog.exe"
        if not target.is_file():
            return
        argv = [str(target), str(os.getpid())]
    else:
        script = EXE_DIR / "watchdog.py"
        if not script.is_file():
            return
        argv = [sys.executable, str(script), str(os.getpid())]
    try:
        flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | NEW_PROCESS_GROUP
        subprocess.Popen(
            argv,
            cwd=str(APP_DIR), creationflags=flags,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, close_fds=True)
        log("watchdog started for pid " + str(os.getpid()))
    except Exception as exc:
        log("could not start watchdog: " + repr(exc))


def mark_session_start():
    """Write the new session marker and arm the guardian for this run."""
    try:
        # The clean-exit marker belongs to the previous run only.  The
        # recovery marker is consumed by App.recover_crashed_icons() instead,
        # so it must survive until the UI has re-placed the icons.
        if CLEAN_EXIT_FILE.exists():
            CLEAN_EXIT_FILE.unlink()
        SESSION_FILE.write_text(str(os.getpid()), encoding="ascii")
    except Exception as exc:
        log("could not mark session: " + repr(exc))
    start_watchdog()


def mark_clean_exit():
    """Tell the guardian that the tray's Exit already restored everything."""
    try:
        CLEAN_EXIT_FILE.write_text(str(os.getpid()), encoding="ascii")
    except Exception:
        pass


def restore_crashed(config=None):
    """Emergency restore after an unclean exit - includes all box contents.

    restore_all() deliberately leaves the box folders alone so that closing the
    program keeps the arrangement.  After a crash there is no arrangement to
    keep: every parked icon has to go back to the desktop, boxes included.
    """
    if config is None:
        try:
            config = load_config()
        except Exception:
            config = {}
    changed = False
    # Write the in-progress marker before the first move: a new instance must
    # not adopt icons that the watchdog has only just put back on the desktop.
    try:
        RESTORE_IN_PROGRESS_FILE.write_text(str(os.getpid()), encoding="ascii")
    except Exception:
        pass
    try:
        try:
            changed |= bool(restore_all(config))
        except Exception as exc:
            log("restore_all during crash recovery failed: " + repr(exc))
        desktop = desktop_dir()
        public = public_desktop_dir()
        groups_dir = APP_DIR / "groups"
        if groups_dir.is_dir():
            for folder in groups_dir.iterdir():
                if not folder.is_dir():
                    continue
                for item in list(folder.iterdir()):
                    try:
                        if (desktop / item.name).exists() or (public / item.name).exists():
                            continue
                        changed |= bool(_move(item, desktop / item.name))
                    except Exception as exc:
                        log("could not restore box icon " + item.name + ": " + repr(exc))
    finally:
        try:
            RESTORE_IN_PROGRESS_FILE.unlink()
        except OSError:
            pass
    try:
        RECOVERED_FILE.write_text(time.strftime("%Y-%m-%d %H:%M:%S"),
                                  encoding="ascii")
    except Exception:
        pass
    if changed:
        try:
            refresh_desktop()
        except Exception:
            pass
    log("crash recovery: every icon returned to the desktop")
    return changed


# --------------------------------------------------------------------------
# background watcher
# --------------------------------------------------------------------------
class Watcher(threading.Thread):
    def __init__(self, app):
        super().__init__(daemon=True)
        self.app = app
        self.running = True

    def run(self):
        last_id = None
        while self.running:
            try:
                snapshot = read_virtual_desktops()
                if snapshot:
                    guids, index = snapshot
                    desktop_id = guids[index]
                    if desktop_id != last_id:
                        last_id = desktop_id
                        self.app.events.put(("desktop", (guids, index, desktop_id)))
            except Exception as exc:
                log("watcher loop failed: " + repr(exc))
                time.sleep(POLL_SECONDS)
                continue
            time.sleep(POLL_SECONDS)


# --------------------------------------------------------------------------
# tray icon (no taskbar window) - loop independent, Qt handles the retry
# --------------------------------------------------------------------------
WM_APP = 0x8000
WM_TRAY = WM_APP + 1
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 0x1, 0x2, 0x4, 0x10
WM_LBUTTONUP, WM_LBUTTONDBLCLK, WM_RBUTTONUP = 0x0202, 0x0203, 0x0205

WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
                             wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND),
                ("uID", wintypes.UINT), ("uFlags", wintypes.UINT),
                ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON),
                ("szTip", wintypes.WCHAR * 128), ("dwState", wintypes.DWORD),
                ("dwStateMask", wintypes.DWORD), ("szInfo", wintypes.WCHAR * 256),
                ("uVersion", wintypes.UINT), ("szInfoTitle", wintypes.WCHAR * 64),
                ("dwInfoFlags", wintypes.DWORD), ("guidItem", ctypes.c_byte * 16),
                ("hBalloonIcon", wintypes.HICON)]


class Tray:
    """The little icon next to the clock; the program has no window of its own.

    Events are appended to ``pending``; the Qt loop drains them.  No Tk, no
    timer of its own except a QTimer retry - one event loop owns everything.
    """

    def __init__(self, app):
        self.app = app
        self.pending = []
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
        self.kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        self.shell32.ExtractIconW.restype = wintypes.HICON
        self.shell32.ExtractIconW.argtypes = [wintypes.HINSTANCE,
                                             wintypes.LPCWSTR, ctypes.c_int]
        self.shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD,
                                                   ctypes.POINTER(NOTIFYICONDATAW)]
        self.user32.LoadIconW.restype = wintypes.HICON
        self.user32.LoadIconW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR]
        # Load the custom 16px tray frame straight from the .ico file.
        self.user32.LoadImageW.restype = wintypes.HICON
        self.user32.LoadImageW.argtypes = [
            wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
            ctypes.c_int, ctypes.c_int, wintypes.UINT]
        self.user32.DestroyIcon.argtypes = [wintypes.HICON]
        self.user32.CreateWindowExW.restype = wintypes.HWND
        self.user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
        self.user32.DefWindowProcW.restype = ctypes.c_ssize_t
        self.user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT,
                                               wintypes.WPARAM, wintypes.LPARAM]
        self.user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
        self._wndproc = WNDPROC(self._handle)
        instance = self.kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = instance
        wc.lpszClassName = "DesktopSwitchTrayWindow"
        if not self.user32.RegisterClassW(ctypes.byref(wc)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.hwnd = self.user32.CreateWindowExW(0, "DesktopSwitchTrayWindow", "",
                                                0, 0, 0, 0, 0, None, None, instance, None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        # 1 = IMAGE_ICON, 0x10 = LR_LOADFROMFILE.  Ask for the 16px frame so
        # the tray icon is crisp instead of a shrunken 256px image.
        self._icon_owned = False
        self.icon = None
        if APP_ICON.is_file():
            self.icon = self.user32.LoadImageW(None, str(APP_ICON), 1, 16, 16, 0x10)
            self._icon_owned = bool(self.icon)
            if self.icon:
                log("tray icon loaded from " + str(APP_ICON))
        if not self.icon:
            self.icon = self.shell32.ExtractIconW(instance, "shell32.dll", 3)
        if not self.icon:
            self.icon = self.user32.LoadIconW(None, 32512)
        data = NOTIFYICONDATAW()
        data.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        data.hWnd = self.hwnd
        data.uID = 1
        data.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        data.uCallbackMessage = WM_TRAY
        data.hIcon = self.icon
        data.szTip = "Desktop Switch - different icons per virtual desktop"
        self.taskbar_created = self.user32.RegisterWindowMessageW("TaskbarCreated")
        self.data = data
        self._tries = 0
        self._stopped = False
        self._retry_timer = None
        if not self.shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(data)):
            log("the tray icon could not be added; retrying")
            self._retry_icon()

    def refresh_icon(self):
        """Re-add the tray icon from the Qt loop, never from the WNDPROC."""
        if self._stopped:
            return False
        try:
            ok = bool(self.shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self.data)))
        except Exception:
            ok = False
        if not ok:
            log("tray icon could not be re-added after taskbar restart")
            self._tries = 0
            self._retry_icon()
        return ok

    def show_balloon(self, title, text):
        """Show a transient tray notification; False when it was not sent.

        Uses a copy of the icon data with NIF_INFO, so the stored icon data
        (tip, flags, callback) is never disturbed by the balloon text.
        """
        if self._stopped:
            return False
        try:
            data = NOTIFYICONDATAW()
            data.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            data.hWnd = self.hwnd
            data.uID = 1
            data.uFlags = self.data.uFlags | NIF_INFO
            data.uCallbackMessage = self.data.uCallbackMessage
            data.hIcon = self.data.hIcon
            data.szTip = self.data.szTip
            data.szInfo = str(text)[:255]
            data.szInfoTitle = str(title)[:63]
            data.dwInfoFlags = 0
            return bool(self.shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(data)))
        except Exception as exc:
            log("tray balloon failed: " + repr(exc))
            return False

    def _retry_icon(self):
        """Explorer may not be ready yet when we start early at logon."""
        if self._stopped:
            return
        self._tries += 1
        if self._tries > 15:
            return
        try:
            if self.shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self.data)):
                log("tray icon added after " + str(self._tries) + " retry")
                return
        except Exception:
            pass
        try:
            from PyQt6.QtCore import QTimer
            timer = QTimer()
            timer.setSingleShot(True)
            timer.timeout.connect(self._retry_timeout)
            self._retry_timer = timer
            timer.start(2000)
        except Exception:
            pass

    def _retry_timeout(self):
        if self._stopped:
            return
        self._retry_timer = None
        self._retry_icon()

    def _handle(self, hwnd, message, wparam, lparam):
        if message == getattr(self, "taskbar_created", 0):
            # Shell_NotifyIconW is a COM call: doing it inside WNDPROC can
            # re-enter Qt's nested menu loop (0x8001010d).  Defer to pump().
            self.pending.append("taskbar_created")
            return 0
        if message == WM_TRAY:
            event = int(lparam) & 0xFFFF
            if event in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                self.pending.append("show")
            elif event == WM_RBUTTONUP:
                self.pending.append("menu")
            return 0
        return self.user32.DefWindowProcW(hwnd, message, wparam, lparam)

    def remove(self):
        self._stopped = True
        timer = getattr(self, "_retry_timer", None)
        if timer is not None:
            try:
                timer.stop()
            except Exception:
                pass
            self._retry_timer = None
        try:
            self.shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self.data))
        except Exception:
            pass
        if getattr(self, "_icon_owned", False) and self.icon:
            try:
                self.user32.DestroyIcon(self.icon)
            except Exception:
                pass
            self._icon_owned = False


def report_crash(exc_type, exc, tb):
    try:
        import traceback
        log("CRASH: " + "".join(traceback.format_exception(exc_type, exc, tb)).replace(chr(10), " | "))
    except Exception:
        pass


def enable_crash_dumps():
    """Collect a full dump of pythonw.exe when Qt dies without a Python trace."""
    folder = str(APP_DIR / "crash_dumps")
    try:
        Path(folder).mkdir(parents=True, exist_ok=True)
    except Exception:
        return
    locations = [
        (winreg.HKEY_LOCAL_MACHINE,
         r"SOFTWARE\Microsoft\Windows\Windows Error Reporting\LocalDumps\pythonw.exe"),
        (winreg.HKEY_CURRENT_USER,
         r"SOFTWARE\Microsoft\Windows\Windows Error Reporting\LocalDumps\pythonw.exe"),
    ]
    for root_key, path in locations:
        try:
            with winreg.CreateKeyEx(root_key, path, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, "DumpFolder", 0, winreg.REG_SZ, folder)
                winreg.SetValueEx(key, "DumpCount", 0, winreg.REG_DWORD, 5)
                winreg.SetValueEx(key, "DumpType", 0, winreg.REG_DWORD, 2)  # full dump
            log("crash dumps enabled: " + path)
            return
        except Exception:
            continue


# --- shell icon helpers (moved out of manager.py so Qt never imports a Tk module) ---
SHELL_GUIDS = {
    "::computer": "{20D04FE0-3AEA-1069-A2D8-08002B30309D}",
    "::recycle":  "{645FF040-5081-101B-9F08-00AA002F954E}",
    "::network":  "{F02C1A0D-BE21-4350-88B0-7367FC96EF3C}",
    "::control":  "{26EE0668-A00A-44D7-9371-BEB064C98683}",
}
HIDE_KEY = r"Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\HideDesktopIcons"


def shell_visible(name):
    """Is this Windows icon currently shown on the desktop?"""
    guid = SHELL_GUIDS.get(name)
    if not guid:
        return True
    import winreg
    for sub in ("NewStartPanel", "ClassicStartMenu"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, HIDE_KEY + "\\" + sub) as key:
                if winreg.QueryValueEx(key, guid)[0]:
                    return False
        except OSError:
            continue
    return True


def set_shell_visible(name, visible):
    guid = SHELL_GUIDS.get(name)
    if not guid:
        return
    import ctypes
    import winreg
    for sub in ("NewStartPanel", "ClassicStartMenu"):
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,
                                    HIDE_KEY + "\\" + sub, 0,
                                    winreg.KEY_ALL_ACCESS) as key:
                winreg.SetValueEx(key, guid, 0, winreg.REG_DWORD, 0 if visible else 1)
        except OSError:
            continue
    try:
        _SHChangeNotify(0x08000000, 0x1000, None, None)
    except Exception:
        pass
