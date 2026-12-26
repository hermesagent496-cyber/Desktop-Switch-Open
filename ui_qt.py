#!/usr/bin/env pythonw
# -*- coding: utf-8 -*-
"""Desktop Switch - Qt user interface.

ONE QApplication, ONE event loop.  ``core.py`` holds the pure logic and
``desktop_groups.py`` holds the desktop boxes.  There is no Tkinter left, so
there are no bridges (`processEvents`, `sendPostedEvents`, `after`, queues
between two toolkits) and no ghost windows from orphaned widgets.
"""
import ctypes
import ctypes.wintypes as wintypes
import hashlib
import json
import os
import queue
import shutil
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
import uuid
import webbrowser
from pathlib import Path

from PyQt6.QtCore import (Qt, QMimeData, QObject, QPoint, QSize, QThread,
                          QTimer, pyqtSignal)
from PyQt6.QtGui import (QAction, QColor, QCursor, QDoubleValidator, QDrag, QFont,
                         QFontMetrics, QIcon, QIntValidator, QKeySequence,
                         QMouseEvent, QPainter, QPixmap)
from PyQt6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox,
                             QFileDialog, QFrame,
                             QGraphicsDropShadowEffect, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                             QComboBox, QLineEdit, QListWidget, QMainWindow, QMenu,
                             QMessageBox, QPushButton, QScrollArea, QSlider,
                             QStackedWidget, QTextBrowser, QTextEdit, QToolButton, QVBoxLayout,
                             QWidget, QSizePolicy)

import core
import deskclick
import desktop_groups
import i18n
import shellicons
import shellmenu
from i18n import current_language, set_language, tr
try:
    import wallpaper
except Exception:  # optional module while v5.17 is being assembled
    wallpaper = None
from core import (APP_NAME, APP_VERSION, COPYRIGHT, MAIL_TO, INFO_TEXT, APP_DIR,
                  APP_ICON,
                  PROFILES_DIR, SHARED_TAB, INFO_TAB, log, desktop_dir,
                  public_desktop_dir, refresh_desktop, set_desktop_icons_hidden,
                  read_virtual_desktops, read_virtual_desktop_names,
                  load_config, save_config, config_from_file, repair_box_items,
                  profile_dir, parked_dir, start_menu_dir, duplicates_dir,
                  unique_path as _unique, settle, _move, sync_icons, adopt_unplaced, configure_new_desktops,
                  restore_all, recycle_bin_hidden, set_recycle_bin_hidden,
                  autostart_enabled, set_autostart, only_one_instance, Watcher, Tray,
                  report_crash, enable_crash_dumps, shell_visible, set_shell_visible,
                  hide_icons_for)

# ---------------------------------------------------------------------------
# constants that used to live in manager.py
# ---------------------------------------------------------------------------
ICON = 40
ICON_CACHE_DIR = APP_DIR / "icon_cache"
TILE_W = 92
SHARED = "shared"
PARKED = "parked"
SPECIALS = {"::computer": "This PC", "::recycle": "Recycle Bin",
            "::network": "Network", "::control": "Control Panel"}
SPECIAL_NAMES = ["::computer", "::recycle", "::network", "::control"]
SHELL_TARGETS = getattr(shellicons, "SHELL_TARGETS", {}) or {}
WALLPAPER_STYLES = (("fill", "Fill"), ("fit", "Fit"), ("stretch", "Stretch"),
                    ("tile", "Tile"), ("center", "Center"))
WALLPAPER_IMAGE_FILTER = "Images (*.jpg *.jpeg *.png *.bmp)"
MAIL_CATEGORIES = ("Πρόβλημα / σφάλμα", "Πρόταση βελτίωσης", "Ερώτηση", "Άλλο")
# The mail form is sent from inside the app through a free form-to-email
# endpoint bound to the author's mailbox (no mail program, no credentials
# in the app).  The first submission triggers one activation email there.
MAIL_FORM_ENDPOINT = "https://formsubmit.co/ajax/" + MAIL_TO


def label_of(name):
    if str(name).startswith("::"):
        return SPECIALS.get(name, name)
    return Path(name).stem


def color_of(value):
    """QColor does not understand Qt's own 'rgba(r,g,b,a)' stylesheet strings."""
    value = str(value)
    if value.startswith("rgba("):
        parts = value[5:-1].split(",")
        try:
            return QColor(int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3]))
        except Exception:
            return QColor("#000000")
    return QColor(value)


# ---------------------------------------------------------------------------
# Qt versions of the Tk dialog calls the old code used
# ---------------------------------------------------------------------------
def _parent(widget=None):
    return widget if widget is not None else QApplication.activeWindow()


def askyesno(title, message, parent=None):
    answer = QMessageBox.question(_parent(parent), title, message,
                                  QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    return answer == QMessageBox.StandardButton.Yes


def showinfo(title, message, parent=None):
    QMessageBox.information(_parent(parent), title, message)


def showerror(title, message, parent=None):
    QMessageBox.critical(_parent(parent), title, message)


def showwarning(title, message, parent=None):
    QMessageBox.warning(_parent(parent), title, message)


def askstring(title, prompt, initialvalue="", parent=None):
    text, ok = QInputDialog.getText(_parent(parent), title, prompt,
                                    QLineEdit.EchoMode.Normal, str(initialvalue or ""))
    return text if ok else None


def askcolor(color=None, title="", parent=None):
    initial = QColor(color) if color and QColor(color).isValid() else QColor("#ff8c1a")
    chosen = QColorDialog.getColor(initial, _parent(parent), title)
    if not chosen.isValid():
        return None, None
    return (chosen.red(), chosen.green(), chosen.blue()), chosen.name()


def _file_filter(specs):
    parts = []
    for label, pattern in specs:
        parts.append(f"{label} ({pattern})")
    return ";;".join(parts)


def askopenfilenames(title="", initialdir=None, filetypes=None, parent=None):
    names, _ = QFileDialog.getOpenFileNames(
        _parent(parent), title, str(initialdir or ""), _file_filter(filetypes or []))
    return list(names)


def askopenfilename(title="", initialdir=None, filetypes=None, parent=None):
    name, _ = QFileDialog.getOpenFileName(
        _parent(parent), title, str(initialdir or ""), _file_filter(filetypes or []))
    return name


def asksaveasfilename(title="", defaultextension=None, initialfile=None,
                     filetypes=None, parent=None):
    directory = str(Path(initialfile).parent) if initialfile else str(APP_DIR)
    name, _ = QFileDialog.getSaveFileName(
        _parent(parent), title, str(Path(directory) / (Path(initialfile).name if initialfile else "")),
        _file_filter(filetypes or []))
    if name and defaultextension and not Path(name).suffix:
        name += defaultextension
    return name


from PyQt6.QtWidgets import QColorDialog  # noqa: E402  (used by askcolor)


class _BoolVar:
    """Minimal get/set stand-in for the old tk.BooleanVar."""

    def __init__(self, value=False):
        self._value = bool(value)

    def get(self):
        return self._value

    def set(self, value):
        self._value = bool(value)


# ---------------------------------------------------------------------------
# tiles in the three-column manager
# ---------------------------------------------------------------------------
class Tile(QFrame):
    """One icon tile.  Uses Qt's own drag machinery, so Qt cleans up the drag
    image itself - no hand-made top-level ghost window can be orphaned."""

    def __init__(self, manager, name, path, tag, kind, index, columns):
        super().__init__()
        self.manager = manager
        self.name = name
        self.path = path
        self.kind = kind
        self.tag_text = tag
        self._press = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setStyleSheet("background: transparent;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(3, 4, 3, 4)
        layout.setSpacing(1)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        icon_wrap = QWidget()
        icon_wrap.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        icon_layout = QVBoxLayout(icon_wrap)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        pixmap = manager.photo(name, path)
        if pixmap is not None:
            pic = QLabel()
            pic.setPixmap(pixmap)
            pic.setFixedSize(ICON, ICON)
            pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon_layout.addWidget(pic)
        else:
            pic = QLabel(label_of(name)[:2].upper())
            pic.setFixedSize(ICON, ICON)
            pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pic.setStyleSheet("background: #232a3d; color: #f4f7ff; border-radius: 12px; font-weight: 700; font-size: 16px;")
            icon_layout.addWidget(pic)
        p = manager.p
        layout.addWidget(icon_wrap, alignment=Qt.AlignmentFlag.AlignHCenter)
        if tag:
            badge = QLabel(tag)
            badge.setToolTip(tag)
            badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            badge.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            badge.setMaximumWidth(TILE_W - 8)
            badge.setText(QFontMetrics(badge.font()).elidedText(
                tag, Qt.TextElideMode.ElideRight, TILE_W - 12))
            emphasis = kind in ("duplicate", "loose")
            badge.setStyleSheet(
                f"background: {manager.badge_bg(kind)}; color: {manager.badge_ink(kind)}; "
                f"font-size: {'9px' if emphasis else '8px'}; "
                f"font-weight: {800 if emphasis else 600}; padding: 1px 4px; "
                "border-radius: 4px; border: 1px solid "
                f"{p['line'] if emphasis else 'transparent'};")
            layout.addWidget(badge, alignment=Qt.AlignmentFlag.AlignHCenter)

        caption = label_of(name)
        if len(caption) > 24:
            caption = caption[:23] + "…"
        text = QLabel(caption)
        text.setWordWrap(True)
        text.setFixedWidth(TILE_W - 6)
        text.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        text.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        text.setStyleSheet(
            f"color: {p.get('tile_ink', p['dim'])}; font-size: 11px; background: transparent;")
        layout.addWidget(text, alignment=Qt.AlignmentFlag.AlignHCenter)

        self.setToolTip(str(path) if path else label_of(name))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._press is not None:
            delta = event.position().toPoint() - self._press
            if delta.manhattanLength() >= 8:
                self._press = None
                self.manager.drag_name = str(self.name)
                drag = QDrag(self)
                mime = QMimeData()
                mime.setText(str(self.name))
                drag.setMimeData(mime)
                drag.exec(Qt.DropAction.MoveAction)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._press = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        self.manager.open_icon(self.name, self.path)
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event):
        self.manager.icon_menu(self.name, self.path, event.globalPos())


class DropGrid(QWidget):
    """The right-hand grid accepts tiles dragged from the left-hand grid."""

    dropped = pyqtSignal(str)

    def __init__(self, manager):
        super().__init__()
        self.manager = manager
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        if event.mimeData().hasText():
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if event.mimeData().hasText():
            event.acceptProposedAction()

    def dropEvent(self, event):
        name = self.manager.drag_name or event.mimeData().text()
        if name:
            self.dropped.emit(name)
        event.acceptProposedAction()

    def paintEvent(self, event):
        app = self.manager.app
        palette = app.PALETTES.get(getattr(app, "theme", "light"), app.PALETTES["light"])
        painter = QPainter(self)
        painter.fillRect(self.rect(), color_of(palette["glass2"]))
        painter.end()
        super().paintEvent(event)


# ---------------------------------------------------------------------------
# shell icon disk cache - asking Explorer for every icon at every launch is
# the slowest part of startup.  The key includes the file's mtime, so a changed
# shortcut gets a fresh icon without a manual cache clear.
# ---------------------------------------------------------------------------
def _photo_cache_file(name, stamp):
    raw = (str(name) + "|" + str(ICON) + "|" + str(stamp)).encode("utf-8", "replace")
    return ICON_CACHE_DIR / (hashlib.sha256(raw).hexdigest() + ".png")


def _load_cached_picture(path):
    try:
        from PIL import Image
        with Image.open(path) as image:
            return image.convert("RGBA")
    except Exception:
        return None


def _save_cached_picture(path, picture):
    temp = path.with_suffix(".tmp")
    try:
        ICON_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        picture.save(temp, format="PNG")
        os.replace(temp, path)
    except Exception:
        try:
            temp.unlink()
        except OSError:
            pass


# ---------------------------------------------------------------------------
# three-column manager (port of manager.py)
# ---------------------------------------------------------------------------
class Manager:
    def __init__(self, app, parent):
        self.app = app
        self.selected = app.current_id or SHARED
        self.search = ""
        self.unplaced_only = False
        self.multi_only = False
        self.box_filter = None
        self.photos = {}
        self.drag_name = None
        self.build(parent)
        self.refresh()

    @property
    def p(self):
        return self.app.PALETTES.get(getattr(self.app, "theme", "dark"),
                                     self.app.PALETTES["dark"])

    # -- construction ------------------------------------------------------
    def build(self, parent):
        self.holder = QWidget()
        layout = QHBoxLayout(self.holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        parent.layout().addWidget(self.holder, 1)
        layout.setStretch(0, 56)
        layout.setStretch(1, 44)

        self.left = self.card(tr("Όλα τα εικονίδια"), tr("Κάθε συντόμευση σε αυτόν τον υπολογιστή"))
        self.right = self.card(tr("Επιφάνεια"), tr("Εικονίδια στην επιφάνεια που επεξεργάζεσαι"))
        layout.addWidget(self.left["card"])
        layout.addWidget(self.right["card"])

        # left: search / filters / pool
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 2, 0, 4)
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("searchField")
        self.search_edit.setPlaceholderText(tr("Αναζήτηση εικονιδίων…"))
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self.on_search)
        bar.addWidget(self.search_edit, 1)
        self.left["body"].layout().addLayout(bar)

        self.unplaced_check = QCheckBox(tr("Μόνο μη τοποθετημένα"))
        self.unplaced_check.setObjectName("filterCheck")
        self.unplaced_check.setToolTip(
            tr("Δείξε μόνο εικονίδια που δεν έχουν τοποθετηθεί σε επιφάνεια, στα Κοινόχρηστα ή σε κουτί"))
        self.unplaced_check.toggled.connect(self.on_unplaced_toggle)
        self.left["body"].layout().addWidget(self.unplaced_check)

        self.multi_check = QCheckBox(tr("Σε πολλαπλές επιφάνειες"))
        self.multi_check.setObjectName("filterCheck")
        self.multi_check.setToolTip(
            tr("Δείξε μόνο εικονίδια που υπάρχουν σε δύο ή περισσότερες επιφάνειες (τα Κοινόχρηστα δεν μετρούν)"))
        self.multi_check.toggled.connect(self.on_multi_toggle)
        self.left["body"].layout().addWidget(self.multi_check)

        self.left_area, self.left_grid, self.left_layout = self.area()
        self.left["body"].layout().addWidget(self.left_area, 1)

        # right: chips, grid, boxes strip
        self.chips = QWidget()
        self.chips_layout = QHBoxLayout(self.chips)
        self.chips_layout.setContentsMargins(0, 0, 0, 6)
        self.chips_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.right["body"].layout().addWidget(self.chips)

        self.boxes_row = QWidget()
        self.boxes_layout = QHBoxLayout(self.boxes_row)
        self.boxes_layout.setContentsMargins(0, 6, 0, 0)
        self.boxes_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.right_area, self.right_grid, self.right_layout = self.area()
        self.right["body"].layout().addWidget(self.right_area, 1)
        self.right["body"].layout().addWidget(self.boxes_row)
        self.right_grid.dropped.connect(self.on_dropped)

    def card(self, title, subtitle):
        p = self.p
        outer = QFrame()
        outer.setObjectName("panel")
        lay = QVBoxLayout(outer)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)
        head = QHBoxLayout()
        title_label = QLabel(title)
        title_label.setObjectName("cardTitle")
        head.addWidget(title_label)
        count = QLabel("")
        count.setObjectName("dimText")
        head.addWidget(count)
        head.addStretch(1)
        lay.addLayout(head)
        sub = QLabel(subtitle)
        sub.setObjectName("dimText")
        sub.setWordWrap(True)
        lay.addWidget(sub)
        body = QWidget()
        body.setLayout(QVBoxLayout())
        body.layout().setContentsMargins(0, 4, 0, 0)
        lay.addWidget(body, 1)
        return {"card": outer, "body": body, "count": count, "title": title_label}

    def area(self):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.StyledPanel)
        grid = DropGrid(self)
        grid.setObjectName("iconGrid")
        lay = QGridLayout(grid)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setHorizontalSpacing(3)
        lay.setVerticalSpacing(4)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        area.setWidget(grid)
        return area, grid, lay

    def columns(self, area):
        width = area.viewport().width()
        if width < 40:
            return 2
        return max(2, (width - 18) // TILE_W)

    # -- inventory (kept identical to manager.py) -------------------------
    def disk_signature(self):
        folders = [desktop_dir(), public_desktop_dir(),
                   PROFILES_DIR / "_not_placed", APP_DIR / "groups"]
        for root in (PROFILES_DIR, APP_DIR / "groups"):
            try:
                folders.extend(sorted(p for p in root.iterdir() if p.is_dir()))
            except OSError:
                continue
        parts = []
        for folder in folders:
            try:
                parts.append((str(folder), folder.stat().st_mtime_ns))
            except OSError:
                parts.append((str(folder), 0))
        return tuple(parts)

    def inventory(self):
        signature = self.disk_signature()
        if signature == getattr(self, "_inv_signature", None):
            return self._inv_cache
        config = self.app.config
        found = {}
        desktop = desktop_dir()
        shared = set(config.get("shared", []))
        profiles = config.get("profiles", {})
        for desktop_id, names in profiles.items():
            folder = PROFILES_DIR / desktop_id
            if not folder.is_dir():
                continue
            for item in folder.iterdir():
                found[item.name] = ("desktop", item, desktop_id)
        if desktop.is_dir():
            for item in desktop.iterdir():
                if item.name in found:
                    continue
                if item.name in shared:
                    found[item.name] = ("shared", item, None)
                else:
                    found[item.name] = ("loose", item, None)
        for desktop_id, names in profiles.items():
            for name in names:
                if name in found:
                    found[name] = ("desktop", found[name][1], desktop_id)
                else:
                    found[name] = ("desktop", None, desktop_id)
        for name in shared:
            if name in found:
                found[name] = ("shared", found[name][1], None)
        saved = parked_dir()
        if saved.is_dir():
            for item in saved.iterdir():
                found[item.name] = ("parked", item, None)
        dupes = PROFILES_DIR / "_duplicates"
        if dupes.is_dir():
            for item in dupes.iterdir():
                if item.is_file():
                    found[item.name] = ("duplicate", item, None)
        for groups in config.get("groups", {}).values():
            for group in groups:
                folder = APP_DIR / "groups" / group["id"]
                for name in group.get("items", []):
                    if str(name).startswith("::"):
                        found.setdefault(name, ("box", None, group["id"]))
                    elif (folder / name).exists():
                        found[name] = ("box", folder / name, group["id"])
        public = public_desktop_dir()
        if public.is_dir():
            for item in public.iterdir():
                if item.name == "desktop.ini":
                    continue
                if item.name in found:
                    kind, path, owner = found[item.name]
                    if path is None:
                        found[item.name] = (kind, item, owner)
                    continue
                found[item.name] = ("public", item, None)
        for name in SPECIAL_NAMES:
            found.setdefault(name, ("shell", None, None))
        self.prune_missing(config, found)
        self._inv_cache = found
        self._inv_signature = signature
        return found

    def prune_missing(self, config, found):
        removed = []
        for desktop_id, names in config.get("profiles", {}).items():
            folder = PROFILES_DIR / desktop_id
            if not folder.is_dir():
                # The folder can disappear temporarily (Explorer/virtual
                # desktop reshuffle).  Keep its names instead of losing them.
                continue
            keep = []
            for name in names:
                kind, path, _owner = found.get(name, ("missing", None, None))
                if path is None and not str(name).startswith("::"):
                    removed.append(name)
                    continue
                keep.append(name)
            config["profiles"][desktop_id] = keep
        if config.get("shared"):
            keep = []
            for name in config["shared"]:
                kind, path, _owner = found.get(name, ("missing", None, None))
                if path is None and not str(name).startswith("::"):
                    removed.append(name)
                    continue
                keep.append(name)
            config["shared"] = keep
        for groups in config.get("groups", {}).values():
            for group in groups or []:
                folder = APP_DIR / "groups" / str(group.get("id"))
                if not folder.is_dir():
                    continue
                keep = []
                for name in group.get("items", []):
                    if str(name).startswith("::"):
                        keep.append(name)
                    elif (folder / name).exists():
                        keep.append(name)
                    else:
                        removed.append(name)
                group["items"] = keep
        if removed:
            log("dropped missing icons: " + ", ".join(sorted(set(removed))))
            save_config(config)

    def place_entries(self, inventory):
        """Icons shown on the right, with the reason each one is there."""
        entries = {}
        if self.selected == SHARED:
            for name in sorted(inventory, key=str.lower):
                if inventory[name][0] == "shared":
                    entries[name] = ("S", "shared")
            return list(entries.items())

        config = self.app.config
        for name in config.get("profiles", {}).get(self.selected, []):
            entries[name] = ("D" + str(self.app.guids.index(self.selected) + 1)
                             if self.selected in self.app.guids else "D?", "desktop")
        for group in config.get("groups", {}).get(self.selected, []):
            for name in group.get("items", []):
                entries[name] = ("BOX: " + str(group.get("name", "box")), "box")
        home = self.home()
        if self.selected == home or self.selected == self.app.current_id:
            for name, (kind, _path, _owner) in inventory.items():
                if kind == "loose":
                    entries.setdefault(name, ("LOOSE", "loose"))
            for name in config.get("unplaced", []):
                if name in inventory and name not in entries:
                    entries[name] = ("LOOSE", "loose")
        if self.box_filter:
            groups = config.get("groups", {}).get(self.selected, [])
            group = next((g for g in groups if g.get("id") == self.box_filter), None)
            if group is not None:
                allowed = set(group.get("items", []))
                entries = {name: entry for name, entry in entries.items() if name in allowed}
        return list(entries.items())

    def place_names(self, inventory):
        return [name for name, _entry in self.place_entries(inventory)]

    def pool(self, inventory):
        names = sorted(inventory, key=str.lower)
        if self.unplaced_only:
            config = self.app.config
            placed = set(config.get("shared", []))
            for values in config.get("profiles", {}).values():
                placed.update(values)
            for groups in config.get("groups", {}).values():
                for group in groups:
                    placed.update(group.get("items", []))
            names = [name for name in names
                     if name not in placed
                     and inventory[name][0] not in ("desktop", "shared", "box")]
            return names
        if self.multi_only:
            config = self.app.config
            names = [name for name in names
                     if sum(name in values for values in config.get("profiles", {}).values()) >= 2]
        return names

    def box_for(self, desktop_id):
        groups = self.app.config.setdefault("groups", {}).setdefault(desktop_id, [])
        if groups:
            return groups[0]
        group = {"id": uuid.uuid4().hex[:10], "name": "Special", "items": [],
                 "x": 120, "y": 140, "columns": 3, "color": "#8a5a2b", "size": 40}
        (APP_DIR / "groups" / group["id"]).mkdir(parents=True, exist_ok=True)
        groups.append(group)
        return group

    def home(self):
        guids = self.guids()
        return guids[0] if guids else None

    def guids(self):
        return list(getattr(self.app, "guids", []) or [])

    # -- painting ----------------------------------------------------------
    def refresh(self):
        self._inv_signature = None
        has_shared = bool(self.app.config.get("shared"))
        if (self.selected != SHARED and self.selected not in self.app.guids
                and self.selected not in self.app.config.get("profiles", {})):
            self.selected = SHARED
        if not has_shared and self.selected == SHARED:
            self.selected = self.home() or SHARED
        updater = getattr(self.app, "update_shared_nav", None)
        if updater is not None:
            updater()
        self.paint_chips()
        self.paint_pool()
        self.paint_place()
        self.paint_boxes()

    def clear(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _section_label(self, text, bold=True, top=2, bottom=4):
        label = QLabel(text)
        label.setObjectName("dimText")
        size = 8 if bold else 9
        label.setStyleSheet(
            f"color: {self.p['dim']}; font-size: {size}px; "
            + ("font-weight: bold;" if bold else ""))
        return label

    def photo(self, name, path):
        stamp = None
        if path is not None:
            try:
                stamp = os.stat(str(path)).st_mtime_ns
            except OSError:
                pass
        key = (name, ICON, stamp)
        if key in self.photos:
            return self.photos[key]
        cache_file = _photo_cache_file(name, stamp)
        picture = _load_cached_picture(cache_file) if cache_file.is_file() else None
        if picture is None:
            try:
                picture = shellicons.image_for(
                    name if str(name).startswith("::") else str(path), ICON)
            except Exception:
                pass
            if picture is None and path is not None:
                try:
                    picture = desktop_groups.load_pil_image(path, ICON)
                except Exception:
                    pass
            if picture is not None:
                _save_cached_picture(cache_file, picture)
        pixmap = (desktop_groups.pil_to_pixmap(picture, ICON)
                  if picture is not None else None)
        self.photos[key] = pixmap
        return pixmap

    def badge_bg(self, kind):
        p = self.p
        if kind == "duplicate":
            return p.get("badge_dup_bg", p.get("badge_hi_bg", "#2E3B57"))
        if kind == "loose":
            return p.get("badge_loose_bg", p.get("badge_hi_bg", "#2E3B57"))
        return p.get("badge_bg", "#232B3A")

    def badge_ink(self, kind):
        p = self.p
        if kind == "duplicate":
            return p.get("badge_dup_ink", p.get("badge_hi_ink", "#F2F3F7"))
        if kind == "loose":
            return p.get("badge_loose_ink", p.get("badge_hi_ink", "#F2F3F7"))
        return p.get("badge_ink", "#AEBBD0")

    def badge_tag(self, kind, owner):
        if kind == "public":
            return "PUB", "public"
        if kind == "shell":
            return "SYS", "shell"
        if kind == "box":
            return "BOX", "box"
        if kind == "shared":
            return "S", "shared"
        if kind == "parked":
            return "", "parked"
        if kind == "duplicate":
            return "DUP", "duplicate"
        index = self.app.guids.index(owner) + 1 if owner in self.app.guids else None
        return ("D" + str(index)) if index else "?", "desktop"

    def _filter_counts(self, inventory):
        config = self.app.config
        placed = set(config.get("shared", []))
        for values in config.get("profiles", {}).values():
            placed.update(values)
        for groups in config.get("groups", {}).values():
            for group in groups:
                placed.update(group.get("items", []))
        unplaced = [name for name, (kind, _p, _o) in inventory.items()
                    if name not in placed
                    and kind not in ("desktop", "shared", "box")]
        multi = [name for name in inventory
                 if sum(name in values for values in config.get("profiles", {}).values()) >= 2]
        return len(unplaced), len(multi)

    def paint_pool(self):
        layout = self.left_layout
        self.clear(layout)
        inventory = self.inventory()
        unplaced_count, multi_count = self._filter_counts(inventory)
        self.unplaced_check.setText(tr("Μόνο μη τοποθετημένα (%d)") % unplaced_count)
        self.multi_check.setText(tr("Σε πολλαπλές επιφάνειες (%d)") % multi_count)
        names = self.pool(inventory)
        columns = self.columns(self.left_area)
        plain = not self.search and not self.unplaced_only and not self.multi_only
        index = 0
        drawn = 0

        if plain:
            head = self._section_label(
                tr("Ειδικά εικονίδια · Ο υπολογιστής μου, Κάδος, Δίκτυο, Πίνακας ελέγχου"))
            layout.addWidget(head, 0, 0, 1, max(2, columns), Qt.AlignmentFlag.AlignLeft)
            specials = [name for name in SPECIAL_NAMES if name in inventory]
            for name in specials:
                kind, path, owner = inventory[name]
                tag, badge_kind = self.badge_tag(kind, owner)
                layout.addWidget(Tile(self, name, path, tag, badge_kind, index, columns),
                                 index // columns + 1, index % columns)
                index += 1
                drawn += 1
            row = 1 + ((index + columns - 1) // columns) if index else 1
            gap = self._section_label(tr("Τα εικονίδιά σου"))
            layout.addWidget(gap, row, 0, 1, max(2, columns), Qt.AlignmentFlag.AlignLeft)
            index = (row + 1) * columns
            names = [name for name in names if name not in SPECIAL_NAMES]
        else:
            if self.unplaced_only:
                title = tr("Μη τοποθετημένα — ποτέ σε επιφάνεια, Κοινόχρηστα ή κουτί")
            elif self.multi_only:
                title = tr("Σε περισσότερες από μία επιφάνειες")
            else:
                title = tr("Αποτελέσματα αναζήτησης")
            head = self._section_label(title)
            layout.addWidget(head, 0, 0, 1, max(2, columns), Qt.AlignmentFlag.AlignLeft)
            index = columns

        for name in names:
            if self.search and self.search not in name.lower() \
                    and self.search not in label_of(name).lower():
                continue
            kind, path, owner = inventory.get(name, ("parked", None, None))
            tag, badge_kind = self.badge_tag(kind, owner)
            layout.addWidget(Tile(self, name, path, tag, badge_kind, index, columns),
                             index // columns, index % columns)
            index += 1
            drawn += 1
        self.left["count"].setText("· %d" % drawn)
        if not drawn:
            hint = (tr("Δεν βρέθηκαν εικονίδια.") if self.search
                    else tr("Δεν υπάρχει κάτι εδώ ακόμη."))
            empty = self._section_label(hint, bold=False)
            empty.setWordWrap(True)
            layout.addWidget(empty, index // columns, 0, 1, max(2, columns))

    def paint_place(self):
        layout = self.right_layout
        self.clear(layout)
        inventory = self.inventory()
        entries = self.place_entries(inventory)
        columns = self.columns(self.right_area)
        index = 0
        drawn = 0
        for name, (tag, badge_kind) in entries:
            _kind, path, _owner = inventory.get(name, ("shared", None, None))
            layout.addWidget(Tile(self, name, path, tag, badge_kind, index, columns),
                             index // columns, index % columns)
            index += 1
            drawn += 1
        if self.selected != SHARED and not self.box_filter:
            shared = sorted([n for n, (kind, _p, _o) in inventory.items()
                             if kind == "shared"], key=str.lower)
            if shared:
                row = index // columns + (1 if index % columns else 0)
                head = self._section_label(tr("Κοινόχρηστα · εμφανίζονται παντού (%d)") % len(shared))
                layout.addWidget(head, row, 0, 1, max(2, columns), Qt.AlignmentFlag.AlignLeft)
                index = (row + 1) * columns
                for name in shared:
                    kind, path, owner = inventory[name]
                    layout.addWidget(Tile(self, name, path, "S", "shared", index, columns),
                                     index // columns, index % columns)
                    index += 1
                    drawn += 1
        if self.selected == SHARED:
            self.right["title"].setText(tr("Κοινόχρηστα"))
        else:
            self.right["title"].setText(self.app.desktop_label(self.selected))
        self.right["count"].setText("· %d" % drawn)
        if not drawn:
            hint = (tr("Σύρε εδώ εικονίδια από τα αριστερά για να φαίνονται παντού")
                    if self.selected == SHARED else
                    tr("Δεν υπάρχουν ακόμη εικονίδια σε αυτή την επιφάνεια — πρόσθεσε από τα αριστερά ή δημιούργησε κουτί."))
            empty = self._section_label(hint, bold=False)
            empty.setWordWrap(True)
            layout.addWidget(empty, 3, 0, 1, max(2, columns))

    def paint_chips(self):
        while self.chips_layout.count():
            item = self.chips_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.setParent(None)
                widget.deleteLater()
        for desktop_id in self.app.guids:
            label = str(self.app.guids.index(desktop_id) + 1) + "  " + self.app.desktop_label(desktop_id)
            if desktop_id == self.app.current_id:
                label += " ●"
            self.chip(label, self.selected == desktop_id,
                      lambda checked=False, d=desktop_id: self.select(d))
        if self.app.config.get("shared") or self.selected == SHARED:
            self.chip(tr("Κοινόχρηστα"), self.selected == SHARED,
                      lambda checked=False: self.select(SHARED))
        self.chip("+", False, lambda checked=False: self.new_desktop())

    def chip(self, text, active, command):
        button = QPushButton(text)
        button.setObjectName("chip")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        if active:
            p = self.p
            if p.get("chip_from"):
                gradient = (
                    "qlineargradient(x1:0,y1:0,x2:1,y2:0, "
                    f"stop:0 {p['chip_from']}, stop:0.5 {p['chip_mid']}, "
                    f"stop:1 {p['chip_to']})")
            else:
                gradient = (
                    "qlineargradient(x1:0,y1:0,x2:1,y2:0, "
                    f"stop:0 {p['accent']}, stop:1 {p['accent2']})")
            button.setStyleSheet(
                f"background: {gradient}; "
                f"color: {p.get('chip_ink', p['accent_ink'])}; font-weight: 700; "
                "padding: 8px 16px; border-radius: 16px; border: 0;")
        else:
            button.setStyleSheet(
                f"background: {self.p['card2']}; color: {self.p['dim']}; "
                f"padding: 8px 16px; border-radius: 16px; border: 1px solid {self.p['line']};")
        button.clicked.connect(command)
        self.chips_layout.addWidget(button)
        return button

    def paint_boxes(self):
        while self.boxes_layout.count():
            item = self.boxes_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.setParent(None)
                widget.deleteLater()
        if self.selected == SHARED:
            return
        head = self._section_label(tr("Κουτιά · πάτησε για φίλτρο:"))
        self.boxes_layout.addWidget(head)
        groups = self.app.config.get("groups", {}).get(self.selected, [])
        for index, group in enumerate(groups):
            active = self.box_filter == group.get("id")
            chip = QPushButton(("✓ " if active else "") + str(group["name"]))
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setStyleSheet(
                f"background: {self.p['accent'] if active else self.p['card2']}; "
                f"color: {self.p['accent_ink'] if active else self.p['ink']}; "
                f"border: 1px solid {self.p['line']}; border-radius: 12px; padding: 6px 12px; "
                f"font-size: 12px; font-weight: 600;")
            chip.clicked.connect(
                lambda checked=False, g=group: self.toggle_box_filter(g.get("id")))
            chip.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            chip.customContextMenuRequested.connect(
                lambda pos, i=index: self.box_menu(i))
            self.boxes_layout.addWidget(chip)
        add = QPushButton(tr("+ κουτί"))
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.setStyleSheet(
            f"background: transparent; color: {self.p['accent2']}; "
            f"border: 1px dashed {self.p['line']}; border-radius: 12px; padding: 6px 12px; font-size: 12px; font-weight: 600;")
        add.clicked.connect(
            lambda checked=False, d=self.selected: self.app.new_group(d))
        self.boxes_layout.addWidget(add)

    # -- actions -----------------------------------------------------------
    def select(self, place):
        if place != self.selected:
            self.box_filter = None
        self.selected = place
        self.paint_chips()
        self.paint_place()
        self.paint_boxes()

    def on_search(self, text):
        self.search = text.strip().lower()
        self.paint_pool()

    def on_unplaced_toggle(self, checked):
        self.unplaced_only = bool(checked)
        if checked and self.multi_only:
            self.multi_check.blockSignals(True)
            self.multi_check.setChecked(False)
            self.multi_check.blockSignals(False)
            self.multi_only = False
        self.paint_pool()

    def on_multi_toggle(self, checked):
        self.multi_only = bool(checked)
        if checked and self.unplaced_only:
            self.unplaced_check.blockSignals(True)
            self.unplaced_check.setChecked(False)
            self.unplaced_check.blockSignals(False)
            self.unplaced_only = False
        self.paint_pool()

    def toggle_box_filter(self, group_id):
        self.box_filter = None if self.box_filter == group_id else group_id
        self.paint_boxes()
        self.paint_place()

    def on_dropped(self, name):
        if self.selected:
            self.assign(name, self.selected)

    def new_desktop(self):
        showinfo(APP_NAME,
                 "Press Win + Ctrl + D to create a new virtual desktop, then click"
                 + chr(10) + "“Refresh lists”. It will appear here as a new button.")

    def open_icon(self, name, path):
        if str(name).startswith("::"):
            target = SHELL_TARGETS.get(name)
            if target:
                try:
                    os.startfile(target)
                except OSError:
                    pass
            return
        if path is not None and Path(path).exists():
            try:
                os.startfile(str(path))
            except OSError:
                pass

    def icon_menu(self, name, path, point):
        menu = QMenu()
        menu.addAction(tr("Άνοιγμα"), lambda: self.open_icon(name, path))
        if str(name).startswith("::"):
            menu.addSeparator()
            visible = shell_visible(name)
            menu.addAction(tr("Απόκρυψη από την επιφάνεια") if visible else tr("Εμφάνιση στην επιφάνεια"),
                           lambda: self.toggle_shell(name))
            where = self.selected if self.selected != SHARED else self.app.current_id
            boxes = self.app.config.get("groups", {}).get(where, [])
            sub = menu.addMenu("Box")
            if boxes:
                for group in boxes:
                    inside = name in group.get("items", [])
                    sub.addAction(("Remove from " if inside else "Put in ") + group["name"],
                                  lambda g=group: self.toggle_in_box(name, g))
            else:
                sub.addAction("Put it in a new box on this desktop",
                              lambda: self.toggle_in_box(name, self.box_for(where)))
            menu.exec(point)
            return
        menu.addSeparator()
        if name in self.place_names(self.inventory()):
            where = "Shared" if self.selected == SHARED else "this desktop"
            menu.addAction(tr("Αφαίρεση από ") + where, lambda: self.assign(name, PARKED))
        for desktop_id in self.app.guids:
            label = "Put on " + self.app.desktop_label(desktop_id)
            menu.addAction(label, lambda d=desktop_id: self.assign(name, d))
        menu.addAction(tr("Εμφάνιση παντού (Κοινόχρηστα)"), lambda: self.assign(name, SHARED))
        menu.exec(point)

    def box_menu(self, index):
        groups = self.app.config.get("groups", {}).get(self.selected, [])
        if index >= len(groups):
            return
        menu = QMenu()
        menu.addAction(tr("Μετονομασία / χρώμα…"),
                       lambda: self.app.rename_group(self.selected, _Pick(index)))
        menu.addAction(tr("Διαγραφή κουτιού (τα εικονίδια επιστρέφουν στην επιφάνεια)"),
                       lambda: self.app.delete_group(self.selected, _Pick(index)))
        menu.exec(QCursor.pos())

    def toggle_shell(self, name):
        set_shell_visible(name, not shell_visible(name))
        self.refresh()

    def toggle_in_box(self, name, group):
        items = group.setdefault("items", [])
        if name in items:
            items.remove(name)
            if str(name).startswith("::"):
                set_shell_visible(name, True)
        else:
            items.append(name)
            if str(name).startswith("::"):
                set_shell_visible(name, False)
        self.app.save()
        try:
            self.app.on_groups_changed()
        except Exception:
            pass
        self.refresh()

    def _move_file(self, path, folder):
        try:
            folder.mkdir(parents=True, exist_ok=True)
            settle(Path(path), folder / Path(path).name)
        except OSError:
            pass

    def assign(self, name, target):
        app = self.app
        config = app.config
        special = str(name).startswith("::")
        if special and target == PARKED:
            return
        if special and target != SHARED:
            group = self.box_for(target)
            if group is not None:
                self.toggle_in_box(name, group)
            return
        kind, path, owner = self.inventory().get(name, ("shared", None, None))
        for names in config.get("profiles", {}).values():
            while name in names:
                names.remove(name)
        while name in config.get("shared", []):
            config["shared"].remove(name)
        if kind == "box":
            for groups in config.get("groups", {}).values():
                for group in groups:
                    while name in group.get("items", []):
                        group["items"].remove(name)
        unplaced = config.setdefault("unplaced", [])
        if target != PARKED:
            while name in unplaced:
                unplaced.remove(name)
        if target == SHARED:
            if name not in config["shared"]:
                config["shared"].append(name)
            if path is not None and not special:
                self._move_file(path, desktop_dir())
        elif target == PARKED:
            if path is not None and not special:
                self._move_file(path, parked_dir())
            if name not in unplaced:
                unplaced.append(name)
        else:
            config.setdefault("profiles", {}).setdefault(target, [])
            if name not in config["profiles"][target]:
                config["profiles"][target].append(name)
            if path is not None and not special:
                if target == app.current_id:
                    self._move_file(path, desktop_dir())
                else:
                    self._move_file(path, PROFILES_DIR / target)
        save_config(config)
        try:
            sync_icons(config, app.current_id)
            refresh_desktop()
        except Exception:
            pass
        if kind == "box":
            try:
                app.on_groups_changed()
            except Exception:
                pass
        self.refresh()

    def apply_theme(self):
        p = self.app.PALETTES.get(getattr(self.app, "theme", "dark"), self.app.PALETTES["dark"])
        for card in (self.left, self.right):
            card["title"].setStyleSheet(f"color: {p['ink']}; font-size: 16px; font-weight: 700; background: transparent;")
            card["count"].setStyleSheet(f"color: {p['dim']}; font-size: 12px; background: transparent;")
        for check in (self.unplaced_check, self.multi_check):
            check.setStyleSheet(
                f"QCheckBox {{ color: {p['dim']}; background: transparent; "
                f"font-size: 12px; font-weight: 600; spacing: 6px; }}"
                f"QCheckBox::indicator {{ width: 14px; height: 14px; border-radius: 4px; "
                f"border: 1px solid {p['line']}; background: {p['card2']}; }}"
                f"QCheckBox::indicator:checked {{ background: {p['accent']}; "
                f"border: 1px solid {p['accent']}; }}")
        self.refresh()


class _Pick:
    """Looks like a listbox selection so the box actions still work."""

    def __init__(self, index):
        self.index = index

    def curselection(self):
        return (self.index,)


class _ListBox:
    """Adapter: the older list actions still speak ``curselection``/``get``."""

    def __init__(self, widget):
        self.widget = widget

    def curselection(self):
        return tuple(index.row() for index in self.widget.selectedItems())

    def get(self, index):
        item = self.widget.item(index)
        return item.text() if item is not None else ""


class _ComboPick:
    """Adapter for a box chooser on the Desktops page."""

    def __init__(self, combo):
        self.combo = combo

    def curselection(self):
        return (self.combo.currentIndex(),) if self.combo.count() else ()


# ---------------------------------------------------------------------------
# main window
# ---------------------------------------------------------------------------
def apply_backdrop(hwnd, dark=True, acrylic=True):
    """Disabled: DWM Mica/Acrylic calls caused 0x8001010d on startup.

    The Qt stylesheet already gives the window its theme, so no native COM/DWM
    call is needed here.  Keeping the function makes existing callers harmless.
    """
    return False


class NavItem(QFrame):
    """A real, keyboard-usable navigation row with a glyph, title and hint."""

    clicked = pyqtSignal()

    def __init__(self, glyph, title, hint, parent=None):
        super().__init__(parent)
        self.setObjectName("navButton")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setProperty("active", False)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 9, 10, 9)
        row.setSpacing(10)

        icon = QLabel(glyph)
        icon.setObjectName("navIcon")
        icon.setFixedWidth(26)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(icon)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(2)
        label = QLabel(title)
        label.setObjectName("navTitle")
        text.addWidget(label)
        sub = QLabel(hint)
        sub.setObjectName("navHint")
        sub.setWordWrap(True)
        text.addWidget(sub)
        self.title_label = label
        self.hint_label = sub
        row.addLayout(text, 1)

        arrow = QLabel("›")
        arrow.setObjectName("navArrow")
        arrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(arrow)

    def setTexts(self, title, hint):
        """Retitle an existing navigation row when the language changes."""
        self.title_label.setText(title)
        self.hint_label.setText(hint)

    def setActive(self, active):
        """Update the styled state and refresh the widget's visual state."""
        self.setProperty("active", bool(active))
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class MainWindow(QMainWindow):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setWindowTitle(APP_NAME + " " + APP_VERSION)
        if APP_ICON.is_file():
            self.setWindowIcon(QIcon(str(APP_ICON)))
        self.setWindowFlags(Qt.WindowType.Window)
        # Let the Windows 11 backdrop (Mica/Acrylic) show through the window.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        central = QWidget()
        central.setObjectName("central")
        central.setLayout(QVBoxLayout())
        central.layout().setContentsMargins(0, 0, 0, 0)
        central.layout().setSpacing(0)
        self.setCentralWidget(central)
        self.central = central

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._enable_backdrop)

    def _enable_backdrop(self):
        if getattr(self.app, "_exiting", False):
            return
        try:
            hwnd = int(self.winId())
        except Exception:
            return
        apply_backdrop(hwnd, dark=getattr(self.app, "theme", "light") in ("navy", "dark"))

    def closeEvent(self, event):
        event.ignore()
        self.app.on_close()


# ---------------------------------------------------------------------------
# wallpaper download (never block the Qt event loop on the network)
# ---------------------------------------------------------------------------
class WallpaperDownloadWorker(QObject):
    """Runs wallpaper.download() in a QThread; only emits a plain dict."""

    done = pyqtSignal(str, dict)

    def __init__(self, key, url, token=None):
        super().__init__()
        self.key = str(key)
        self.url = str(url)
        self.token = token

    def run(self):
        result = {}
        try:
            if wallpaper is not None:
                result = wallpaper.download(self.url) or {}
        except Exception as exc:
            result = {"ok": False, "error": str(exc), "url": self.url}
        if not isinstance(result, dict):
            result = {"ok": False, "error": "unexpected download result",
                      "url": self.url}
        result["_wp_token"] = self.token
        self.done.emit(self.key, result)


class WallpaperDownloadBridge(QObject):
    """Lives in the GUI thread, so the worker signal is delivered there."""

    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def receive(self, key, result):
        self.callback(key, result)


# ---------------------------------------------------------------------------
# application
# ---------------------------------------------------------------------------
class App:
    THEME_ORDER = ("navy", "fluent", "light", "dark")

    PALETTES = {
        "navy": {"bg": "#041E2A", "surface": "#082B38", "card": "#0A3542",
                 "card2": "#0E4A5C", "line": "#17586B", "ink": "#ECF5F7",
                 "dim": "#9DBEC7", "accent": "#F07F2B", "accent2": "#F5A65B",
                 "accent_ink": "#2A1600", "field": "#06232E", "nav": "#03161F",
                 "nav_on": "#092F3D", "good": "#0E7C86", "warn": "#F5A65B",
                 "tile_ink": "#CFDFE2", "nav_active": "#5C3410",
                 "nav_active_ink": "#FFE1BD", "nav_active_border": "#F07F2B",
                 "nav_item": "#082B38", "nav_item_active": "#5C3410",
                 "nav_item_ink": "#ECF5F7", "nav_item_dim": "#9DBEC7",
                 "nav_hero_from": "rgba(69,163,187,0.32)",
                 "nav_hero_to": "rgba(16,101,122,0.10)",
                 "badge_bg": "#0A2F3D", "badge_ink": "#B9D4DA",
                 "badge_hi_bg": "#6E3E12", "badge_hi_ink": "#FFD9AE",
                 "badge_dup_bg": "#0E4A5C", "badge_dup_ink": "#FFB3C6",
                 "badge_loose_bg": "#4A3A14", "badge_loose_ink": "#FFD79A",
                 "chip_from": "rgba(240,127,43,0.24)",
                 "chip_mid": "rgba(245,166,91,0.18)",
                 "chip_to": "rgba(14,124,134,0.18)",
                 "chip_ink": "#ECF5F7", "hover": "#0C3E4F", "hover_ink": "#FFE1BD",
                 "radius": 10, "panel_radius": 18,
                 "panel_top": "rgba(255,255,255,0.12)",
                 "ok_bg": "rgba(14,124,134,0.16)", "shadow": (0, 0, 0, 120),
                 "input_bg": "#06232E", "glass": "#041E2A", "glass2": "#0E4A5C",
                 "glassline": "rgba(255,255,255,0.10)",
                 "glass_fill": "rgba(255,255,255,0.09)",
                 "glass_fill2": "rgba(207,223,226,0.13)",
                 "glass_edge": "rgba(255,255,255,0.26)",
                 "glass_glow": "rgba(240,127,43,0.16)",
                 "glass_sheen": "rgba(207,223,226,0.12)",
                 "glass_highlight": "rgba(255,255,255,0.30)"},
        "dark": {"bg": "#062A36", "surface": "#0A3A48", "card": "#0C4555",
                 "card2": "#10657A", "line": "#1C657A", "ink": "#F0F7F7",
                 "dim": "#A9C6CC", "accent": "#F07F2B", "accent2": "#F5A65B",
                 "accent_ink": "#2A1600", "field": "#082E3A", "nav": "#05222B",
                 "nav_on": "#0B3D4C", "good": "#0E7C86", "warn": "#F5A65B",
                 "tile_ink": "#CFDFE2", "nav_active": "#5C3410",
                 "nav_active_ink": "#FFE1BD", "nav_active_border": "#F07F2B",
                 "nav_item": "#0A3542", "nav_item_active": "#5C3410",
                 "nav_item_ink": "#F0F7F7", "nav_item_dim": "#A9C6CC",
                 "nav_hero_from": "rgba(69,163,187,0.35)",
                 "nav_hero_to": "rgba(16,101,122,0.12)",
                 "badge_bg": "#0C3B48", "badge_ink": "#C7DDE2",
                 "badge_hi_bg": "#6E3E12", "badge_hi_ink": "#FFD9AE",
                 "badge_dup_bg": "#0E4A5C", "badge_dup_ink": "#FFB3C6",
                 "badge_loose_bg": "#4A3A14", "badge_loose_ink": "#FFD79A",
                 "chip_from": "rgba(240,127,43,0.24)",
                 "chip_mid": "rgba(245,166,91,0.16)",
                 "chip_to": "rgba(14,124,134,0.18)",
                 "chip_ink": "#F0F7F7", "hover": "#0F4A5C", "hover_ink": "#FFE1BD",
                 "radius": 10, "panel_radius": 18,
                 "panel_top": "rgba(255,255,255,0.12)",
                 "ok_bg": "rgba(14,124,134,0.16)", "shadow": (0, 0, 0, 130),
                 "input_bg": "#082E3A", "glass": "#062A36",
                 "glass2": "#0C4555", "glassline": "rgba(255,255,255,0.10)",
                 "glass_fill": "rgba(255,255,255,0.10)",
                 "glass_fill2": "rgba(207,223,226,0.14)",
                 "glass_edge": "rgba(255,255,255,0.28)",
                 "glass_glow": "rgba(240,127,43,0.18)",
                 "glass_sheen": "rgba(207,223,226,0.13)",
                 "glass_highlight": "rgba(255,255,255,0.32)"},
        "light": {"bg": "#E7F1F2", "surface": "#F5FAFA", "card": "#FFFFFF",
                  "card2": "#EAF3F4", "line": "#BFD9DD", "ink": "#0E2E39",
                  "dim": "#51707A", "accent": "#F07F2B", "accent2": "#F5A65B",
                  "accent_ink": "#2A1600", "field": "#EFF6F6", "nav": "#DEEBEC",
                  "nav_on": "#FDEBD5", "good": "#0E7C86", "warn": "#B7791F",
                  "tile_ink": "#33565F", "nav_active": "#FFE3C2",
                  "nav_active_ink": "#8A4410", "nav_active_border": "#F07F2B",
                  "nav_item": "#FFFFFF", "nav_item_active": "#FFE8CF",
                  "nav_item_ink": "#0E2E39", "nav_item_dim": "#51707A",
                  "nav_hero_from": "rgba(240,127,43,0.20)",
                  "nav_hero_to": "rgba(69,163,187,0.10)",
                  "badge_bg": "#DCEBEC", "badge_ink": "#40606A",
                  "badge_hi_bg": "#FFD9B0", "badge_hi_ink": "#7A3A0A",
                  "badge_dup_bg": "#FFE0E2", "badge_dup_ink": "#A12B32",
                  "badge_loose_bg": "#FFE8C8", "badge_loose_ink": "#8A4A1F",
                  "chip_from": "rgba(240,127,43,0.28)",
                  "chip_mid": "rgba(245,166,91,0.22)",
                  "chip_to": "rgba(14,124,134,0.16)",
                  "chip_ink": "#0E2E39", "hover": "#FDEBD5", "hover_ink": "#7A3A0A",
                  "radius": 10, "panel_radius": 16,
                  "panel_top": "rgba(255,255,255,0.90)",
                  "ok_bg": "rgba(14,124,134,0.12)", "shadow": (14, 58, 70, 36),
                  "input_bg": "#F8FCFC", "glass": "#E7F1F2", "glass2": "#F5FAFA",
                  "glassline": "rgba(14,74,90,0.10)",
                  "glass_fill": "rgba(255,255,255,0.76)",
                  "glass_fill2": "rgba(255,255,255,0.86)",
                  "glass_edge": "rgba(255,255,255,0.96)",
                  "glass_glow": "rgba(240,127,43,0.16)",
                  "glass_sheen": "rgba(255,255,255,0.60)",
                  "glass_highlight": "rgba(255,255,255,0.98)"},
        "fluent": {"bg": "#EAF3F4", "surface": "#F8FBFB", "card": "#FFFFFF",
                   "card2": "#EDF5F5", "line": "#C6DCDC", "ink": "#0E2E39",
                   "dim": "#55727B", "accent": "#F07F2B", "accent2": "#F5A65B",
                   "accent_ink": "#2A1600", "field": "#F2F7F7", "nav": "#E3EEEE",
                   "nav_on": "#FDF0DC", "good": "#0E7C86", "warn": "#ECA85C",
                   "tile_ink": "#0E2E39", "nav_active": "#FFE3C2",
                   "nav_active_ink": "#8A4410", "nav_active_border": "#F07F2B",
                   "nav_item": "#FFFFFF", "nav_item_active": "#FFE8CF",
                   "nav_item_ink": "#0E2E39", "nav_item_dim": "#55727B",
                   "nav_hero_from": "rgba(240,127,43,0.22)",
                   "nav_hero_to": "rgba(69,163,187,0.10)",
                   "badge_bg": "#DFECEC", "badge_ink": "#55727B",
                   "badge_hi_bg": "#FFD9B0", "badge_hi_ink": "#7A3A0A",
                   "badge_dup_bg": "#FFE0E2", "badge_dup_ink": "#A12B32",
                   "badge_loose_bg": "#FFE3CE", "badge_loose_ink": "#8A4A1F",
                   "chip_from": "rgba(240,127,43,0.28)",
                   "chip_mid": "rgba(245,166,91,0.22)",
                   "chip_to": "rgba(14,124,134,0.16)",
                   "chip_ink": "#0E2E39", "hover": "#FDEBD5", "hover_ink": "#7A3A0A",
                   "radius": 12, "panel_radius": 22,
                   "panel_top": "rgba(255,255,255,0.92)",
                   "ok_bg": "rgba(14,124,134,0.14)",
                   "shadow": (14, 58, 70, 32),
                   "input_bg": "#F6FAFA",
                   "glass": "#EAF3F4", "glass2": "#F8FBFB",
                   "glassline": "rgba(14,74,90,0.10)",
                   "glass_fill": "rgba(255,255,255,0.80)",
                   "glass_fill2": "rgba(255,255,255,0.90)",
                   "glass_edge": "rgba(255,255,255,0.98)",
                   "glass_glow": "rgba(240,127,43,0.18)",
                   "glass_sheen": "rgba(255,255,255,0.65)",
                   "glass_highlight": "rgba(255,255,255,1.0)"},
    }
    def __init__(self, start_minimised=False, phase=None):
        self._phase = phase or (lambda stage: None)
        self._phase("app init start")
        self.config = load_config()
        self.language = set_language(self.config.get("language", "en"))
        self._phase("config loaded")
        if adopt_unplaced(self.config):
            self.save()
        if configure_new_desktops(self.config):
            self.save()
        if repair_box_items(self.config):
            log("restored box icon lists from their folders")
            self.save()
        self._phase("config normalized")
        self._saved_snapshot = self.config_signature()
        self._config_mtime = self._config_file_mtime()
        self._menu_open = False
        self._quit_requested = False
        self._exiting = False
        self._refresh_deadline = 0.0
        self._watchdog_started = False
        self.events = queue.Queue()
        self.busy = threading.Lock()
        self.guids = []
        self.current_id = None
        self.theme = "dark"
        self._maximised = False
        self.tabs = {}
        self.nav_items = {}
        self.current_page = None
        self.exclusive_vars = {}
        self.autoswitch = _BoolVar(self.config.get("autoswitch", True))
        self.groups_on = _BoolVar(bool(self.config.get("groups_on", False)))
        self.hide_icons = _BoolVar(hide_icons_for(self.config, self.current_id))
        self.startup = _BoolVar(autostart_enabled())
        self.hide_bin = _BoolVar(recycle_bin_hidden())

        # Wallpaper UI/worker bookkeeping.  No COM calls here: everything is
        # applied later, after the window and the event loop exist.
        self._wp_cards = {}
        self._wp_downloads = {}
        self._wp_monitor_signature = None
        self._wp_active_signature = None
        self._wp_bridge = WallpaperDownloadBridge(self._on_wallpaper_download)

        # In autostart mode the settings window is built on demand, only when
        # the user opens it from the tray.  At login only the desktop boxes are
        # created, which saves several seconds of UI construction.
        self.window = None
        self.manager = None
        self._ui_built = False
        self.theme = self.config.get("theme", "dark")
        if not start_minimised:
            self._ensure_window()
        self._phase("main window built")

        self.group_manager = None
        try:
            self.group_manager = desktop_groups.GroupManager(
                self.window, self.config, APP_DIR,
                on_change=self.on_groups_changed, on_menu=self.on_group_menu,
                desktop_dir=desktop_dir(), on_gear=self.on_group_gear,
                on_title_delete=self.on_group_delete_from_box,
                on_add_files=self.add_to_box_dialog,
                on_taken=self.on_icons_taken, on_returned=self.on_icon_returned)
        except Exception as exc:
            log("group boxes unavailable: " + repr(exc))
        self._phase("group manager ready")

        self.recover_crashed_icons()
        self.prune_boxed_icons()
        if self.group_manager is not None:
            try:
                self.group_manager.recover_orphans()
            except Exception as exc:
                log("could not recover orphan box icons: " + repr(exc))
        self._phase("recovery/prune done")

        # Show the boxes from the saved layout first.  The slow icon-set sync,
        # shell refresh and wallpaper work run right after the first paint so
        # the user sees the boxes immediately at login instead of loose icons
        # sitting on the desktop for several seconds.
        self.refresh_current(sync=False)
        self._phase("boxes requested")

        self.watcher = Watcher(self)
        self.watcher.start()
        self.tray = Tray(self)
        self._phase("tray ready")

        self._ticks = 0
        self._pump = QTimer()
        self._pump.timeout.connect(self.pump)
        self._pump.start(200)

        # Silent three-click trick on the desktop.  Nothing in the UI refers
        # to it; only someone who knows can trigger it.
        self._desk_hidden = False
        self._desk_click = None
        try:
            self._desk_click = deskclick.DesktopTripleClick(
                self._toggle_desk_egg,
                defer=lambda fn: QTimer.singleShot(0, self._guard(fn)))
            if not self._desk_click.install():
                log("input hook unavailable")
                self._desk_click = None
        except Exception:
            log("input hook failed")
            self._desk_click = None
        self._phase("watcher and hooks ready")

        if start_minimised:
            self._phase("main window deferred until tray opens it")
        else:
            self.window.show()
            self._phase("main window visibility set")
        QTimer.singleShot(100, self._guard(self._startup_sync))

    # -- shell -------------------------------------------------------------
    def build_ui(self):
        """Fluent 2 workspace: title bar, navigation pane, command bar, pages."""
        p = self.PALETTES.get(getattr(self, "theme", "dark"), self.PALETTES["dark"])
        central = self.window.central.layout()

        # Title bar: real app icon, live status pill and compact window tools.
        bar = QFrame()
        bar.setObjectName("topBar")
        bar.setFixedHeight(54)
        bar_lay = QHBoxLayout(bar)
        bar_lay.setContentsMargins(16, 0, 14, 0)
        bar_lay.setSpacing(10)

        mark = QLabel()
        mark.setObjectName("brandMark")
        mark.setFixedSize(38, 38)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if APP_ICON.is_file():
            # QIcon picks the best frame from the multi-size .ico; QPixmap
            # would only read the tiny 16px one and look blurry at large sizes.
            mark_pixmap = QIcon(str(APP_ICON)).pixmap(48, 48)
            if not mark_pixmap.isNull():
                mark.setPixmap(mark_pixmap)
                mark.setStyleSheet("background: transparent; border: 0;")
                glow = QGraphicsDropShadowEffect(mark)
                glow.setBlurRadius(14)
                glow.setOffset(0, 0)
                glow_color = QColor(p['accent'])
                glow_color.setAlpha(140)
                glow.setColor(glow_color)
                mark.setGraphicsEffect(glow)
        if mark.pixmap() is None:
            mark.setText("DS")
        bar_lay.addWidget(mark)

        titles = QVBoxLayout()
        titles.setSpacing(1)
        title = QLabel(APP_NAME)
        title.setObjectName("appTitle")
        titles.addWidget(title)
        self.app_subtitle = QLabel(tr("Έκδοση ") + APP_VERSION + tr(" · Όλα τοπικά"))
        self.app_subtitle.setObjectName("subTitle")
        titles.addWidget(self.app_subtitle)
        bar_lay.addLayout(titles)
        bar_lay.addStretch(1)

        # mail link + credits live in the About page (INFO_TEXT), not the header
        self.mail_link = QLabel(MAIL_TO)
        self.mail_link.setObjectName("linkText")
        self.mail_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mail_link.mousePressEvent = lambda event: self.show_mail_form()
        self.mail_link.setVisible(False)
        self.status_pill = QLabel(tr("●  Εκκίνηση…"))
        self.status_pill.setObjectName("statusPill")
        self.status_pill.setProperty("ok", False)
        bar_lay.addWidget(self.status_pill)

        # The theme lives in Settings and Info lives in the navigation pane, so
        # the header keeps only the brand and the live status pill.
        central.addWidget(bar)
        self.title_label = title

        # Shell: navigation pane on the left, command bar and pages on the right.
        content = QWidget()
        content.setObjectName("workspaceShell")
        content_lay = QHBoxLayout(content)
        content_lay.setContentsMargins(0, 0, 0, 0)
        content_lay.setSpacing(0)
        central.addWidget(content, 1)

        self.nav = QFrame()
        self.nav.setObjectName("navRail")
        self.nav.setFixedWidth(268)
        nav_lay = QVBoxLayout(self.nav)
        nav_lay.setContentsMargins(14, 14, 14, 14)
        nav_lay.setSpacing(4)

        self.nav_head = QLabel(tr("Χώρος εργασίας"))
        self.nav_head.setObjectName("navHead")
        nav_lay.addWidget(self.nav_head)

        self.nav_buttons = {}
        for key, glyph, label, hint in (
                ("icons", "⌂", tr("Εικονίδια"), tr("Εικονίδια και επιφάνειες")),
                ("desktops", "▣", tr("Κουτιά"), tr("Δημιουργία και διαχείριση κουτιών")),
                ("shared", "◇", tr("Κοινόχρηστα"), tr("Ορατά σε κάθε επιφάνεια"))):
            button = NavItem(glyph, label, hint)
            button.clicked.connect(lambda checked=False, k=key: self.set_page(k))
            nav_lay.addWidget(button)
            self.nav_buttons[key] = button

        divider = QFrame()
        divider.setObjectName("navDivider")
        divider.setFixedHeight(1)
        nav_lay.addWidget(divider)

        self.nav_head2 = QLabel(tr("Εμφάνιση"))
        self.nav_head2.setObjectName("navHead")
        nav_lay.addWidget(self.nav_head2)
        for key, glyph, label, hint in (
                ("wallpaper", "▤", tr("Ταπετσαρία"), tr("Διαφορετική εικόνα ανά οθόνη")),
                ("options", "⚙", tr("Ρυθμίσεις"), tr("Συμπεριφορά και θέμα")),
                ("info", "ⓘ", tr("Πληροφορίες"), tr("Οδηγός και υποστήριξη"))):
            button = NavItem(glyph, label, hint)
            button.clicked.connect(lambda checked=False, k=key: self.set_page(k))
            nav_lay.addWidget(button)
            self.nav_buttons[key] = button

        nav_lay.addStretch(1)
        self.nav_note = QLabel(tr("Κάθε εικονική επιφάνεια κρατά τα δικά της εικονίδια. ")
                               + tr("Τίποτα δεν διαγράφεται — όλα μένουν τοπικά."))
        self.nav_note.setObjectName("navNote")
        self.nav_note.setWordWrap(True)
        nav_lay.addWidget(self.nav_note)
        content_lay.addWidget(self.nav)

        work = QWidget()
        work.setObjectName("workArea")
        work_lay = QVBoxLayout(work)
        work_lay.setContentsMargins(0, 0, 0, 0)
        work_lay.setSpacing(0)
        content_lay.addWidget(work, 1)

        # Command bar: every control here performs a real application action.
        command = QFrame()
        command.setObjectName("commandBar")
        command.setFixedHeight(74)
        command_lay = QHBoxLayout(command)
        command_lay.setContentsMargins(20, 6, 16, 6)
        command_lay.setSpacing(10)
        command_texts = QVBoxLayout()
        command_texts.setSpacing(1)
        self.command_crumb = QLabel(tr("Χώρος εργασίας"))
        self.command_crumb.setObjectName("commandCrumb")
        command_texts.addWidget(self.command_crumb)
        self.command_title = QLabel(tr("Εικονίδια"))
        self.command_title.setObjectName("commandTitle")
        command_texts.addWidget(self.command_title)
        command_lay.addLayout(command_texts)
        command_lay.addStretch(1)

        # Navigation and box creation live in the left rail and the Boxes page,
        # so the command bar keeps only the real refresh action.
        self.command_refresh = QPushButton(tr("↻  Ανανέωση"))
        self.command_refresh.setObjectName("primaryButton")
        self.command_refresh.setToolTip(tr("Ξαναδιαβάζει τις λίστες από τα τοπικά αρχεία"))
        self.command_refresh.clicked.connect(self.manual_refresh)
        command_lay.addWidget(self.command_refresh)
        work_lay.addWidget(command)
        self.command_buttons = {}

        self.stack = QStackedWidget()
        self.stack.setObjectName("pageStack")
        work_lay.addWidget(self.stack, 1)

        self.body = QWidget()
        self.body.setObjectName("iconsPage")
        self.body.setLayout(QVBoxLayout())
        self.body.layout().setContentsMargins(18, 14, 18, 14)
        self.body.layout().setSpacing(12)
        self.manager = Manager(self, self.body)
        self.stack.addWidget(self.body)

        self.desktop_area = self._scroll_page("desktops", self.build_desktops_page)
        self.stack.addWidget(self.desktop_area)
        self.shared_area = self._scroll_page("shared", self.build_shared_page)
        self.stack.addWidget(self.shared_area)
        self.options_area = self._scroll_page("options", self.build_options_page)
        self.stack.addWidget(self.options_area)
        self.wallpaper_area = self._scroll_page("wallpaper", self.build_wallpaper_page)
        self.stack.addWidget(self.wallpaper_area)
        self.info_area = self._scroll_page("info", self.build_info_page)
        self.stack.addWidget(self.info_area)

        # Status bar with the duplicate counter.
        foot = QFrame()
        foot.setObjectName("statusBar")
        foot.setFixedHeight(30)
        foot_lay = QHBoxLayout(foot)
        foot_lay.setContentsMargins(18, 0, 16, 0)
        self.status = QLabel(tr("Εκκίνηση…"))
        self.status.setObjectName("dimText")
        foot_lay.addWidget(self.status)
        foot_lay.addStretch(1)
        self.duplicates_button = QPushButton(tr("Αντίγραφα"))
        self.duplicates_button.setObjectName("linkButton")
        self.duplicates_button.clicked.connect(self.show_duplicates)
        foot_lay.addWidget(self.duplicates_button)
        version = QLabel("v" + APP_VERSION)
        version.setObjectName("dimText")
        foot_lay.addWidget(version)
        central.addWidget(foot)

        self.set_page("icons")
        self.update_duplicates_button()

    # -- page helpers ------------------------------------------------------
    def _scroll_page(self, name, builder):
        page = QWidget()
        page.setObjectName(name + "Page")
        page.setLayout(QVBoxLayout())
        page.layout().setContentsMargins(16, 14, 16, 14)
        page.layout().setSpacing(12)
        builder(page)
        area = QScrollArea()
        area.setObjectName("pageScroll")
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidget(page)
        return area

    def _panel(self, title=None, subtitle=None):
        panel = QFrame()
        panel.setObjectName("panel")
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        if title:
            head = QLabel(title)
            head.setObjectName("cardTitle")
            lay.addWidget(head)
        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName("dimText")
            sub.setWordWrap(True)
            lay.addWidget(sub)
        return panel

    def _page_heading(self, page, title, subtitle):
        head = QLabel(title)
        head.setObjectName("sectionTitle")
        page.layout().addWidget(head)
        sub = QLabel(subtitle)
        sub.setObjectName("sectionSub")
        page.layout().addWidget(sub)

    def _clear(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def update_shared_nav(self):
        """Shared stays supported in core for imported settings, but its UI is
        only offered while there is something actually shared."""
        visible = bool(getattr(self, "config", {}).get("shared"))
        button = self.nav_buttons.get("shared")
        if button is not None:
            button.setVisible(visible)
        if not visible and getattr(self, "current_page", "icons") == "shared":
            self.set_page("icons")

    def set_page(self, key):
        order = ["icons", "desktops", "shared", "options", "wallpaper", "info"]
        if key not in order:
            key = "icons"
        labels = {
            "icons": tr("Εικονίδια"), "desktops": tr("Κουτιά"), "shared": tr("Κοινόχρηστα"),
            "options": tr("Ρυθμίσεις"), "wallpaper": tr("Ταπετσαρία"), "info": tr("Πληροφορίες"),
        }
        self.current_page = key
        self.stack.setCurrentIndex(order.index(key))
        if getattr(self, "command_crumb", None) is not None:
            self.command_crumb.setText(tr("Χώρος εργασίας"))
        if getattr(self, "command_title", None) is not None:
            self.command_title.setText(labels[key])
        for name, button in getattr(self, "nav_buttons", {}).items():
            active = name == key
            button.setProperty("active", active)
            button.style().unpolish(button)
            button.style().polish(button)
        for name, button in getattr(self, "command_buttons", {}).items():
            active = name == key
            button.setProperty("active", active)
            button.style().unpolish(button)
            button.style().polish(button)
        if key == "desktops":
            self.refresh_desktops_page()
        elif key == "shared":
            self.refresh_shared_page()
        elif key == "options":
            self.refresh_options_page()
        elif key == "wallpaper":
            self.refresh_wallpaper_page()

    # -- desktops page -----------------------------------------------------
    def build_desktops_page(self, page):
        self._page_heading(page, tr("Κουτιά"),
                           tr("Δημιούργησε κουτιά, γέμισέ τα με εικονίδια και μεταφέρε τα ανάμεσα στις επιφάνειες"))
        preset_panel = self._panel()
        preset_panel.layout().addWidget(
            QLabel(tr("Έτοιμο ξεκίνημα σε 10 δευτερόλεπτα")))
        hint = QLabel(tr(
            "Πάτα ένα κουμπί για να γεμίσει η αντίστοιχη επιφάνεια με έτοιμο σενάριο. "
            "Οι επιφάνειες που έχεις ήδη ρυθμίσει δεν αλλάζουν."))
        hint.setWordWrap(True)
        hint.setObjectName("dimText")
        preset_panel.layout().addWidget(hint)
        preset_row = QHBoxLayout()
        for index, kind in enumerate(core.PRESET_KINDS):
            button = QPushButton(tr(core.PRESET_LABELS[kind]))
            button.clicked.connect(
                lambda checked=False, i=index: self.apply_preset(i))
            preset_row.addWidget(button)
        preset_row.addStretch(1)
        preset_panel.layout().addLayout(preset_row)
        page.layout().addWidget(preset_panel)
        self.desktop_cards = QWidget()
        self.desktop_cards.setLayout(QVBoxLayout())
        self.desktop_cards.layout().setContentsMargins(0, 0, 0, 0)
        self.desktop_cards.layout().setSpacing(10)
        page.layout().addWidget(self.desktop_cards, 1)

    def refresh_desktops_page(self):
        p = self.PALETTES.get(getattr(self, "theme", "light"),
                              self.PALETTES["light"])
        layout = self.desktop_cards.layout()
        self._clear(layout)
        if not self.guids:
            note = QLabel(tr("Δεν βρέθηκαν εικονικές επιφάνειες. Απαιτείται Windows 11."))
            note.setObjectName("dimText")
            layout.addWidget(note)
            return
        for desktop_id in self.guids:
            number = self.guids.index(desktop_id) + 1
            active = desktop_id == self.current_id
            editing = (desktop_id == getattr(self.manager, "selected", None))
            card = self._panel()
            card.setProperty("activeDesktop", active)
            card.setProperty("editingTab", editing)
            try:
                card.style().unpolish(card)
                card.style().polish(card)
            except Exception:
                pass
            card.update()
            lay = card.layout()
            head = QHBoxLayout()
            name = QLabel(("●  " if active else "") + self.desktop_label(desktop_id))
            name.setObjectName("cardTitle")
            head.addWidget(name)
            if active:
                tag = QLabel(tr("ΕΝΕΡΓΗ"))
                tag.setObjectName("accentTag")
                head.addWidget(tag)
            if editing and not active:
                tag = QLabel(tr("ΕΠΕΞΕΡΓΑΣΙΑ"))
                tag.setObjectName("accentTag")
                tag.setStyleSheet(
                    "background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 " + p['accent2'] +
                    ", stop:1 " + p['accent'] + "); color: " + p['accent_ink'] +
                    "; border-radius: 10px; padding: 4px 10px; font-size: 11px; font-weight: 700;")
                head.addWidget(tag)
            head.addStretch(1)
            lay.addLayout(head)

            names = self.config.get("profiles", {}).get(desktop_id, [])
            groups = self.config.get("groups", {}).get(desktop_id, [])
            meta = QLabel(f"{len(names)} {tr('εικονίδια')}  ·  {len(groups)} {tr('κουτιά')}")
            meta.setObjectName("dimText")
            lay.addWidget(meta)

            row = QHBoxLayout()
            for text, slot in ((tr("Προσθήκη συντόμευσης…"),
                                lambda checked=False, d=desktop_id: self.add_shortcut(d)),
                               (tr("Από το μενού Έναρξης…"),
                                lambda checked=False, d=desktop_id: self.add_shortcut(d, start_menu=True)),
                               (tr("Χρήση όλων των εικονιδίων"),
                                lambda checked=False, d=desktop_id: self.capture_all(d))):
                button = QPushButton(text)
                button.clicked.connect(slot)
                row.addWidget(button)
            row.addStretch(1)
            lay.addLayout(row)

            variable = self.exclusive_vars.setdefault(
                desktop_id,
                _BoolVar(bool(self.config.setdefault("exclusive", {}).get(desktop_id))))
            exclusive = QCheckBox(tr("Εμφάνιση ΜΟΝΟ των εικονιδίων αυτής της επιφάνειας"))
            exclusive.setChecked(variable.get())
            exclusive.toggled.connect(
                lambda checked, d=desktop_id, v=variable: self._exclusive_changed(d, v, checked))
            lay.addWidget(exclusive)

            if groups:
                box_row = QHBoxLayout()
                box_row.addWidget(QLabel(tr("Κουτί:")))
                combo = QComboBox()
                for group in groups:
                    combo.addItem(group["name"] + "  (" + str(len(group.get("items", []))) + ")")
                box_row.addWidget(combo, 1)
                pick = _ComboPick(combo)
                for text, slot in (
                        (tr("Μετονομασία / χρώμα"), lambda d=desktop_id, b=pick: self.rename_group(d, b)),
                        (tr("Διαγραφή"), lambda d=desktop_id, b=pick: self.delete_group(d, b)),
                        (tr("Προσθήκη εικονιδίου…"),
                         lambda checked=False, d=desktop_id, b=pick: self.add_group_icon(d, b)),
                        (tr("Εικονίδια Windows…"),
                         lambda checked=False, d=desktop_id, b=pick: self.add_group_shell_icons(d, b)),
                        (tr("Μεταφορά σε…"),
                         lambda checked=False, d=desktop_id, b=pick: self.move_group_prompt(d, b)),
                        (tr("Αντιγραφή σε…"),
                         lambda checked=False, d=desktop_id, b=pick: self.duplicate_group_prompt(d, b))):
                    button = QPushButton(text)
                    button.setObjectName("ghostButton")
                    button.clicked.connect(slot)
                    box_row.addWidget(button)
                lay.addLayout(box_row)

            new_row = QHBoxLayout()
            add_box = QPushButton("+ New box")
            # clicked() has an optional `checked` bool.  A lambda whose only
            # argument has a default is still treated as accepting that bool,
            # so `d` used to be overwritten with False and boxes were saved
            # under a bogus "false" desktop instead of the real GUID.
            add_box.clicked.connect(
                lambda checked, d=desktop_id: self.new_group(d))
            new_row.addWidget(add_box)
            new_row.addStretch(1)
            lay.addLayout(new_row)
            layout.addWidget(card)

    def _exclusive_changed(self, desktop_id, variable, checked):
        variable.set(bool(checked))
        self.toggle_exclusive(desktop_id, variable)

    # -- shared page -------------------------------------------------------
    def build_shared_page(self, page):
        self._page_heading(page, tr("Κοινόχρηστα"),
                           tr("Αυτές οι συντομεύσεις μένουν ορατές σε κάθε εικονική επιφάνεια"))
        panel = self._panel()
        self.shared_list = QListWidget()
        self.shared_list.setSelectionMode(
            QListWidget.SelectionMode.ExtendedSelection)
        panel.layout().addWidget(self.shared_list, 1)
        row = QHBoxLayout()
        take = QPushButton(tr("Μεταφορά επιλεγμένων στην τρέχουσα επιφάνεια"))
        take.clicked.connect(self._take_shared)
        row.addWidget(take)
        refresh = QPushButton(tr("Ανανέωση"))
        refresh.setObjectName("ghostButton")
        refresh.clicked.connect(self.refresh_shared_page)
        row.addWidget(refresh)
        row.addStretch(1)
        panel.layout().addLayout(row)
        page.layout().addWidget(panel, 1)

    def refresh_shared_page(self):
        if not hasattr(self, "shared_list"):
            return
        self.shared_list.clear()
        for name in self.shared_items(self.current_id):
            self.shared_list.addItem(name)

    def _take_shared(self):
        if not self.current_id:
            return
        self.take_from_shared(self.current_id, _ListBox(self.shared_list))

    # -- options page ------------------------------------------------------
    def build_options_page(self, page):
        self._page_heading(page, tr("Ρυθμίσεις"),
                           tr("Συμπεριφορά του προγράμματος — οι αλλαγές αποθηκεύονται αμέσως"))
        appearance = self._panel(tr("Εμφάνιση"), tr("Χρωματικό θέμα αυτού του παραθύρου"))
        theme_row = QHBoxLayout()
        self.theme_combo = QComboBox()
        for key, label in (("dark", tr("Σκοτεινό — Fluent")),
                           ("light", tr("Φωτεινό — ημέρα")),
                           ("navy", tr("Ναυτικό — μπλε, βιολετί, πετρέλαιο")),
                           ("fluent", tr("Fluent — παστέλ Windows 11"))):
            self.theme_combo.addItem(label, key)
        index = self.theme_combo.findData(self.theme)
        if index >= 0:
            self.theme_combo.setCurrentIndex(index)
        self.theme_combo.currentIndexChanged.connect(self.on_theme_combo)
        theme_row.addWidget(self.theme_combo)
        theme_row.addStretch(1)
        appearance.layout().addLayout(theme_row)
        page.layout().addWidget(appearance)

        language = self._panel(tr("Γλώσσα"), tr("Γλώσσα του περιβάλλοντος"))
        language_row = QHBoxLayout()
        self.language_combo = QComboBox()
        for key, label in (("el", tr("Ελληνικά")), ("en", "English")):
            self.language_combo.addItem(label, key)
        index = self.language_combo.findData(getattr(self, "language", "en"))
        if index >= 0:
            self.language_combo.setCurrentIndex(index)
        self.language_combo.setObjectName("languageCombo")
        self.language_combo.currentIndexChanged.connect(self.on_language_combo)
        language_row.addWidget(self.language_combo)
        language_row.addStretch(1)
        language.layout().addLayout(language_row)
        hint = QLabel(tr("Η αλλαγή γλώσσας εφαρμόζεται αμέσως."))
        hint.setObjectName("dimText")
        hint.setWordWrap(True)
        language.layout().addWidget(hint)
        page.layout().addWidget(language)

        options = self._panel(tr("Συμπεριφορά"))
        self.option_checks = {}
        for key, text, slot in (
                ("hide_bin", tr("Απόκρυψη Κάδου από την επιφάνεια"), self.on_toggle_hide_bin),
                ("groups_on", tr("Εμφάνιση κουτιών αντί για τα συνηθισμένα εικονίδια"),
                 self.on_toggle_groups),
                ("hide_icons", tr("Απόκρυψη συνηθισμένων εικονιδίων (μένουν μόνο τα κουτιά)"),
                 self.on_toggle_hide_icons),
                ("autoswitch", tr("Αυτόματη αλλαγή εικονιδίων με την αλλαγή επιφάνειας"),
                 self.on_toggle_autoswitch),
                ("startup", tr("Εκκίνηση με τα Windows (μόνο εικονίδιο στην περιοχή ειδοποιήσεων)"),
                 self.on_toggle_startup)):
            check = QCheckBox(text)
            check.setObjectName("optionCheck")
            variable = getattr(self, key)
            check.setChecked(variable.get())
            check.toggled.connect(
                lambda checked, v=variable, s=slot: self._option_changed(v, s, checked))
            options.layout().addWidget(check)
            self.option_checks[key] = check
        page.layout().addWidget(options)

        files = self._panel(tr("Αρχεία ρυθμίσεων"),
                            tr("Κράτα ένα αντίγραφο των πάντων και επανέφερέ το αργότερα"))
        row = QHBoxLayout()
        for text, slot in ((tr("Αποθήκευση σε αρχείο…"), self.save_settings_file),
                           (tr("Φόρτωση από αρχείο…"), self.load_settings_file),
                           (tr("Ανανέωση λιστών"), self.manual_refresh)):
            button = QPushButton(text)
            button.clicked.connect(slot)
            row.addWidget(button)
        row.addStretch(1)
        files.layout().addLayout(row)
        page.layout().addWidget(files)

        quit_panel = self._panel(tr("Έξοδος"))
        exit_row = QHBoxLayout()
        exit_button = QPushButton(tr("Έξοδος από το Desktop Switch"))
        exit_button.clicked.connect(self.quit_app)
        exit_row.addWidget(exit_button)
        exit_row.addStretch(1)
        quit_panel.layout().addLayout(exit_row)
        page.layout().addWidget(quit_panel)

    def _option_changed(self, variable, slot, checked):
        variable.set(bool(checked))
        slot()

    def refresh_options_page(self):
        if not hasattr(self, "option_checks"):
            return
        for key, check in self.option_checks.items():
            check.setChecked(getattr(self, key).get())

    # -- wallpaper page ----------------------------------------------------
    def build_wallpaper_page(self, page):
        self._page_heading(page, tr("Ταπετσαρία"),
                           tr("Μία εικόνα ανά οθόνη, ξεχωριστά για κάθε εικονική επιφάνεια αν θέλεις"))
        self.wp_banner = QLabel("")
        self.wp_banner.setObjectName("dimText")
        self.wp_banner.setWordWrap(True)
        page.layout().addWidget(self.wp_banner)

        processor = self._panel(
            tr("Επεξεργαστής"),
            tr("Το Desktop Switch εφαρμόζει τις εικόνες στην εκκίνηση και στην αλλαγή επιφάνειας"))
        self.wp_enabled = QCheckBox(tr("Διαχείριση ταπετσαριών από το Desktop Switch"))
        self.wp_enabled.setObjectName("optionCheck")
        self.wp_enabled.toggled.connect(self.on_wallpaper_enabled)
        processor.layout().addWidget(self.wp_enabled)
        style_row = QHBoxLayout()
        style_row.addWidget(QLabel(tr("Στυλ:")))
        self.wp_style_combo = QComboBox()
        for key, label in WALLPAPER_STYLES:
            self.wp_style_combo.addItem(label, key)
        self.wp_style_combo.currentIndexChanged.connect(self.on_wallpaper_style)
        style_row.addWidget(self.wp_style_combo)
        style_row.addStretch(1)
        processor.layout().addLayout(style_row)
        self.wp_per_desktop = QCheckBox(tr("Διαφορετική ταπετσαρία ανά εικονική επιφάνεια"))
        self.wp_per_desktop.setObjectName("optionCheck")
        self.wp_per_desktop.toggled.connect(self.on_wallpaper_per_desktop)
        processor.layout().addWidget(self.wp_per_desktop)
        target_row = QHBoxLayout()
        target_row.addWidget(QLabel(tr("Αλλαγές για:")))
        self.wp_target_combo = QComboBox()
        self.wp_target_combo.currentIndexChanged.connect(self.on_wallpaper_target)
        target_row.addWidget(self.wp_target_combo, 1)
        processor.layout().addLayout(target_row)
        self.wp_refresh_start = QCheckBox(tr("Ανανέωση εικόνων από URL κατά την εκκίνηση"))
        self.wp_refresh_start.setObjectName("optionCheck")
        self.wp_refresh_start.toggled.connect(self.on_wallpaper_refresh_start)
        processor.layout().addWidget(self.wp_refresh_start)
        hint = QLabel(tr("Κανονικά χρησιμοποιείται η τοπική κρυφή μνήμη, για γρήγορη εκκίνηση."))
        hint.setObjectName("dimText")
        hint.setWordWrap(True)
        processor.layout().addWidget(hint)
        self.wp_support_note = QLabel("")
        self.wp_support_note.setObjectName("dimText")
        self.wp_support_note.setWordWrap(True)
        processor.layout().addWidget(self.wp_support_note)
        self.wp_slideshow_warn = QLabel(
            tr("Ενεργή η παρουσίαση των Windows — τα Windows μπορεί να αντικαταστήσουν τις εικόνες."))
        self.wp_slideshow_warn.setObjectName("dimText")
        self.wp_slideshow_warn.setWordWrap(True)
        self.wp_slideshow_warn.setVisible(False)
        processor.layout().addWidget(self.wp_slideshow_warn)
        page.layout().addWidget(processor)

        self.wp_set_note = QLabel("")
        self.wp_set_note.setObjectName("dimText")
        self.wp_set_note.setWordWrap(True)
        page.layout().addWidget(self.wp_set_note)

        self.wp_cards_host = QWidget()
        self.wp_cards_host.setLayout(QVBoxLayout())
        self.wp_cards_host.layout().setContentsMargins(0, 0, 0, 0)
        self.wp_cards_host.layout().setSpacing(10)
        page.layout().addWidget(self.wp_cards_host, 1)

        actions = self._panel()
        row = QHBoxLayout()
        apply_button = QPushButton(tr("Εφαρμογή τώρα"))
        apply_button.clicked.connect(self.on_wallpaper_apply)
        cleanup_button = QPushButton(tr("Καθαρισμός αχρησιμοποίητων εικόνων"))
        cleanup_button.clicked.connect(self.on_wallpaper_cleanup)
        row.addWidget(apply_button)
        row.addWidget(cleanup_button)
        row.addStretch(1)
        actions.layout().addLayout(row)
        self.wp_action_status = QLabel("")
        self.wp_action_status.setObjectName("dimText")
        self.wp_action_status.setWordWrap(True)
        actions.layout().addWidget(self.wp_action_status)
        page.layout().addWidget(actions)

    def refresh_wallpaper_page(self):
        if not hasattr(self, "wp_cards_host"):
            return
        settings = self._wallpaper_settings()
        monitors = self._wallpaper_monitors()
        self.wp_banner.setText(
            tr("Χρήσιμο αν έχεις περισσότερες από μία οθόνες. ")
            + f"{tr('Εντοπίστηκαν')} {len(monitors)} {tr('οθόνες.')}")
        supported = wallpaper is not None
        if supported:
            try:
                supported = bool(wallpaper.supported())
            except Exception as exc:
                log("wallpaper support check failed: " + repr(exc))
                supported = False
        self.wp_support_note.setText(
            "" if supported else tr("Η διαχείριση ταπετσαριών δεν είναι διαθέσιμη σε αυτό το σύστημα."))
        self.wp_support_note.setVisible(not supported)
        slideshow = False
        if wallpaper is not None:
            try:
                slideshow = bool(wallpaper.slideshow_enabled())
            except Exception as exc:
                log("slideshow check failed: " + repr(exc))
        self.wp_slideshow_warn.setVisible(slideshow)

        self.wp_enabled.blockSignals(True)
        self.wp_enabled.setChecked(bool(settings.get("enabled")))
        self.wp_enabled.blockSignals(False)
        index = self.wp_style_combo.findData(settings.get("style"))
        if index < 0:
            index = self.wp_style_combo.findData("fill")
        self.wp_style_combo.blockSignals(True)
        self.wp_style_combo.setCurrentIndex(max(0, index))
        self.wp_style_combo.blockSignals(False)
        self.wp_per_desktop.blockSignals(True)
        self.wp_per_desktop.setChecked(bool(settings.get("per_desktop")))
        self.wp_per_desktop.blockSignals(False)
        self.wp_refresh_start.blockSignals(True)
        self.wp_refresh_start.setChecked(bool(settings.get("refresh_on_start")))
        self.wp_refresh_start.blockSignals(False)

        # Which virtual desktop's set is being edited?  Selecting a desktop
        # also turns on the per-desktop behaviour; '*' is the shared set.
        guids = [str(item) for item in getattr(self, "guids", [])]
        current_id = str(getattr(self, "current_id", "") or "")
        target = str(settings.get("target") or "*")
        if not settings.get("per_desktop"):
            target = "*"
        elif target != "*":
            match = next((guid for guid in guids if guid.lower() == target.lower()), None)
            target = match or str(self._wallpaper_desktop_id() or "*")
        if target != settings.get("target"):
            settings["target"] = target
            try:
                self.save()
            except Exception as exc:
                log("wallpaper target save failed: " + repr(exc))
        self._wp_target = target
        self.wp_target_combo.blockSignals(True)
        self.wp_target_combo.clear()
        self.wp_target_combo.addItem(tr("Όλες οι εικονικές επιφάνειες"), "*")
        for guid in guids:
            suffix = tr(" (τρέχουσα)") if guid.lower() == current_id.lower() else ""
            self.wp_target_combo.addItem(self.desktop_label(guid) + suffix, guid)
        index = self.wp_target_combo.findData(target)
        self.wp_target_combo.setCurrentIndex(max(0, index))
        self.wp_target_combo.blockSignals(False)

        set_key = self._wallpaper_set_key(settings)
        editing_current = self._wallpaper_editing_current(settings, set_key)
        if set_key == "*":
            label = tr("όλες τις εικονικές επιφάνειες")
        elif str(set_key).lower() == current_id.lower():
            label = self.desktop_label(set_key) + tr(" (αυτή η επιφάνεια)")
        else:
            label = self.desktop_label(set_key)
        note = tr("Επεξεργασία ταπετσαριών για ") + label + "."
        if set_key != "*" and str(set_key).lower() != current_id.lower():
            note += tr(" Θα εφαρμοστούν όταν μεταβείς σε αυτή την επιφάνεια.")
        self.wp_set_note.setText(note)

        active = {}
        # GetWallpaper reports the desktop the user is looking at.  Reading it
        # while another virtual desktop is being edited would show (and
        # preview) Desktop 1's image inside that other desktop's cards.
        if editing_current and wallpaper is not None:
            try:
                active = wallpaper.active_wallpapers() or {}
            except Exception as exc:
                log("active wallpaper read failed: " + repr(exc))
                active = {}
        if not isinstance(active, dict):
            active = {}
        entries = self._wallpaper_set()
        # An offscreen desktop with no set of its own uses the shared one;
        # show exactly what would be applied there (wallpaper.apply() does the
        # same fallback), never the image on the current desktop.
        shown_entries = (entries if editing_current else
                         self._wallpaper_effective_entries(settings, set_key))
        self._clear(self.wp_cards_host.layout())
        self._wp_cards = {}
        connected_keys = set()
        for info in monitors:
            monitor_key = self._wallpaper_key(info)
            if not monitor_key:
                continue
            matched_key, entry = self._wallpaper_entry_for(info, shown_entries)
            key = matched_key or monitor_key
            connected_keys.add(key)
            for candidate in (monitor_key, info.get("hwid"), info.get("device")):
                if candidate:
                    connected_keys.add(str(candidate))
            origin = ""
            if editing_current:
                active_path = ""
                for candidate in (key, monitor_key, info.get("hwid"), info.get("device")):
                    if candidate and active.get(str(candidate)):
                        active_path = str(active[str(candidate)])
                        break
            else:
                # Offscreen target: the card shows the image saved for that
                # virtual desktop, never the one displayed on this desktop.
                saved = str(entry.get("file") or "")
                active_path = saved if App._wallpaper_image_path(saved) else ""
                origin = self.desktop_label(set_key)
            self.wp_cards_host.layout().addWidget(
                self._wallpaper_card(key, info, entry, True, active_path, origin))
        for key, entry in shown_entries.items():
            if not key or key in connected_keys or not isinstance(entry, dict):
                continue
            info = {"key": key, "device": entry.get("device") or key,
                    "hwid": entry.get("hwid") or "", "label": entry.get("label") or "",
                    "width": 0, "height": 0}
            self.wp_cards_host.layout().addWidget(
                self._wallpaper_card(key, info, entry, False, ""))
        if not self._wp_cards:
            note = QLabel(tr("Δεν βρέθηκαν οθόνες. Σύνδεσε μια οθόνη ή επίλεξε αρχείο παρακάτω."))
            note.setObjectName("dimText")
            self.wp_cards_host.layout().addWidget(note)

    # -- wallpaper settings / cards ---------------------------------------
    def _wallpaper_settings(self):
        """Return a usable wallpaper section, repairing bad values in place."""
        settings = self.config.get("wallpapers")
        if not isinstance(settings, dict):
            settings = {}
            self.config["wallpapers"] = settings
        changed = False
        for key in ("enabled", "per_desktop", "refresh_on_start"):
            if not isinstance(settings.get(key), bool):
                settings[key] = False
                changed = True
        target = settings.get("target")
        if not isinstance(target, str) or not target.strip():
            settings["target"] = "*"
            changed = True
        style = str(settings.get("style") or "fill").lower()
        if style not in dict(WALLPAPER_STYLES):
            style = "fill"  # 'span' is deliberately not offered
        if settings.get("style") != style:
            settings["style"] = style
            changed = True
        sets = settings.get("sets")
        if not isinstance(sets, dict):
            settings["sets"] = {}
            changed = True
        if changed:
            try:
                self.save()
            except Exception as exc:
                log("wallpaper settings repair failed: " + repr(exc))
        return settings

    def _wallpaper_set_key(self, settings=None):
        settings = settings or self._wallpaper_settings()
        if settings.get("per_desktop"):
            target = str(settings.get("target") or "*")
            if target == "*":
                # Legacy configs can have per-desktop mode without an explicit
                # target: the shared set is what the combo shows, so use it.
                return "*"
            guids = [str(guid) for guid in getattr(self, "guids", [])]
            match = next((guid for guid in guids if guid.lower() == target.lower()), None)
            if match:
                return match
            desktop_id = self._wallpaper_desktop_id()
            if desktop_id:
                return str(desktop_id)
        return "*"

    def _wallpaper_editing_current(self, settings=None, set_key=None):
        """True when the edited set is the one visible on screen right now.

        GetWallpaper/SetWallpaper always refer to the active virtual desktop,
        never to the set selected in the combo.  A pinned desktop therefore
        must neither read nor write the live image while it is offscreen.
        """
        settings = settings or self._wallpaper_settings()
        if not settings.get("per_desktop"):
            return True
        key = str(set_key if set_key is not None
                  else self._wallpaper_set_key(settings))
        if key == "*":
            return True
        current = str(getattr(self, "current_id", "") or "")
        if not current:
            current = str(self._wallpaper_desktop_id() or "")
        return bool(current) and key.lower() == current.lower()

    def _wallpaper_set(self, create=False):
        settings = self._wallpaper_settings()
        sets = settings["sets"]
        key = self._wallpaper_set_key(settings)
        entries = sets.get(key)
        if not isinstance(entries, dict):
            if not create:
                return {}
            entries = {}
            sets[key] = entries
        return entries

    def _wallpaper_effective_entries(self, settings=None, set_key=None):
        """The set wallpaper.apply() would really use for this desktop.

        A specific desktop with no saved set inherits the shared ``"*"`` set,
        so its cards must show those images rather than an empty set.
        """
        settings = settings or self._wallpaper_settings()
        key = self._wallpaper_set_key(settings) if set_key is None else set_key
        sets = settings.get("sets")
        if not isinstance(sets, dict):
            return {}
        chosen = sets.get(key)
        if isinstance(chosen, dict):
            return chosen
        shared = sets.get("*")
        return shared if isinstance(shared, dict) else {}

    def _wallpaper_desktop_id(self):
        if getattr(self, "current_id", None):
            return self.current_id
        try:
            snapshot = read_virtual_desktops()
        except Exception as exc:
            log("virtual desktop read failed: " + repr(exc))
            return None
        if not snapshot:
            return None
        try:
            guids, index = snapshot
            return guids[index]
        except (TypeError, IndexError):
            return None

    def _wallpaper_monitors(self):
        if wallpaper is None:
            return []
        try:
            found = wallpaper.monitors_info() or []
        except Exception as exc:
            log("monitor enumeration failed: " + repr(exc))
            return []
        return [item for item in found if isinstance(item, dict)]

    def _wallpaper_monitor_signature(self):
        signature = []
        for info in self._wallpaper_monitors():
            signature.append((self._wallpaper_key(info),
                              info.get("width"), info.get("height"),
                              str(info.get("label") or "")))
        return sorted(signature)

    @staticmethod
    def _wallpaper_key(info):
        for candidate in (info.get("key"), info.get("hwid"), info.get("device")):
            if candidate:
                return str(candidate)
        return ""

    @staticmethod
    def _wallpaper_entry_for(info, entries):
        """Mirror the backend match order so cards show the effective entry."""
        for candidate in (info.get("key"), info.get("hwid"), info.get("device")):
            if candidate and str(candidate) in entries:
                if isinstance(entries[str(candidate)], dict):
                    return str(candidate), entries[str(candidate)]
        for key, entry in entries.items():
            if not isinstance(entry, dict):
                continue
            if info.get("hwid") and entry.get("hwid") == info.get("hwid"):
                return str(key), entry
            if info.get("device") and entry.get("device") == info.get("device"):
                return str(key), entry
        return "", {}

    def _wallpaper_info_for_key(self, key):
        for info in self._wallpaper_monitors():
            if self._wallpaper_key(info) == str(key):
                return info
        return {}

    @staticmethod
    def _wallpaper_image_path(file_name):
        """Resolve a wallpaper path (cached relative names included), or None."""
        if not file_name:
            return None
        try:
            path = Path(str(file_name)).expanduser()
        except Exception:
            return None
        if not path.is_absolute() and not path.is_file():
            try:
                path = Path(wallpaper.WALLPAPER_DIR) / path
            except Exception:
                path = Path(APP_DIR) / path
        try:
            return path if path.is_file() else None
        except Exception:
            return None

    def _wallpaper_preview(self, file_name, fallback=None):
        preview = QLabel()
        preview.setObjectName("wallpaperPreview")
        preview.setFixedSize(164, 94)
        preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = QPixmap()
        # The real, currently displayed image wins; the app's cached copy is
        # only a fallback (Spotlight paths can be temporary/unreadable).
        for candidate in (file_name, fallback):
            path = App._wallpaper_image_path(candidate)
            if path is None:
                continue
            pixmap = QPixmap(str(path))
            if not pixmap.isNull():
                break
            pixmap = QPixmap()
        if pixmap.isNull():
            preview.setText(tr("Χωρίς εικόνα"))
        else:
            preview.setPixmap(pixmap.scaled(
                160, 90, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
        return preview

    @staticmethod
    def _wallpaper_status(entry, connected, active_path="", origin=""):
        entry = entry if isinstance(entry, dict) else {}
        if not connected:
            return "Disconnected — settings kept"
        if active_path:
            try:
                active_name = Path(str(active_path)).name
            except Exception:
                active_name = str(active_path)
            cached = str(entry.get("file") or "")
            try:
                cached_name = Path(cached).name if cached else ""
            except Exception:
                cached_name = cached
            source = origin or ("Desktop Switch" if cached_name and
                                active_name.lower() == cached_name.lower() else "Windows")
            return f"Active: {active_name} ({source})"
        if origin:
            return "Not set for " + origin
        file_name = str(entry.get("file") or "")
        has_file = App._wallpaper_image_path(file_name) is not None
        if entry.get("kind") == "url" and entry.get("url"):
            return "Cached from URL" if has_file else "URL set — press Refresh from URL"
        if has_file:
            return "Cached"
        return "Ready"

    def _wallpaper_card(self, key, info, entry, connected, active_path="", origin=""):
        entry = entry if isinstance(entry, dict) else {}
        label = str(info.get("label") or entry.get("label") or
                    info.get("device") or key)
        device = str(info.get("device") or entry.get("device") or key)
        title = label if label == device else f"{label} · {device}"
        width, height = info.get("width"), info.get("height")
        if connected:
            subtitle = f"{width} × {height}" if width and height else device
        else:
            title = "Disconnected · " + title
            subtitle = "Settings kept — the monitor is not connected right now"
        panel = self._panel(title, subtitle)

        row = QHBoxLayout()
        row.addWidget(self._wallpaper_preview(active_path, entry.get("file")),
                      0, Qt.AlignmentFlag.AlignTop)
        side = QVBoxLayout()
        file_row = QHBoxLayout()
        choose = QPushButton(tr("Επιλογή αρχείου…"))
        choose.clicked.connect(
            lambda checked=False, k=key: self.on_wallpaper_choose_file(k))
        clear = QPushButton(tr("Καθαρισμός"))
        clear.clicked.connect(lambda checked=False, k=key: self.on_wallpaper_clear(k))
        file_row.addWidget(choose)
        file_row.addWidget(clear)
        file_row.addStretch(1)
        side.addLayout(file_row)
        url_row = QHBoxLayout()
        url_edit = QLineEdit(str(entry.get("url") or ""))
        url_edit.setPlaceholderText("https://example.com/wallpaper.jpg")
        url_edit.editingFinished.connect(
            lambda k=key, e=url_edit: self.on_wallpaper_url_edited(k, e.text()))
        download = QPushButton(tr("Λήψη"))
        download.clicked.connect(
            lambda checked=False, k=key: self.on_wallpaper_download(k))
        refresh = QPushButton(tr("Ανανέωση από URL"))
        refresh.clicked.connect(
            lambda checked=False, k=key: self.on_wallpaper_refresh_url(k))
        refresh.setVisible(entry.get("kind") == "url" and bool(entry.get("url")))
        url_row.addWidget(url_edit, 1)
        url_row.addWidget(download)
        url_row.addWidget(refresh)
        side.addLayout(url_row)
        status = QLabel(self._wallpaper_status(entry, connected, active_path, origin))
        status.setObjectName("dimText")
        status.setWordWrap(True)
        side.addWidget(status)
        row.addLayout(side, 1)
        panel.layout().addLayout(row)
        self._wp_cards[str(key)] = {"panel": panel, "status": status,
                                    "url": url_edit, "refresh": refresh}
        return panel

    def _wp_status(self, key, text):
        card = self._wp_cards.get(str(key))
        if card and card.get("status") is not None:
            card["status"].setText(text)

    # -- wallpaper handlers ------------------------------------------------
    def on_wallpaper_enabled(self, checked):
        settings = self._wallpaper_settings()
        settings["enabled"] = bool(checked)
        self.save()
        if settings["enabled"]:
            self.apply_wallpapers()
        else:
            self.wp_action_status.setText(tr("Η διαχείριση ταπετσαριών είναι ανενεργή."))

    def on_wallpaper_style(self, *_args):
        settings = self._wallpaper_settings()
        settings["style"] = str(self.wp_style_combo.currentData() or "fill")
        self.save()
        if settings.get("enabled") and wallpaper is not None:
            try:
                wallpaper.set_style(settings["style"])
            except Exception as exc:
                log("wallpaper style failed: " + repr(exc))
            self.apply_wallpapers()

    def on_wallpaper_target(self, *_args):
        combo = getattr(self, "wp_target_combo", None)
        if combo is None:
            return
        target = str(combo.currentData() or "*")
        settings = self._wallpaper_settings()
        settings["target"] = target
        settings["per_desktop"] = target != "*"
        self.save()
        self.wp_per_desktop.blockSignals(True)
        self.wp_per_desktop.setChecked(bool(settings["per_desktop"]))
        self.wp_per_desktop.blockSignals(False)
        self.refresh_wallpaper_page()
        label = ("all virtual desktops" if target == "*"
                 else self.desktop_label(target))
        self.wp_action_status.setText(tr("Επεξεργασία ταπετσαριών για ") + label + ".")

    def on_wallpaper_per_desktop(self, checked):
        settings = self._wallpaper_settings()
        settings["per_desktop"] = bool(checked)
        settings["target"] = (str(self._wallpaper_desktop_id() or "*")
                              if checked else "*")
        self.save()
        self.refresh_wallpaper_page()
        if settings.get("enabled"):
            self.apply_wallpapers()

    def on_wallpaper_refresh_start(self, checked):
        settings = self._wallpaper_settings()
        settings["refresh_on_start"] = bool(checked)
        self.save()

    def on_wallpaper_url_edited(self, key, text):
        url = str(text or "").strip()
        entries = self._wallpaper_set(create=True)
        entry = dict(entries.get(str(key)) or {})
        if entry.get("url") == url:
            return
        info = self._wallpaper_info_for_key(key)
        entry.setdefault("device", str(info.get("device") or key))
        entry.setdefault("hwid", str(info.get("hwid") or ""))
        entry.setdefault("label", str(info.get("label") or info.get("device") or key))
        entry.setdefault("kind", "file")
        entry["url"] = url
        entries[str(key)] = entry
        self.save()

    def on_wallpaper_choose_file(self, key):
        if wallpaper is None:
            self._wp_status(key, "Wallpaper support unavailable")
            return
        key = str(key)
        entries = self._wallpaper_set(create=True)
        try:
            start_dir = str(wallpaper.WALLPAPER_DIR)
        except Exception:
            start_dir = str(Path.home() / "Pictures")
        path = askopenfilename(title="Choose wallpaper…", initialdir=start_dir,
                               filetypes=[("Images", "*.jpg *.jpeg *.png *.bmp")],
                               parent=self.window)
        if not path:
            return
        try:
            imported = wallpaper.import_file(path) or {}
        except Exception as exc:
            log("wallpaper import failed: " + repr(exc))
            self._wp_status(key, "Failed: " + str(exc))
            return
        if not isinstance(imported, dict) or not imported.get("ok") or not imported.get("file"):
            message = imported.get("error") if isinstance(imported, dict) else "invalid image"
            self._wp_status(key, "Failed: " + str(message or "invalid image"))
            return
        info = self._wallpaper_info_for_key(key)
        entry = dict(entries.get(key) or {})
        entry.update({"device": str(info.get("device") or entry.get("device") or key),
                      "hwid": str(info.get("hwid") or entry.get("hwid") or ""),
                      "label": str(info.get("label") or entry.get("label") or
                                   info.get("device") or key),
                      "file": str(imported["file"]), "source": "file",
                      "url": "", "kind": "file"})
        entries[key] = entry
        self.save()
        if self._wallpaper_settings().get("enabled"):
            self.apply_wallpapers()
        if getattr(self, "current_page", None) == "wallpaper":
            self.refresh_wallpaper_page()
        else:
            self._wp_status(key, "Image cached")

    def on_wallpaper_download(self, key):
        key = str(key)
        card = self._wp_cards.get(key)
        url_edit = card.get("url") if card else None
        url = url_edit.text().strip() if url_edit is not None else ""
        entries = self._wallpaper_set(create=True)
        entry = dict(entries.get(key) or {})
        url = url or str(entry.get("url") or "").strip()
        if not url:
            self._wp_status(key, "Enter an image URL first.")
            return
        entry["url"] = url
        if entry.get("kind") != "url":
            entry["kind"] = "url"
            entry["source"] = "url"
        info = self._wallpaper_info_for_key(key)
        entry.setdefault("device", str(info.get("device") or key))
        entry.setdefault("hwid", str(info.get("hwid") or ""))
        entry.setdefault("label", str(info.get("label") or info.get("device") or key))
        entries[key] = entry
        self.save()
        self._wp_status(key, "Downloading…")
        self._wp_start_download(key, url)

    def on_wallpaper_refresh_url(self, key):
        key = str(key)
        entry = self._wallpaper_set().get(key) or {}
        url = str(entry.get("url") or "").strip() if isinstance(entry, dict) else ""
        if not url:
            self._wp_status(key, "No URL saved for this monitor.")
            return
        self._wp_status(key, "Refreshing from URL…")
        self._wp_start_download(key, url)

    def on_wallpaper_clear(self, key):
        key = str(key)
        entries = self._wallpaper_set()
        if key in entries:
            del entries[key]
            self.save()
            if self._wallpaper_settings().get("enabled"):
                self.apply_wallpapers()
        if getattr(self, "current_page", None) == "wallpaper":
            self.refresh_wallpaper_page()
        else:
            self._wp_status(key, "Cleared")

    def on_wallpaper_apply(self):
        settings = self._wallpaper_settings()
        target = self._wallpaper_set_key(settings)
        if (settings.get("per_desktop") and target != "*" and
                str(target).lower() != str(getattr(self, "current_id", "") or "").lower()):
            self.wp_action_status.setText(
                "Saved for " + self.desktop_label(target) +
                ". It will be applied when you switch to that desktop.")
            return
        result = self.apply_wallpapers()
        if result is None:
            reason = ("Wallpaper management is off." if not self._wallpaper_settings().get("enabled")
                      else "Nothing could be applied.")
            self.wp_action_status.setText(reason)
            return
        applied = len(result.get("applied") or [])
        errors = result.get("errors") or []
        text = f"Applied {applied} monitor(s)."
        if errors:
            text += " Errors: " + "; ".join(str(item) for item in errors[:2])
        self.wp_action_status.setText(text)

    def on_wallpaper_cleanup(self):
        if wallpaper is None:
            self.wp_action_status.setText(tr("Η διαχείριση ταπετσαριών δεν είναι διαθέσιμη."))
            return
        try:
            removed = wallpaper.cleanup_unused(self.config)
        except Exception as exc:
            log("wallpaper cleanup failed: " + repr(exc))
            self.wp_action_status.setText(tr("Ο καθαρισμός απέτυχε: ") + str(exc))
            return
        self.wp_action_status.setText(
            f"{tr('Αφαιρέθηκαν')} {removed} {tr('αχρησιμοποίητες εικόνες.')}")
        if getattr(self, "current_page", None) == "wallpaper":
            self.refresh_wallpaper_page()

    # -- wallpaper application / downloads ---------------------------------
    def apply_wallpapers(self, startup=False):
        settings = self._wallpaper_settings()
        if not settings.get("enabled") or wallpaper is None:
            return None
        if not self._wallpaper_editing_current(settings):
            # A file/URL choice, Clear or Apply on a pinned desktop saves the
            # images but must not replace the wallpaper on the desktop we are
            # looking at.  It is applied when the user switches to that VD.
            target = self._wallpaper_set_key(settings)
            status = getattr(self, "wp_action_status", None)
            if status is not None:
                status.setText(tr("Αποθηκεύτηκε για ") + self.desktop_label(target) +
                               tr(". Θα εφαρμοστεί όταν μεταβείς σε αυτή την επιφάνεια."))
            if (getattr(self, "current_page", None) == "wallpaper" and
                    not getattr(self, "_exiting", False)):
                try:
                    self.refresh_wallpaper_page()
                except Exception as exc:
                    log("wallpaper offscreen refresh failed: " + repr(exc))
            return None
        desktop_id = None
        if settings.get("per_desktop"):
            desktop_id = self._wallpaper_set_key(settings)
            if desktop_id == "*":
                desktop_id = self._wallpaper_desktop_id()
        try:
            # wallpaper.apply() sets the style itself; no extra COM work here.
            result = wallpaper.apply(self.config, desktop_id)
            if not isinstance(result, dict):
                result = {}
            core.refresh_taskview()
        except Exception as exc:
            log("wallpaper apply failed: " + repr(exc))
            return None
        if getattr(self, "current_page", None) == "wallpaper" and not getattr(self, "_exiting", False):
            try:
                self.refresh_wallpaper_page()
            except Exception as exc:
                log("wallpaper page refresh failed: " + repr(exc))
        return result

    def _wp_refresh_startup_urls(self):
        if not self._wallpaper_settings().get("refresh_on_start"):
            return
        for key, entry in list(self._wallpaper_set().items()):
            if not isinstance(entry, dict) or entry.get("kind") != "url":
                continue
            url = str(entry.get("url") or "").strip()
            if url:
                self._wp_start_download(str(key), url)

    def _wp_start_download(self, key, url):
        key = str(key)
        url = str(url or "").strip()
        if wallpaper is None or not url:
            self._wp_status(key, "Nothing to download.")
            return
        previous = self._wp_downloads.get(key)
        if previous:
            try:
                previous["thread"].requestInterruption()
                previous["thread"].quit()
            except Exception:
                pass
        import secrets
        token = secrets.token_hex(8)
        worker = WallpaperDownloadWorker(key, url, token)
        thread = QThread()
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.done.connect(self._wp_bridge.receive)
        worker.done.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(
            lambda k=key, w=worker, t=thread, tok=token: self._wp_forget_download(k, w, t, tok))
        self._wp_downloads[key] = {"worker": worker, "thread": thread, "token": token}
        thread.start()

    def _wp_forget_download(self, key, worker, thread, token):
        current = self._wp_downloads.get(key)
        if current and current.get("token") == token:
            self._wp_downloads.pop(key, None)

    def _on_wallpaper_download(self, key, result):
        if getattr(self, "_exiting", False):
            return
        key = str(key)
        result = result if isinstance(result, dict) else {}
        current = self._wp_downloads.get(key)
        token = result.get("_wp_token")
        if current is not None and token is not None and current.get("token") != token:
            return  # a newer request superseded this one
        if not result.get("ok") or not result.get("file"):
            message = result.get("error") or "unknown error"
            self._wp_status(key, "Failed: " + str(message))
            return
        entries = self._wallpaper_set(create=True)
        old = dict(entries.get(key) or {})
        info = self._wallpaper_info_for_key(key)
        entries[key] = {
            "device": str(info.get("device") or old.get("device") or key),
            "hwid": str(info.get("hwid") or old.get("hwid") or ""),
            "label": str(info.get("label") or old.get("label") or
                         info.get("device") or key),
            "file": str(result["file"]),
            "source": "url",
            "url": str(result.get("url") or old.get("url") or ""),
            "kind": "url",
        }
        self.save()
        self._wp_status(key, "Downloaded and cached")
        if self._wallpaper_settings().get("enabled"):
            self.apply_wallpapers()
        if getattr(self, "current_page", None) == "wallpaper":
            self.refresh_wallpaper_page()

    # -- info page ---------------------------------------------------------
    def build_info_page(self, page):
        self._page_heading(page, tr("Σχετικά με το Desktop Switch"),
                           COPYRIGHT)
        panel = self._panel()
        text = QTextBrowser()
        text.setPlainText(info_text())
        panel.layout().addWidget(text, 1)
        row = QHBoxLayout()
        mail = QPushButton(tr("Γράψε στον δημιουργό"))
        mail.clicked.connect(self.show_mail_form)
        row.addWidget(mail)
        row.addStretch(1)
        panel.layout().addLayout(row)
        page.layout().addWidget(panel, 1)

    # -- infrastructure ---------------------------------------------------
    def _guard(self, fn):
        """Deferred callbacks must be no-ops once shutdown has started."""
        def wrapped(*args, **kwargs):
            if getattr(self, "_exiting", False):
                return
            return fn(*args, **kwargs)
        return wrapped

    def _launch_watchdog(self):
        """Start the crash guardian once the boxes are on screen.

        Launching the packaged watchdog can stall for seconds while Windows
        scans the new executables, so it runs on a tiny background thread and
        never blocks the UI or the first paint.
        """
        if getattr(self, "_watchdog_started", False):
            return
        self._watchdog_started = True

        def work():
            core.start_watchdog()
            self._phase("watchdog started")

        threading.Thread(target=work, name="watchdog-launch", daemon=True).start()

    def _startup_sync(self):
        """Slow startup work, run once after the boxes have painted."""
        if getattr(self, "_exiting", False):
            return
        self._launch_watchdog()
        self._phase("deferred sync begin")
        try:
            self.apply_current()
        except Exception:
            log("startup icon sync failed:\n" + traceback.format_exc())
        self._phase("deferred icon sync done")
        # Wallpapers must also be applied on --autostart, where no window is
        # shown.  This is a pure config + COM apply, never a UI dialog.
        try:
            self._wp_monitor_signature = self._wallpaper_monitor_signature()
            self.apply_wallpapers(startup=True)
        except Exception as exc:
            log("startup wallpaper apply failed: " + repr(exc))
        try:
            if self._wallpaper_settings().get("refresh_on_start"):
                QTimer.singleShot(1500, self._guard(self._wp_refresh_startup_urls))
        except Exception as exc:
            log("startup wallpaper refresh failed: " + repr(exc))
        self._phase("deferred startup complete")

    def pump(self):
        if getattr(self, "_exiting", False):
            return
        while True:
            try:
                kind, payload = self.events.get_nowait()
            except queue.Empty:
                break
            try:
                if kind == "desktop":
                    if getattr(self, "_menu_open", False):
                        continue
                    previous_id = getattr(self, "current_id", None)
                    guids, index, desktop_id = payload
                    changed = False
                    if guids != self.guids:
                        self.guids = guids
                        self.current_id = desktop_id
                        changed = True
                        if configure_new_desktops(self.config, guids):
                            self.save()
                        # Hide boxes from the desktop we just left immediately;
                        # Qt windows are visible on every virtual desktop until
                        # we move them, so doing this after wallpaper work lets
                        # the old boxes flash on the new desktop.
                        self.show_groups()
                        self.rebuild_tabs()
                    elif desktop_id != self.current_id:
                        self.current_id = desktop_id
                        changed = True
                        self.show_groups()
                        self.rebuild_tabs()
                    try:
                        settings = self._wallpaper_settings()
                        # A target that was following the desktop we left
                        # follows us to the new one; a pinned desktop stays.
                        if (settings.get("per_desktop") and previous_id and desktop_id and
                                str(settings.get("target") or "*").lower()
                                == str(previous_id).lower()):
                            settings["target"] = desktop_id
                            self._wp_target = desktop_id
                            self.save()
                        target = self._wallpaper_set_key(settings)
                        if (settings.get("enabled") and settings.get("per_desktop") and
                                (target == "*" or
                                 str(target).lower() == str(desktop_id or "").lower())):
                            self.apply_wallpapers()
                        if getattr(self, "current_page", None) == "wallpaper":
                            self.refresh_wallpaper_page()
                    except Exception:
                        log("wallpaper desktop switch failed:\n" + traceback.format_exc())
                    self.update_status()
                    if changed and self.autoswitch.get():
                        self.apply_current()
                    if changed:
                        self.show_groups()
            except Exception:
                log("desktop event failed:\n" + traceback.format_exc())
        # Snapshot only what is already queued; anything appended from the
        # tray thread after the snapshot stays for the next pump.
        pending = list(self.tray.pending)
        del self.tray.pending[:len(pending)]
        menu_seen = False
        for action in pending:
            try:
                if action == "show":
                    self.show_window()
                elif action == "menu":
                    if menu_seen or getattr(self, "_menu_open", False):
                        continue
                    menu_seen = True
                    self.show_menu()
                elif action == "taskbar_created":
                    self.tray.refresh_icon()
            except Exception:
                log("tray action failed:\n" + traceback.format_exc())
        if getattr(self, "_menu_open", False):
            # A nested QMenu loop is running; do not move files behind it.
            return
        self._ticks += 1
        if self._ticks % 20 == 0:
            try:
                signature = self._wallpaper_monitor_signature()
                if getattr(self, "_wp_monitor_signature", None) is None:
                    self._wp_monitor_signature = signature
                elif signature != self._wp_monitor_signature:
                    self._wp_monitor_signature = signature
                    if getattr(self, "current_page", None) == "wallpaper":
                        self.refresh_wallpaper_page()
                    if self._wallpaper_settings().get("enabled"):
                        self.apply_wallpapers()
            except Exception:
                log("wallpaper monitor check failed:\n" + traceback.format_exc())
            if (getattr(self, "current_page", None) == "wallpaper" and
                    wallpaper is not None and self._wallpaper_editing_current()):
                try:
                    active = wallpaper.active_wallpapers() or {}
                    items = active.items() if isinstance(active, dict) else ()
                    signature = sorted((str(k), str(v or "")) for k, v in items)
                    if getattr(self, "_wp_active_signature", None) is None:
                        self._wp_active_signature = signature
                    elif signature != self._wp_active_signature:
                        self._wp_active_signature = signature
                        self.refresh_wallpaper_page()
                except Exception:
                    log("wallpaper active image check failed:\n" + traceback.format_exc())
        if self._ticks % 100 == 0:
            try:
                self.autosave()
            except Exception:
                log("autosave failed:\n" + traceback.format_exc())
        if self._ticks % 40 == 0:
            try:
                self.auto_refresh()
            except Exception:
                log("auto refresh failed:\n" + traceback.format_exc())

    def _ensure_window(self):
        """Build the settings window the first time it is actually needed."""
        if getattr(self, "_ui_built", False) and getattr(self, "window", None) is not None:
            return
        self._phase("settings window build begin")
        self.window = MainWindow(self)
        self.build_ui()
        self._ui_built = True
        self.apply_theme(self.config.get("theme", self.theme or "dark"))
        self.restore_geometry()
        if getattr(self, "group_manager", None) is not None:
            try:
                self.group_manager.root = self.window
            except Exception:
                pass
        if getattr(self, "current_id", None):
            manager = getattr(self, "manager", None)
            if manager is not None:
                try:
                    manager.selected = self.current_id
                except Exception:
                    pass
            self._manager_selected_once = True
        self.update_status()
        self._phase("settings window build done")

    def show_window(self):
        if getattr(self, "window", None) is None:
            self._ensure_window()
        window = self.window
        if window.isMinimized():
            window.showNormal()
        else:
            window.show()
            window.raise_()
        window.activateWindow()
        if self.group_manager is not None:
            QTimer.singleShot(80, self._guard(self.group_manager.raise_boxes))
        window.raise_()
        window.activateWindow()

    def hide_window(self):
        if getattr(self, "window", None) is not None:
            self.window.hide()

    def _request_quit(self):
        """Exit from the tray menu, but only after the menu has closed."""
        self._quit_requested = True

    def show_menu(self):
        self._menu_open = True
        self._quit_requested = False
        try:
            point = QCursor.pos()
            try:
                self.tray.user32.SetForegroundWindow.argtypes = [wintypes.HWND]
                self.tray.user32.SetForegroundWindow(self.tray.hwnd)
            except Exception:
                pass
            menu = QMenu()
            menu.addAction(tr("Ρυθμίσεις"), self.show_window)
            menu.addSeparator()
            menu.addAction(tr("Έξοδος από το Desktop Switch"), self._request_quit)
            menu.exec(point)
        finally:
            self._menu_open = False
        if self._quit_requested:
            self.quit_app()

    def shutdown(self):
        """One idempotent cleanup path for Exit and for aboutToQuit."""
        if getattr(self, "_exiting", False):
            return
        self._exiting = True
        try:
            with self.busy:
                restore_all(self.config)
        except Exception as exc:
            log(f"restore on exit failed: {exc}")
        try:
            self.save()
        except Exception as exc:
            log(f"save on exit failed: {exc}")
        try:
            self._pump.stop()
        except Exception:
            pass
        if self.group_manager is not None:
            try:
                self.group_manager.shutdown()
            except Exception as exc:
                log(f"box shutdown failed: {exc}")
        if getattr(self, "_desk_click", None) is not None:
            try:
                self._desk_click.uninstall()
            except Exception:
                pass
        try:
            self.watcher.running = False
        except Exception:
            pass
        try:
            self.tray.remove()
        except Exception:
            pass
        for widget in QApplication.topLevelWidgets():
            try:
                if isinstance(widget, QMenu):
                    continue
                if widget.isVisible() and widget.isModal():
                    continue
                widget.hide()
            except Exception:
                pass
        # The clean flag is written only when everything above finished, so a
        # watchdog never mistakes a half-finished exit for a clean one.
        core.mark_clean_exit()

    def quit_app(self):
        self.shutdown()
        qt_app = QApplication.instance()
        if qt_app is None:
            return
        # Exit is usually chosen from the tray's QMenu: quit() inside that
        # nested native loop is not guaranteed to unwind it.  Post one quit
        # and keep a hard fallback (the clean-exit flag is already on disk,
        # so the watchdog will not mistake it for a crash).
        QTimer.singleShot(0, qt_app.quit)
        QTimer.singleShot(500, lambda: os._exit(0))

    def update_status(self):
        if getattr(self, "window", None) is None or not hasattr(self, "status"):
            return
        if not self.guids:
            text = "No virtual desktop information found - is this Windows 11?"
            pill = "● Unavailable"
            ok = False
        else:
            number = self.guids.index(self.current_id) + 1 if self.current_id in self.guids else 1
            auto = self.autoswitch.get()
            state = "switching icons automatically" if auto else "not switching (automatic mode off)"
            label = self.desktop_label(self.current_id)
            text = f"Running · you are on {label} ({number} of {len(self.guids)}) · {state}"
            pill = "● " + label + (" · auto" if auto else " · manual")
            ok = True
        self.status.setText(text)
        if hasattr(self, "status_pill"):
            self.status_pill.setText("●  " + pill.replace("● ", ""))
            self.status_pill.setProperty("ok", ok)
            self.status_pill.style().unpolish(self.status_pill)
            self.status_pill.style().polish(self.status_pill)

    def refresh_current(self, sync=False):
        if getattr(self, "_exiting", False):
            return
        snapshot = read_virtual_desktops()
        if not snapshot:
            self.update_status()
            return
        guids, index = snapshot
        self.guids = guids
        self.current_id = guids[index]
        if not getattr(self, "_manager_selected_once", False) and self.current_id:
            manager = getattr(self, "manager", None)
            if manager is not None:
                manager.selected = self.current_id
                self._manager_selected_once = True
        self.hide_icons.set(hide_icons_for(self.config, self.current_id))
        if hasattr(self, "option_checks") and "hide_icons" in self.option_checks:
            try:
                self.option_checks["hide_icons"].setChecked(self.hide_icons.get())
            except Exception:
                pass
        if sync:
            self.apply_current()
        self.show_groups()
        self.rebuild_tabs()
        self.update_status()

    def _signature_of(self, config):
        try:
            return _json.dumps(config, sort_keys=True, ensure_ascii=False)
        except (TypeError, ValueError):
            return ""

    def config_signature(self):
        return self._signature_of(self.config)

    def _config_file_mtime(self):
        try:
            return core.CONFIG_PATH.stat().st_mtime_ns
        except OSError:
            return None

    def save(self):
        """Write our config and remember the exact file version we wrote."""
        save_config(self.config)
        self._config_mtime = self._config_file_mtime()
        self._saved_snapshot = self.config_signature()

    def autosave(self):
        if getattr(self, "_exiting", False):
            return
        snapshot = self.config_signature()
        if snapshot and snapshot == getattr(self, "_saved_snapshot", None):
            return
        try:
            # Only an EXTERNAL edit changes the file behind our back.  Our own
            # in-memory changes must still be written even while config.json
            # is unchanged on disk.
            if self._config_file_mtime() != getattr(self, "_config_mtime", None):
                on_disk = core.load_config()
                self.config = on_disk
                self._saved_snapshot = self._signature_of(on_disk)
                self._config_mtime = self._config_file_mtime()
                log("config.json changed outside the app; reloaded it")
                return
            self.save()
        except Exception as exc:
            log("autosave failed: " + repr(exc))

    def apply_current(self):
        if not self.current_id:
            return
        with self.busy:
            if adopt_unplaced(self.config):
                self.save()
            sync_icons(self.config, self.current_id)
        try:
            core.refresh_taskview()
        except Exception:
            pass
        self.rebuild_tabs(keep_selection=True)
        self.hide_icons.set(hide_icons_for(self.config, self.current_id))

    # -- boxes -------------------------------------------------------------
    def _toggle_desk_egg(self):
        """Triple-click on the desktop: hide everything, then bring it back."""
        try:
            if self._desk_hidden:
                self._desk_hidden = False
                self.show_groups()
            else:
                self._desk_hidden = True
                set_desktop_icons_hidden(True)
                if self.group_manager is not None:
                    self.group_manager.hide_all()
        except Exception:
            pass

    def recover_crashed_icons(self):
        """Put icons back into their boxes after the watchdog rescued them.

        While Desktop Switch is down the watchdog returns every icon to the
        desktop.  On the next start we quietly re-place the ones that still
        belong to a configured box, so the user's layout survives the crash.
        """
        manager = self.group_manager
        if manager is None:
            return
        flag = getattr(core, "RECOVERED_FILE", None)
        if flag is None or not flag.exists():
            return
        try:
            flag.unlink()
        except Exception:
            pass
        homes = [p for p in (desktop_dir(), public_desktop_dir()) if p]
        moved = 0
        try:
            for groups in (self.config.get("groups") or {}).values():
                for group in groups or []:
                    folder = manager.folder / str(group.get("id"))
                    for name in group.get("items") or []:
                        if not name or name.startswith("::"):
                            continue
                        target = folder / name
                        if target.exists():
                            continue
                        for home in homes:
                            source = home / name
                            if not source.exists():
                                continue
                            try:
                                folder.mkdir(parents=True, exist_ok=True)
                                if settle(source, target):
                                    moved += 1
                            except OSError as exc:
                                log("could not re-place " + name + ": " + repr(exc))
                            break
        except Exception as exc:
            log("crash re-place failed: " + repr(exc))
        if moved:
            log("re-placed " + str(moved) + " icon(s) after crash recovery")

    def show_groups(self):
        # The three-click trick must survive desktop switches and refreshes.
        if getattr(self, "_desk_hidden", False):
            return
        if self.group_manager is None or not self.current_id:
            return
        self.group_manager.config = self.config
        if self.config.get("groups_on"):
            self.group_manager.show_for(self.current_id)
        else:
            self.group_manager.hide_all()
        set_desktop_icons_hidden(bool(self.config.get("groups_on")
                                      and hide_icons_for(self.config, self.current_id)))

    def prune_boxed_icons(self):
        boxed = set()
        for groups in self.config.get("groups", {}).values():
            for group in groups:
                boxed.update(group.get("items", []))
        changed = False
        for entries in self.config.get("profiles", {}).values():
            for name in list(entries):
                if name in boxed:
                    entries.remove(name)
                    changed = True
        if changed:
            self.save()

    def forget_from_profiles(self, name):
        changed = False
        for entries in self.config.get("profiles", {}).values():
            if name in entries:
                entries.remove(name)
                changed = True
        if changed:
            self.save()

    def on_icons_taken(self, names):
        changed = False
        for desktop_id, entries in self.config.get("profiles", {}).items():
            for name in list(entries):
                if name in names:
                    entries.remove(name)
                    changed = True
        if changed:
            self.save()
            self.rebuild_tabs(keep_selection=True)

    def on_icon_returned(self, name):
        if not self.current_id:
            return
        # A returned icon lives on this desktop now: make it the only owner so
        # the same name cannot appear twice in two profiles.
        for other, entries in self.config.get("profiles", {}).items():
            if other != self.current_id and name in entries:
                entries.remove(name)
        names = self.config.setdefault("profiles", {}).setdefault(self.current_id, [])
        if name not in names:
            names.append(name)
        self.save()
        self.rebuild_tabs(keep_selection=True)

    def on_groups_changed(self):
        if getattr(self, "_exiting", False):
            return
        self.save()
        if self.group_manager is not None:
            self.group_manager.config = self.config
            self.group_manager.refresh_current()
        else:
            self.show_groups()

    def on_toggle_groups(self):
        self.config["groups_on"] = bool(self.groups_on.get())
        self.save()
        self.show_groups()
        self.rebuild_tabs(keep_selection=True)

    def on_toggle_hide_icons(self):
        if not self.current_id:
            return
        raw = self.config.get("hide_icons", False)
        if not isinstance(raw, dict):
            raw = {}
        raw[self.current_id] = bool(self.hide_icons.get())
        self.config["hide_icons"] = raw
        self.save()
        self.show_groups()

    def manual_refresh(self):
        self._signature = self.desktop_signature()
        self.rebuild_tabs(keep_selection=True)
        self.update_status()

    # -- misc --------------------------------------------------------------
    def open_mail(self, subject=None, text=None):
        if text is None:
            text = self.config.get("mail_text") or default_mail_text()
        if subject is None:
            subject = "Desktop Switch"
        url = ("mailto:" + MAIL_TO
               + "?subject=" + urllib.parse.quote(subject)
               + "&body=" + urllib.parse.quote(text))
        try:
            webbrowser.open(url)
        except Exception as exc:
            showerror(APP_NAME, "The mail program could not be opened: " + str(exc))

    def show_mail_form(self):
        dialog = QDialog(self.window)
        dialog.setWindowTitle(APP_NAME + " - " + tr("Γράψε στον δημιουργό"))
        dialog.resize(560, 520)
        lay = QVBoxLayout(dialog)
        head = QLabel(tr("Στείλε μήνυμα στον δημιουργό"))
        head.setObjectName("cardTitle")
        lay.addWidget(head)
        sub = QLabel(tr("Συμπλήρωσε το όνομα και το email σου, διάλεξε κατηγορία "
                        "και πάτα Αποστολή. Το μήνυμα στέλνεται από εδώ και φτάνει "
                        "στο email του δημιουργού — σου απαντά στο δικό σου email."))
        sub.setObjectName("dimText")
        sub.setWordWrap(True)
        lay.addWidget(sub)
        lay.addWidget(QLabel(tr("Όνομα (προαιρετικό)")))
        sender_name = QLineEdit(self.config.get("mail_sender_name") or "")
        lay.addWidget(sender_name)
        lay.addWidget(QLabel(tr("Το email σου")))
        sender_email = QLineEdit(self.config.get("mail_sender_email") or "")
        lay.addWidget(sender_email)
        lay.addWidget(QLabel(tr("Κατηγορία")))
        category = QComboBox()
        category.addItems([tr(name) for name in MAIL_CATEGORIES])
        lay.addWidget(category)
        lay.addWidget(QLabel(tr("Θέμα (προαιρετικό)")))
        subject = QLineEdit()
        lay.addWidget(subject)
        lay.addWidget(QLabel(tr("Μήνυμα")))
        body = QTextEdit()
        body.setAcceptRichText(False)
        lay.addWidget(body, 1)
        row = QHBoxLayout()

        def send_mail():
            text = body.toPlainText().strip()
            if not text:
                showwarning(APP_NAME, tr("Γράψε πρώτα το μήνυμα."), dialog)
                return
            email = sender_email.text().strip()
            local, sep, domain = email.partition("@")
            if not sep or not local or "." not in domain or " " in email:
                showwarning(APP_NAME,
                            tr("Γράψε ένα σωστό email, για να μπορώ να σου απαντήσω."),
                            dialog)
                return
            cat = category.currentText()
            subj = subject.text().strip()
            title = "[" + cat + "] " + (subj if subj else APP_NAME + " " + APP_VERSION)
            name = sender_name.text().strip() or email
            self.config["mail_sender_name"] = sender_name.text().strip()
            self.config["mail_sender_email"] = email
            try:
                self.save()
            except Exception:
                pass
            payload = {"name": name, "email": email, "_subject": title,
                       "category": cat, "app_version": APP_VERSION,
                       "message": text}
            result = {}

            def worker():
                try:
                    req = urllib.request.Request(
                        MAIL_FORM_ENDPOINT,
                        data=json.dumps(payload).encode("utf-8"),
                        headers={"Content-Type": "application/json",
                                 "Accept": "application/json",
                                 "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; "
                                                "Win64; x64) AppleWebKit/537.36 "
                                                "(KHTML, like Gecko) Chrome/120.0 "
                                                "Safari/537.36"),
                                 "Origin": "https://formsubmit.co",
                                 "Referer": "https://formsubmit.co/"},
                        method="POST")
                    with urllib.request.urlopen(req, timeout=25) as resp:
                        result["status"] = resp.status
                        result["body"] = resp.read().decode("utf-8", "ignore")
                except Exception as exc:  # offline, HTTP error, ...
                    result["error"] = exc

            send.setEnabled(False)
            cancel.setEnabled(False)
            send.setText(tr("Αποστολή…"))
            threading.Thread(target=worker, daemon=True).start()
            timer = QTimer(dialog)
            timer.setInterval(200)

            def poll():
                if "status" not in result and "error" not in result:
                    return
                timer.stop()
                sent = False
                if result.get("status") == 200:
                    try:
                        sent = str(json.loads(
                            result.get("body") or "{}").get("success")).lower() == "true"
                    except Exception:
                        sent = False
                if sent:
                    log("mail form sent: " + title)
                    showinfo(APP_NAME, tr("Το μήνυμα στάλθηκε. Ευχαριστώ!"), dialog)
                    dialog.accept()
                    return
                err = result.get("error")
                log("mail form send failed: " + str(err))
                full = (tr("Κατηγορία: ") + cat + chr(10)
                        + tr("Έκδοση ") + APP_VERSION + chr(10) + chr(10) + text)
                if askyesno(APP_NAME,
                            tr("Η αποστολή απέτυχε. ")
                            + tr("Να ανοίξει το πρόγραμμα email σου με έτοιμο το μήνυμα;"),
                            dialog):
                    self.open_mail(subject=title, text=full)
                    dialog.accept()

            timer.timeout.connect(poll)
            timer.start()

        cancel = QPushButton(tr("Άκυρο"))
        cancel.clicked.connect(dialog.reject)
        send = QPushButton(tr("Αποστολή"))
        send.clicked.connect(send_mail)
        row.addStretch(1)
        row.addWidget(cancel)
        row.addWidget(send)
        lay.addLayout(row)
        dialog.exec()

    def duplicates(self):
        folder = duplicates_dir()
        try:
            return sorted(path for path in folder.iterdir() if path.is_file()) \
                if folder.is_dir() else []
        except OSError:
            return []

    def update_duplicates_button(self):
        try:
            count = len(self.duplicates())
            self.duplicates_button.setText((tr("Αντίγραφα (%d)") % count) if count else tr("Αντίγραφα"))
        except AttributeError:
            pass

    def show_duplicates(self):
        dialog = QDialog(self.window)
        dialog.setWindowTitle(APP_NAME + " - duplicates put aside")
        dialog.resize(560, 420)
        lay = QVBoxLayout(dialog)
        head = QLabel(tr("Στην άκρη στο profiles\\_duplicates"))
        head.setObjectName("cardTitle")
        lay.addWidget(head)
        sub = QLabel(tr("Ένα δεύτερο εικονίδιο με το ίδιο όνομα μπήκε εδώ αντί να ")
                     + tr("γίνει «όνομα (2)»."))
        sub.setObjectName("dimText")
        sub.setWordWrap(True)
        lay.addWidget(sub)
        listed = QListWidget()
        listed.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        lay.addWidget(listed, 1)
        row = QHBoxLayout()

        def fill():
            listed.clear()
            for path in self.duplicates():
                listed.addItem(path.name)
            self.update_duplicates_button()

        def chosen():
            paths = self.duplicates()
            return [paths[i.item] for i in listed.selectedItems() if i.item < len(paths)]

        def put_back():
            picked = chosen()
            if not picked:
                return
            moved = 0
            for path in picked:
                if _move(path, _unique(desktop_dir() / path.name)):
                    moved += 1
            refresh_desktop()
            self.rebuild_tabs(keep_selection=True)
            fill()
            log(f"put {moved} duplicate icon(s) back on the desktop")

        def delete():
            picked = chosen()
            if not picked:
                return
            if not askyesno(APP_NAME, tr("Οριστική διαγραφή ") + str(len(picked)) + tr(" αρχείων;")
                            + chr(10) * 2 + tr("Δεν μπορεί να αναιρεθεί."), dialog):
                return
            for path in picked:
                try:
                    path.unlink()
                except OSError as exc:
                    log("could not delete " + path.name + ": " + repr(exc))
            fill()

        def open_folder():
            try:
                os.startfile(str(duplicates_dir()))
            except OSError:
                pass

        for text, slot in ((tr("Επαναφορά στην επιφάνεια"), put_back),
                           (tr("Άνοιγμα φακέλου"), open_folder),
                           (tr("Διαγραφή…"), delete)):
            button = QPushButton(text)
            button.clicked.connect(slot)
            row.addWidget(button)
        lay.addLayout(row)
        fill()
        dialog.exec()

    def pick_color(self, initial):
        return askcolor(initial, "Colour of the box", self.window)[1] or initial

    def release_group_icons(self, group):
        if desktop_groups is None:
            return []
        moved = desktop_groups.release_group(
            group, APP_DIR / "groups" / group["id"], desktop_dir())
        if not moved:
            return []
        current = self.current_id
        if current:
            for other_id, names in self.config["profiles"].items():
                if other_id != current:
                    for name in list(names):
                        if name in moved:
                            names.remove(name)
            mine = self.config["profiles"].setdefault(current, [])
            for name in moved:
                if name not in mine:
                    mine.append(name)
            self.save()
        log("box " + str(group.get("name")) + " released " + str(len(moved)) + " icon(s)")
        with self.busy:
            sync_icons(self.config, current or "")
        self._signature = self.desktop_signature()
        return moved

    def selected_group(self, desktop_id, box):
        selection = box.curselection()
        groups = self.config["groups"].get(desktop_id, [])
        if not selection or selection[0] >= len(groups):
            return None
        return groups[selection[0]]

    def ask_box_target(self, source_id, verb):
        chosen = []
        menu = QMenu(self.window)
        for target_id in self.guids:
            if target_id == source_id:
                continue
            menu.addAction(self.desktop_label(target_id),
                           lambda checked=False, t=target_id: chosen.append(t))
        if not chosen and menu.actions():
            menu.exec(QCursor.pos())
        return chosen[0] if chosen else None

    def move_group_prompt(self, desktop_id, box):
        group = self.selected_group(desktop_id, box)
        if not group:
            showinfo(APP_NAME, tr("Επίλεξε πρώτα ένα κουτί από τη λίστα."))
            return
        target = self.ask_box_target(desktop_id, "Move")
        if target:
            self.move_group(desktop_id, group, target)

    def duplicate_group_prompt(self, desktop_id, box):
        group = self.selected_group(desktop_id, box)
        if not group:
            showinfo(APP_NAME, tr("Επίλεξε πρώτα ένα κουτί από τη λίστα."))
            return
        target = self.ask_box_target(desktop_id, "Duplicate")
        if target:
            self.duplicate_group(desktop_id, group, target)

    def move_group(self, desktop_id, group, target_id):
        if target_id == desktop_id:
            return
        groups = self.config.setdefault("groups", {})
        source = groups.get(desktop_id, [])
        if group not in source:
            return
        source.remove(group)
        groups.setdefault(target_id, []).append(group)
        self.save()
        self.on_groups_changed()
        self.rebuild_tabs(keep_selection=True)
        log("moved box " + str(group.get("name")) + " to " + self.desktop_label(target_id))

    def duplicate_group(self, desktop_id, group, target_id):
        groups = self.config.setdefault("groups", {})
        if group not in groups.get(desktop_id, []):
            return
        new_id = uuid.uuid4().hex[:10]
        source_folder = APP_DIR / "groups" / str(group.get("id"))
        target_folder = APP_DIR / "groups" / new_id
        target_folder.mkdir(parents=True, exist_ok=True)
        for item in source_folder.iterdir():
            if item.is_file():
                try:
                    shutil.copy2(item, target_folder / item.name)
                except OSError as exc:
                    log("box copy failed for " + item.name + ": " + repr(exc))
        copy = dict(group)
        copy["id"] = new_id
        copy["items"] = list(group.get("items", []))
        copy["x"] = int(group.get("x", 120)) + 24
        copy["y"] = int(group.get("y", 140)) + 24
        groups.setdefault(target_id, []).append(copy)
        self.save()
        self.on_groups_changed()
        self.rebuild_tabs(keep_selection=True)
        log("copied box " + str(group.get("name")) + " to " + self.desktop_label(target_id))

    def new_box_current(self):
        """Command-bar shortcut: create a box on the desktop being edited."""
        desktop_id = getattr(self, "current_id", None)
        if not desktop_id:
            desktop_id = getattr(getattr(self, "manager", None), "selected", None)
        if not desktop_id:
            showinfo(APP_NAME, tr("Δεν βρέθηκε ενεργή επιφάνεια."), self.window)
            return
        self.new_group(desktop_id)

    def new_group(self, desktop_id):
        name = askstring(APP_NAME, tr("Όνομα νέου κουτιού:"), "", self.window)

        if not name:
            return
        color = self.pick_color(desktop_groups.DEFAULT_COLOR)
        if color is None:
            return
        groups = self.config["groups"].setdefault(desktop_id, [])
        group_id = uuid.uuid4().hex[:10]
        (APP_DIR / "groups" / group_id).mkdir(parents=True, exist_ok=True)
        spot = desktop_groups.find_free_spot(
            groups, {"columns": 4, "size": 40, "items": []}) if desktop_groups else (90, 90)
        groups.append({"id": group_id, "name": name, "items": [], "x": spot[0],
                       "y": spot[1], "columns": 4, "color": color})
        self.on_groups_changed()
        self.rebuild_tabs(keep_selection=True)

    def rename_group(self, desktop_id, box):
        group = self.selected_group(desktop_id, box)
        if not group:
            return
        name = askstring(APP_NAME, tr("Νέο όνομα για το κουτί:"), group["name"], self.window)
        if not name:
            return
        group["name"] = name
        color = askcolor(group.get("color") or desktop_groups.DEFAULT_COLOR,
                         "Colour of the box", self.window)[1]
        if color:
            group["color"] = color
        self.on_groups_changed()
        self.rebuild_tabs(keep_selection=True)

    def delete_group(self, desktop_id, box):
        group = self.selected_group(desktop_id, box)
        if not group:
            return
        question = ("Delete the box " + repr(group["name"]) + "?"
                    + chr(10) + "The shortcuts inside stay in the groups folder.")
        if not askyesno(APP_NAME, question, self.window):
            return
        moved = self.release_group_icons(group)
        self.config["groups"][desktop_id].remove(group)
        if moved:
            showinfo(APP_NAME, str(len(moved)) + " icon(s) went back to the desktop.")
        self.on_groups_changed()
        self.rebuild_tabs(keep_selection=True)

    def add_group_icon(self, desktop_id, box):
        group = self.selected_group(desktop_id, box)
        if not group:
            groups = self.config.get("groups", {}).get(desktop_id, [])
            if len(groups) == 1:
                group = groups[0]
        if not group:
            showinfo(APP_NAME, tr("Επίλεξε πρώτα ένα κουτί από τη λίστα."))
            return
        chosen = askopenfilenames(title="Pick shortcuts for this box",
                                  initialdir=desktop_dir(),
                                  filetypes=[("Shortcuts", "*.lnk"),
                                             ("Internet shortcuts", "*.url"),
                                             ("All files", "*.*")])
        if not chosen:
            return
        folder = APP_DIR / "groups" / group["id"]
        folder.mkdir(parents=True, exist_ok=True)
        desktop_folders = (desktop_dir(), public_desktop_dir())
        for source in chosen:
            name = Path(source).name
            target = folder / name
            source_path = Path(source)
            from_desktop = source_path.parent in desktop_folders
            if not target.exists():
                try:
                    if from_desktop:
                        shutil.move(str(source), str(target))
                    else:
                        shutil.copy2(source, target)
                except OSError as exc:
                    log(f"could not move {name}: {exc}")
                    continue
            elif from_desktop:
                # Already in the box: take the desktop original away anyway.
                try:
                    source_path.unlink()
                    log(f"removed desktop original -> {name}")
                except OSError as exc:
                    log(f"could not remove desktop original {name}: {exc}")
            self.forget_from_profiles(name)
            if name not in group["items"]:
                group["items"].append(name)
        self.on_groups_changed()
        self.rebuild_tabs(keep_selection=True)

    def add_group_shell_icons(self, desktop_id, box):
        """Add/remove the Windows desktop icons (This PC, Recycle Bin, ...).

        These are virtual items (``::computer`` and friends), so they cannot be
        picked from the file dialog used by add_group_icon().
        """
        group = self.selected_group(desktop_id, box)
        if not group:
            groups = self.config.get("groups", {}).get(desktop_id, [])
            if len(groups) == 1:
                group = groups[0]
        if not group:
            showinfo(APP_NAME, tr("Επίλεξε πρώτα ένα κουτί από τη λίστα."))
            return
        items = group.setdefault("items", [])
        dialog = QDialog(self.window)
        dialog.setWindowTitle(tr("Εικονίδια Windows — ") + str(group.get("name", tr("κουτί"))))
        dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        lay = QVBoxLayout(dialog)
        lay.addWidget(QLabel(tr("Εικονίδια επιφάνειας Windows που φαίνονται σε αυτό το κουτί:")))
        checks = {}
        for key in SPECIAL_NAMES:
            check = QCheckBox(SPECIALS.get(key, key))
            check.setChecked(key in items)
            checks[key] = check
            lay.addWidget(check)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        lay.addWidget(buttons)
        dialog.raise_()
        dialog.activateWindow()
        dialog.setFocus()
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        changed = False
        for key, check in checks.items():
            if check.isChecked() and key not in items:
                items.append(key)
                set_shell_visible(key, False)
                changed = True
            elif not check.isChecked() and key in items:
                items.remove(key)
                set_shell_visible(key, True)
                changed = True
        if changed:
            self.on_groups_changed()
            self.rebuild_tabs(keep_selection=True)

    def add_to_box_dialog(self, box):
        chosen = askopenfilenames(
            title="Pick shortcuts for «" + box.group.get("name", "box") + "»",
            initialdir=desktop_dir(),
            filetypes=[("Shortcuts", "*.lnk"), ("Internet shortcuts", "*.url"),
                       ("All files", "*.*")])
        if chosen:
            box.add_files(list(chosen))

    def on_group_gear(self, box):
        group = box.group
        dialog = QDialog(self.window)
        dialog.setWindowTitle(tr("Κουτί: ") + group["name"])
        dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        lay = QGridLayout(dialog)
        lay.addWidget(QLabel(tr("Χρώμα")), 0, 0)
        swatch = QLabel()
        swatch.setFixedSize(80, 24)
        swatch.setStyleSheet(
            f"background: {group.get('color') or box.color}; border: 1px solid #888;")
        lay.addWidget(swatch, 0, 1)

        def choose_color():
            color = askcolor(group.get("color") or box.color, "Colour of the box", dialog)[1]
            if color:
                group["color"] = color
                swatch.setStyleSheet(f"background: {color}; border: 1px solid {self.PALETTES[self.theme]['line']}; border-radius: 6px;")
                self.group_manager.refresh_box(box)

        pick = QPushButton(tr("Επιλογή χρώματος…"))
        pick.clicked.connect(choose_color)
        lay.addWidget(pick, 0, 2)

        lay.addWidget(QLabel(tr("Μέγεθος εικονιδίων")), 1, 0)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(24, 72)
        slider.setValue(int(group.get("size", 40)))
        slider.setFixedWidth(220)
        size_label = QLabel(str(slider.value()))

        def change_size(value):
            group["size"] = int(value)
            size_label.setText(str(value))
            self.group_manager.fit_box(box)

        slider.valueChanged.connect(change_size)
        lay.addWidget(slider, 1, 1)
        lay.addWidget(size_label, 1, 2)

        lay.addWidget(QLabel(tr("Απόσταση εικονιδίων")), 2, 0)
        gap_slider = QSlider(Qt.Orientation.Horizontal)
        gap_slider.setRange(0, 40)
        gap_slider.setValue(int(group.get("gap", 8)))
        gap_slider.setFixedWidth(220)
        gap_label = QLabel(str(gap_slider.value()))

        def change_gap(value):
            group["gap"] = int(value)
            gap_label.setText(str(value))
            self.group_manager.fit_box(box)

        gap_slider.valueChanged.connect(change_gap)
        lay.addWidget(gap_slider, 2, 1)
        lay.addWidget(gap_label, 2, 2)

        def delete_box():
            if not askyesno(APP_NAME,
                            "Delete the box " + repr(group.get("name")) + "?"
                            + chr(10) + "The icons inside go back to the desktop you are on.",
                            dialog):
                return
            dialog.accept()
            self.on_group_delete_from_box(box, ask=False)

        remove = QPushButton(tr("Διαγραφή αυτού του κουτιού"))
        remove.clicked.connect(delete_box)
        lay.addWidget(remove, 3, 0, 1, 2)
        done = QPushButton(tr("Τέλος"))
        done.clicked.connect(dialog.accept)
        done.setDefault(True)
        lay.addWidget(done, 3, 2)
        dialog.finished.connect(lambda: self.save())
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        # The main window is hidden at tray startup, so a modal child can end
        # up without keyboard focus and Escape never reaches it.  Claim focus
        # explicitly before entering the modal loop.
        dialog.raise_()
        dialog.activateWindow()
        dialog.setFocus()
        dialog.exec()

    def on_group_delete_from_box(self, box, ask=True):
        group = box.group
        if ask and not askyesno(APP_NAME, "Remove the box " + repr(group.get("name")) + "?",
                                self.window):
            return
        moved = self.release_group_icons(group)
        for desktop_id, groups in list(self.config["groups"].items()):
            if group in groups:
                groups.remove(group)
                break
        self.on_groups_changed()
        if moved:
            showinfo(APP_NAME, str(len(moved)) + " icon(s) went back to the desktop.")
        self.rebuild_tabs(keep_selection=True)

    def on_group_menu(self, box, name, event):
        group_id = box.group.get("id")
        point = QPoint(getattr(event, "x_root", 0), getattr(event, "y_root", 0))
        try:
            remove_cb = lambda: QTimer.singleShot(
                80, self._guard(lambda: self.remove_group_item_by_id(group_id, name)))
            # Shell namespace items ("::computer", "::recycle", ...) go
            # through the same native menu route as files.  The desktop
            # folder parses the "::{CLSID}" form (see shellicons.SHELL_ITEMS),
            # not the short aliases the boxes store.
            target = (shellicons.SHELL_ITEMS.get(str(name), str(name))
                      if str(name).startswith("::") else box.folder / name)
            if shellmenu.show_context_menu(target, int(box.hwnd),
                                           point.x(), point.y(),
                                           tr("Αφαίρεση από αυτό το κουτί"), remove_cb):
                # A shell command may have renamed/deleted the shortcut.
                QTimer.singleShot(0, self._guard(box.manager.settings_changed))
                return
            log("native menu unavailable: " + str(getattr(shellmenu, "LAST_ERROR", "")))
        except Exception as exc:
            log("native box menu failed for " + str(name) + ": " + repr(exc))
        menu = QMenu()

        def do_open():
            try:
                if str(name).startswith("::"):
                    box.manager.open_shell(name)
                else:
                    box.manager.launch(box.folder / name)
            except Exception as exc:
                log("open from box menu failed for " + name + ": " + repr(exc))
                showerror(APP_NAME, "Could not open " + name + ":\n" + str(exc))

        def do_remove():
            self.remove_group_item_by_id(group_id, name)

        menu.addAction(tr("Άνοιγμα"), lambda: QTimer.singleShot(50, self._guard(do_open)))
        menu.addSeparator()
        menu.addAction(tr("Αφαίρεση από αυτό το κουτί"), lambda: QTimer.singleShot(80, self._guard(do_remove)))
        menu.exec(point)

    def remove_group_item_by_id(self, group_id, name):
        for groups in self.config.get("groups", {}).values():
            for group in groups:
                if group.get("id") == group_id:
                    self.remove_group_item(group, name)
                    return
        log("take out: box " + str(group_id) + " no longer exists, nothing to do")

    def remove_group_item(self, group, name):
        items = group.setdefault("items", [])
        desktop = desktop_dir()
        current = self.current_id or (self.guids[0] if self.guids else None)
        shown_as = name
        is_shell = str(name).startswith("::")
        if not is_shell:
            source = APP_DIR / "groups" / group["id"] / name
            if source.exists():
                try:
                    desktop.mkdir(parents=True, exist_ok=True)
                    destination = _unique(desktop / name)
                    shutil.move(str(source), str(destination))
                    shown_as = destination.name
                except OSError as exc:
                    log(f"could not put {name} back on the desktop: {exc}")
                    showerror(APP_NAME, "«" + name + "» could not go back to the desktop:"
                              + chr(10) + str(exc) + chr(10) * 2
                              + "It is still inside the box, nothing was changed.")
                    return
            else:
                log("take out: " + name + " was no longer in the box folder")
        if name in items:
            items.remove(name)
        if not is_shell and current:
            mine = self.config.setdefault("profiles", {}).setdefault(current, [])
            if shown_as not in mine:
                mine.append(shown_as)
        self.save()
        if self.group_manager is not None:
            try:
                self.group_manager.forget_photos(group.get("id"))
                self.group_manager.config = self.config
                self.group_manager.refresh_current()
            except Exception as exc:
                log("box repaint failed: " + repr(exc))
        try:
            self.rebuild_tabs(keep_selection=True)
        except Exception as exc:
            log("list repaint failed: " + repr(exc))
        log("took " + name + " out of box " + str(group.get("name")))

    # -- tabs / repaint ----------------------------------------------------
    def desktop_label(self, desktop_id):
        if desktop_id not in self.guids:
            return "Closed desktop"
        number = self.guids.index(desktop_id) + 1
        name = read_virtual_desktop_names().get(str(desktop_id).strip("{}").upper())
        return name if name else f"Desktop {number}"

    def rebuild_pages(self, keep_selection=True):
        if not getattr(self, "_ui_built", False):
            return
        if self.manager is not None:
            self.manager.refresh()
        if getattr(self, "desktop_cards", None) is not None:
            self.refresh_desktops_page()
        if getattr(self, "shared_list", None) is not None:
            self.refresh_shared_page()
        self.update_duplicates_button()

    def rebuild_tabs(self, keep_selection=False):
        self.rebuild_pages(keep_selection)

    def highlight_current(self):
        if getattr(self, "current_page", None):
            self.set_page(self.current_page)

    # -- theme / geometry --------------------------------------------------
    def apply_theme(self, name=None, save=False):
        if name in self.PALETTES:
            self.theme = name
        if getattr(self, "window", None) is None:
            if save:
                self.config["theme"] = self.theme
                self.save()
            return
        p = self.PALETTES.get(getattr(self, "theme", "dark"), self.PALETTES["dark"])
        hover_bg = p.get("hover", p["accent"])
        hover_ink = p.get("hover_ink", p["accent_ink"])
        soft_hover = p.get("hover", p["card2"])
        soft_ink = p.get("hover_ink", p["ink"])
        radius = p.get("radius", 10)
        panel_radius = p.get("panel_radius", 18)
        qss = f"""
            QWidget {{ font-family: 'Segoe UI Variable', 'Segoe UI'; font-size: 13px; }}
            QWidget#central {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                    stop:0 {p['bg']}, stop:0.5 {p['glass2']}, stop:1 {p['bg']});
                color: {p['ink']};
            }}
            QWidget#workspaceShell, QWidget#workArea {{ background: transparent; }}
            QFrame#topBar {{
                background: {p['glass_fill2']};
                border-bottom: 1px solid {p['glass_edge']};
            }}
            QLabel#brandMark {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 {p['accent']}, stop:1 {p['accent2']});
                color: {p['accent_ink']}; border-radius: 10px;
                font-size: 13px; font-weight: 700;
            }}
            QLabel#appTitle {{ color: {p['ink']}; font-size: 16px; font-weight: 700; }}
            QLabel#subTitle {{ color: {p['dim']}; font-size: 11px; }}
            QLabel#linkText {{ color: {p['accent2']}; background: transparent; font-size: 12px; }}
            QLabel#statusPill {{
                background: {p['card2']}; color: {p['ink']};
                border: 1px solid {p['good']}; border-radius: 14px;
                padding: 5px 12px; font-size: 11px; font-weight: 700;
            }}
            QLabel#statusPill[ok="true"] {{
                color: {p['ink']}; border-color: {p['good']};
                background: {p.get('ok_bg', 'rgba(52,211,153,0.08)')};
            }}
            QToolButton#topTool {{
                background: transparent; color: {p['dim']};
                border: 1px solid transparent; border-radius: 8px;
                min-width: 34px; min-height: 34px; font-size: 15px;
            }}
            QToolButton#topTool:hover {{
                background: {soft_hover}; color: {soft_ink}; border-color: {p['line']};
            }}
            QToolButton#topTool:pressed {{ background: {hover_bg}; color: {hover_ink}; }}
            QFrame#navRail {{
                background: {p['glass_fill']}; border-right: 1px solid {p['glass_edge']};
            }}
            QLabel#navHead {{
                color: {p['dim']}; font-size: 10px; font-weight: 700;
                padding: 6px 12px 8px 12px;
            }}
            QFrame#navButton {{
                background: {p.get('glass_fill', p['nav_item'])};
                border: 1px solid transparent; border-radius: 12px;
            }}
            QFrame#navButton:hover {{
                background: {soft_hover}; border-color: {p['glass_edge']};
            }}
            QFrame#navButton:focus {{ border-color: {p['accent']}; }}
            QFrame#navButton:pressed {{ background: {hover_bg}; }}
            QFrame#navButton[active="true"] {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                    stop:0 {p.get('glass_sheen', p['glass_fill2'])},
                    stop:1 {p.get('glass_glow', p['nav_active'])});
                border: 1px solid {p['accent']};
            }}
            QLabel#navIcon {{
                color: {p['dim']}; font-size: 18px; font-weight: 700;
            }}
            QLabel#navTitle {{
                color: {p.get('nav_item_ink', p['ink'])};
                font-size: 13px; font-weight: 700;
            }}
            QLabel#navHint {{
                color: {p.get('nav_item_dim', p['dim'])}; font-size: 10px;
            }}
            QLabel#navArrow {{
                color: {p['dim']}; font-size: 17px; min-width: 14px;
            }}
            QFrame#navButton[active="true"] QLabel#navIcon,
            QFrame#navButton[active="true"] QLabel#navTitle,
            QFrame#navButton[active="true"] QLabel#navArrow {{
                color: {p.get('nav_active_ink', p['ink'])};
            }}
            QFrame#navButton[active="true"] QLabel#navHint {{
                color: {p.get('nav_active_ink', p['ink'])};
            }}
            QFrame#navDivider {{ background: {p['line']}; margin: 8px 12px; }}
            QLabel#navNote {{
                color: {p['dim']}; font-size: 11px;
                padding: 10px 11px; background: {p['card']};
                border: 1px solid {p['line']}; border-radius: 10px;
            }}
            QLabel#navFoot {{
                color: {p['good']}; font-size: 11px; font-weight: 600;
                padding: 10px 11px 2px 11px;
            }}
            QFrame#commandBar {{
                background: {p['glass_fill2']}; border-bottom: 1px solid {p['glass_edge']};
            }}
            QLabel#commandCrumb {{ color: {p['dim']}; font-size: 12px; }}
            QLabel#commandTitle {{ color: {p['ink']}; font-size: 20px; font-weight: 800; }}
            QPushButton#commandButton {{
                background: {p['card2']}; color: {p['ink']};
                border: 1px solid {p['line']}; border-radius: 8px;
                padding: 7px 12px; font-size: 12px; font-weight: 600;
            }}
            QPushButton#commandButton:hover {{
                background: {soft_hover}; color: {soft_ink}; border-color: {p['accent']};
            }}
            QPushButton#commandButton[active="true"] {{
                background: {p.get('nav_active', '#3A2516')};
                color: {p.get('nav_active_ink', '#FFC38B')};
                border-color: {p['accent']};
            }}
            QPushButton#primaryButton {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {p['accent']}, stop:1 {p['accent2']});
                color: {p['accent_ink']}; border: 1px solid {p['accent']};
                border-radius: 8px; padding: 7px 13px; font-size: 12px; font-weight: 700;
            }}
            QPushButton#primaryButton:hover {{ background: {hover_bg}; color: {hover_ink}; }}
            QWidget#iconsPage, QWidget#desktopsPage, QWidget#sharedPage,
            QWidget#optionsPage, QWidget#wallpaperPage, QWidget#infoPage {{ background: transparent; }}
            QLabel#wallpaperPreview {{
                background: {p['field']}; border: 1px solid {p['line']};
                border-radius: 8px; color: {p['dim']}; font-size: 11px;
            }}
            QFrame#panel {{
                background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
                    stop:0 {p.get('glass_highlight', p['glass_fill2'])},
                    stop:0.5 {p['glass_fill2']},
                    stop:1 {p.get('glass_sheen', p['glass_fill'])});
                border: 1px solid {p['glass_edge']};
                border-top: 1px solid {p.get('panel_top', 'rgba(255,255,255,0.28)')};
                border-radius: {panel_radius}px;
            }}
            QFrame#panel[activeDesktop="true"] {{ border: 2px solid {p['good']}; }}
            QFrame#panel[editingTab="true"] {{ border: 2px solid {p['accent']}; }}
            QLabel#sectionTitle {{ color: {p['ink']}; font-size: 24px; font-weight: 700; }}
            QLabel#sectionSub {{ color: {p['dim']}; font-size: 12px; margin-bottom: 4px; }}
            QLabel#cardTitle {{ color: {p['ink']}; font-size: 15px; font-weight: 700; }}
            QLabel#accentTag {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {p['accent']}, stop:1 {p['accent2']});
                color: {p['accent_ink']}; border-radius: 10px;
                padding: 4px 10px; font-size: 11px; font-weight: 700;
            }}
            QLabel {{ color: {p['ink']}; }}
            QLabel#dimText {{ color: {p['dim']}; }}
            QPushButton {{
                background: {p['card2']}; color: {p['ink']};
                border: 1px solid {p['line']}; border-radius: {radius}px;
                padding: 9px 14px; font-size: 13px; font-weight: 600;
            }}
            QPushButton:hover {{
                background: {hover_bg}; color: {hover_ink}; border-color: {p['accent']};
            }}
            QPushButton#ghostButton {{ background: transparent; color: {p['dim']}; border-color: {p['line']}; }}
            QPushButton#ghostButton:hover {{ color: {p['ink']}; background: {p['card2']}; border-color: {p['accent']}; }}
            QPushButton#linkButton {{ background: transparent; border: 0; color: {p['accent2']}; font-weight: 600; }}
            QPushButton#linkButton:hover {{ color: {p['accent']}; }}
            QToolButton {{
                background: {p['card2']}; color: {p['ink']};
                border: 1px solid {p['line']}; border-radius: {radius}px;
                padding: 8px 10px; font-size: 13px;
            }}
            QToolButton:hover {{ background: {hover_bg}; color: {hover_ink}; border-color: {p['accent']}; }}
            QPushButton:pressed, QToolButton:pressed {{
                background: {hover_bg}; color: {hover_ink};
            }}
            QPushButton:focus, QToolButton:focus, QLineEdit:focus, QComboBox:focus {{
                border: 1px solid {p['accent']};
            }}
            QLineEdit {{
                background: {p.get('input_bg', p['glass'])}; color: {p['ink']};
                border: 1px solid {p['line']}; border-radius: {radius}px;
                padding: 10px 12px; font-size: 13px;
                selection-background-color: {p['accent']};
            }}
            QCheckBox {{ color: {p['ink']}; spacing: 10px; padding: 6px 0; font-size: 13px; }}
            QCheckBox::indicator {{
                width: 18px; height: 18px; border-radius: 5px;
                border: 1px solid {p['line']}; background: {p['field']};
            }}
            QCheckBox::indicator:checked {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 {p['accent']}, stop:1 {p['accent2']});
                border-color: {p['accent']};
            }}
            QComboBox {{
                background: {p.get('input_bg', p['glass'])}; color: {p['ink']};
                border: 1px solid {p['line']}; border-radius: {radius}px; padding: 8px 10px;
            }}
            QComboBox QAbstractItemView {{
                background: {p.get('input_bg', p['surface'])}; color: {p['ink']};
                border: 1px solid {p['line']}; selection-background-color: {p['accent']};
                selection-color: {p['accent_ink']}; outline: 0;
            }}
            QComboBox QAbstractItemView::item {{ padding: 6px 10px; }}
            QListWidget, QTextBrowser {{
                background: {p.get('input_bg', p['glass'])}; color: {p['ink']};
                border: 1px solid {p['line']}; border-radius: 12px; padding: 6px; font-size: 13px;
            }}
            QListWidget::item {{ padding: 6px; border-radius: 6px; }}
            QListWidget::item:selected {{ background: {p['card2']}; color: {p['ink']}; }}
            QScrollArea {{ background: transparent; border: 0; }}
            QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
            QScrollBar::handle:vertical {{ background: {p['line']}; border-radius: 5px; min-height: 24px; }}
            QScrollBar::handle:vertical:hover {{ background: {p['dim']}; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
            QFrame#statusBar {{
                background: {p['glass_fill2']}; border-top: 1px solid {p['glass_edge']};
            }}
            QMenu {{
                background: {p['card']}; color: {p['ink']};
                border: 1px solid {p['line']}; border-radius: 10px; padding: 6px;
            }}
            QMenu::item {{ padding: 8px 14px; border-radius: 6px; }}
            QMenu::item:selected {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {p['accent']}, stop:1 {p['accent2']});
                color: {p['accent_ink']};
            }}
            QMessageBox {{ background: {p['surface']}; color: {p['ink']}; }}
        """
        # Scoped to the main window: the desktop boxes are separate top-level
        # Qt windows and keep their own styling.
        self.window.setStyleSheet(qss)
        shadow_rgba = p.get("shadow")
        for panel in self.window.findChildren(QFrame, "panel"):
            panel.setGraphicsEffect(None)
            if shadow_rgba:
                effect = QGraphicsDropShadowEffect(panel)
                effect.setColor(QColor(*shadow_rgba))
                effect.setBlurRadius(24)
                effect.setOffset(0, 8)
                panel.setGraphicsEffect(effect)
        if self.window.isVisible():
            self.window._enable_backdrop()
        if getattr(self, "theme_combo", None) is not None:
            index = self.theme_combo.findData(self.theme)
            if index >= 0 and self.theme_combo.currentIndex() != index:
                self.theme_combo.blockSignals(True)
                self.theme_combo.setCurrentIndex(index)
                self.theme_combo.blockSignals(False)
        if getattr(self, "manager", None) is not None:
            self.manager.apply_theme()
        self.update_shared_nav()
        if save:
            self.config["theme"] = self.theme
            self.save()

    def toggle_theme(self):
        if self.theme not in self.THEME_ORDER:
            nxt = "light"
        else:
            nxt = self.THEME_ORDER[(self.THEME_ORDER.index(self.theme) + 1)
                                   % len(self.THEME_ORDER)]
        self.apply_theme(nxt, save=True)

    def on_theme_combo(self, index):
        key = self.theme_combo.itemData(index)
        if key and key != self.theme:
            self.apply_theme(key, save=True)

    # -- language ----------------------------------------------------------
    def _relabel_shell(self):
        """Retitle the persistent chrome without rebuilding the window."""
        self.status_pill.setText("●  " + tr("Εκκίνηση…"))
        self.app_subtitle.setText(tr("Έκδοση ") + APP_VERSION + tr(" · Όλα τοπικά"))
        self.nav_head.setText(tr("Χώρος εργασίας"))
        self.nav_head2.setText(tr("Εμφάνιση"))
        self.nav_note.setText(tr("Κάθε εικονική επιφάνεια κρατά τα δικά της εικονίδια. ")
                              + tr("Τίποτα δεν διαγράφεται — όλα μένουν τοπικά."))
        texts = {
            "icons": (tr("Εικονίδια"), tr("Εικονίδια και επιφάνειες")),
            "desktops": (tr("Κουτιά"), tr("Δημιουργία και διαχείριση κουτιών")),
            "shared": (tr("Κοινόχρηστα"), tr("Ορατά σε κάθε επιφάνεια")),
            "wallpaper": (tr("Ταπετσαρία"), tr("Διαφορετική εικόνα ανά οθόνη")),
            "options": (tr("Ρυθμίσεις"), tr("Συμπεριφορά και θέμα")),
            "info": (tr("Πληροφορίες"), tr("Οδηγός και υποστήριξη")),
        }
        for key, button in getattr(self, "nav_buttons", {}).items():
            if key in texts:
                button.setTexts(*texts[key])
        self.command_refresh.setText(tr("↻  Ανανέωση"))
        self.command_refresh.setToolTip(tr("Ξαναδιαβάζει τις λίστες από τα τοπικά αρχεία"))
        self.status.setText(tr("Εκκίνηση…"))

    def _rebuild_manager(self):
        """Rebuild the icons page with translated labels, keeping the view state."""
        previous = getattr(self, "manager", None)
        if previous is None:
            return
        state = {
            "selected": previous.selected,
            "search": previous.search,
            "unplaced_only": previous.unplaced_only,
            "multi_only": previous.multi_only,
            "box_filter": previous.box_filter,
            "photos": previous.photos,
        }
        self._clear(self.body.layout())
        self.manager = Manager(self, self.body)
        self.manager.selected = state["selected"]
        self.manager.unplaced_only = state["unplaced_only"]
        self.manager.multi_only = state["multi_only"]
        self.manager.box_filter = state["box_filter"]
        self.manager.photos = state["photos"]
        self.manager.search_edit.setText(state["search"])
        self.manager.unplaced_check.setChecked(state["unplaced_only"])
        self.manager.multi_check.setChecked(state["multi_only"])
        self.manager.refresh()

    def _rebuild_scroll_page(self, area_name, page_name, builder):
        """Replace one scroll page so all of its labels use the new language."""
        area = getattr(self, area_name, None)
        if area is None:
            return
        old = area.takeWidget()
        if old is not None:
            old.setParent(None)
            old.deleteLater()
        page = QWidget()
        page.setObjectName(page_name + "Page")
        page.setLayout(QVBoxLayout())
        page.layout().setContentsMargins(16, 14, 16, 14)
        page.layout().setSpacing(12)
        builder(page)
        area.setWidget(page)

    def apply_language(self, name=None, save=False):
        """Switch the interface language immediately and persist the choice."""
        if name in ("el", "en"):
            self.language = name
        if not getattr(self, "language", None):
            self.language = "el"
        set_language(self.language)
        self.config["language"] = self.language
        if getattr(self, "window", None) is None:
            if save:
                self.save()
            return
        self._relabel_shell()
        self._rebuild_manager()
        self._rebuild_scroll_page("desktop_area", "desktops", self.build_desktops_page)
        self._rebuild_scroll_page("shared_area", "shared", self.build_shared_page)
        self._rebuild_scroll_page("options_area", "options", self.build_options_page)
        self._rebuild_scroll_page("wallpaper_area", "wallpaper", self.build_wallpaper_page)
        self._rebuild_scroll_page("info_area", "info", self.build_info_page)
        combo = getattr(self, "language_combo", None)
        if combo is not None:
            index = combo.findData(self.language)
            if index >= 0:
                combo.blockSignals(True)
                combo.setCurrentIndex(index)
                combo.blockSignals(False)
        self.set_page(getattr(self, "current_page", None) or "icons")
        self.update_status()
        self.update_duplicates_button()
        if save:
            self.save()

    def on_language_combo(self, index):
        key = self.language_combo.itemData(index)
        if key and key != getattr(self, "language", None):
            self.apply_language(key, save=True)

    def toggle_maximize(self):
        if self._maximised:
            self._maximised = False
            self.window.showNormal()
            if getattr(self, "size_button", None) is not None:
                self.size_button.setText("⤢")
        else:
            self.remember_geometry()
            self._maximised = True
            self.window.showMaximized()
            if getattr(self, "size_button", None) is not None:
                self.size_button.setText("⧉")

    def remember_geometry(self):
        if getattr(self, "window", None) is None:
            return
        if getattr(self, "_maximised", False):
            return
        geo = self.window.geometry()
        self.config["window"] = {"w": geo.width(), "h": geo.height(),
                                 "x": geo.x(), "y": geo.y(), "max": False}

    def restore_geometry(self):
        geometry = self.config.get("window") or {}
        screen = QApplication.primaryScreen().availableGeometry()
        width = max(860, min(int(geometry.get("w") or 1080), screen.width() - 60))
        height = max(560, min(int(geometry.get("h") or 720), screen.height() - 90))
        x = int(geometry.get("x") if geometry.get("x") is not None else 120)
        y = int(geometry.get("y") if geometry.get("y") is not None else 50)
        x = max(0, min(x, screen.width() - width))
        y = max(0, min(y, screen.height() - height))
        self.window.setGeometry(x, y, width, height)
        if geometry.get("max"):
            self.toggle_maximize()

    def show_info(self):
        dialog = QDialog(self.window)
        dialog.setWindowTitle(APP_NAME + tr(" — Πληροφορίες"))
        dialog.resize(640, 560)
        lay = QVBoxLayout(dialog)
        text = QTextBrowser()
        text.setPlainText(info_text())
        lay.addWidget(text, 1)
        close = QPushButton(tr("Κλείσιμο"))
        close.clicked.connect(dialog.accept)
        lay.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
        dialog.exec()

    # -- pure logic carried over unchanged --------------------------------
    def icon_path(self, desktop_id, name):
        places = []
        if desktop_id:
            places.append(APP_DIR / "profiles" / desktop_id)
        places.extend([desktop_dir(), public_desktop_dir()])
        for place in places:
            candidate = Path(place) / name
            if candidate.exists():
                return candidate
        return None

    def desktop_signature(self):
        folders = [desktop_dir(), public_desktop_dir()]
        for root in (APP_DIR / "profiles", APP_DIR / "groups"):
            try:
                folders.extend(sorted(p for p in root.iterdir() if p.is_dir()))
            except OSError:
                continue
        parts = []
        for folder in folders:
            try:
                entries = []
                for item in sorted(folder.iterdir(), key=lambda p: p.name):
                    try:
                        stat = item.stat()
                        entries.append((item.name, stat.st_size, stat.st_mtime_ns))
                    except OSError:
                        continue
                parts.append((str(folder), tuple(entries)))
            except OSError:
                parts.append((str(folder), ()))
        return tuple(parts)

    def auto_refresh(self):
        if getattr(self, "_exiting", False):
            return
        now = time.monotonic()
        if now < getattr(self, "_refresh_deadline", 0.0):
            # apply_current() moves files itself; ignore the churn it causes.
            self._signature = self.desktop_signature()
            return
        signature = self.desktop_signature()
        if getattr(self, "_signature", None) is None:
            self._signature = signature
            return
        if signature != self._signature:
            previous = getattr(self, "_signature", None)
            self._signature = signature
            self._refresh_deadline = now + 2.0
            # Names that just appeared on the real Desktop folders: only
            # these are candidates for the move-out-from-under-a-box check.
            new_labels = set()
            if previous:
                old_entries = {}
                for part in previous:
                    try:
                        folder, entries = part
                    except (TypeError, ValueError):
                        continue
                    try:
                        old_entries[folder] = set(entries)
                    except TypeError:
                        continue
                desktop_folders = {str(desktop_dir()), str(public_desktop_dir())}
                for part in signature:
                    try:
                        folder, entries = part
                    except (TypeError, ValueError):
                        continue
                    if folder not in desktop_folders:
                        continue
                    for entry in entries:
                        try:
                            known = entry in old_entries.get(folder, set())
                        except TypeError:
                            known = False
                        if not known:
                            new_labels.add(Path(entry[0]).stem.lower())
            # An installer can drop a new shortcut on the desktop while we are
            # running.  Only adopting its name into the config left it invisible
            # (all loose icons are hidden while the boxes are shown), so re-apply
            # the current desktop's icon set, its show/hide state, and give
            # Explorer a redraw hint.  apply_current() already adopts unplaced
            # icons, saves the config and rebuilds the tabs.
            self.apply_current()
            self.show_groups()
            refresh_desktop()
            if new_labels:
                self._new_icon_labels = set(new_labels)
                QTimer.singleShot(150, self._guard(
                    lambda: self._relocate_covered_new_icons(3)))

    def _relocate_covered_new_icons(self, attempts_left=3):
        """Move a brand-new desktop icon out from under a box, if it landed there.

        Installers drop new shortcuts at the top-left of the desktop.  When a
        box sits there the icon ends up hidden under the box window, so put it
        on the first grid cell that no visible box covers and no other icon
        occupies.  When no such cell exists the icon stays where Explorer put
        it and the user is told through the tray balloon and the status bar.
        """
        if getattr(self, "_exiting", False) or getattr(self, "_menu_open", False):
            return
        pending = getattr(self, "_new_icon_labels", None)
        if not pending:
            return
        try:
            if (not self.config.get("groups_on") or self.group_manager is None
                    or not self.current_id
                    or self.group_manager.current_desktop != self.current_id
                    or hide_icons_for(self.config, self.current_id)):
                self._new_icon_labels = set()
                return
            icons = desktop_groups.list_desktop_icons()
            rects = []
            for box in self.group_manager.boxes:
                try:
                    if box.isVisible():
                        rects.append((box.x(), box.y(), box.width(), box.height()))
                except Exception:
                    continue
            if not icons or not rects:
                self._new_icon_labels = set()
                return
            positions = [(x, y) for _label, x, y in icons]
            sx, sy = desktop_groups.icon_spacing(positions)
            cell = (min(sx, 84), min(sy, 84))
            area_q = desktop_groups.work_area()
            area = (area_q.left(), area_q.top(), area_q.right(), area_q.bottom())
            covered = {}
            done = set()
            for label, x, y in icons:
                key = Path(label).stem.lower()
                if key not in pending:
                    continue
                if not desktop_groups.icon_is_covered((x, y), rects, cell):
                    done.add(key)
                    continue
                covered[label] = (x, y)
                spot = desktop_groups.find_free_icon_spot(
                    positions, rects, area, exclude=(x, y))
                if spot is not None and desktop_groups.place_desktop_icon(label, spot):
                    log(f"new icon {label} was under a box; moved to {spot}")
                    done.add(key)
            self._new_icon_labels = set(pending) - done
            if self._new_icon_labels and attempts_left > 0:
                delay = {3: 150, 2: 400, 1: 800}.get(attempts_left, 800)
                QTimer.singleShot(delay, self._guard(
                    lambda al=attempts_left - 1: self._relocate_covered_new_icons(al)))
                return
            # Final attempt: anything still covered stays put and is reported.
            for label in covered:
                if Path(label).stem.lower() in self._new_icon_labels:
                    text = tr("Το νέο εικονίδιο «{name}» βρίσκεται κάτω από ένα κουτί "
                              "και δεν υπάρχει ελεύθερη θέση.").format(name=label)
                    log("new icon stuck under a box, no free cell: " + label)
                    try:
                        self.tray.show_balloon(tr("Desktop Switch"), text)
                    except Exception:
                        pass
                    try:
                        self.status.setText(text)
                    except Exception:
                        pass
            self._new_icon_labels = set()
        except Exception:
            log("relocate covered new icons failed:\n" + traceback.format_exc())
            self._new_icon_labels = set()

    def shared_items(self, desktop_id):
        desktop = desktop_dir()
        owned = set()
        for names in self.config["profiles"].values():
            owned.update(names)
        try:
            present = sorted(p.name for p in desktop.iterdir()
                             if p.name.lower() not in {"desktop.ini"})
        except OSError:
            return []
        return [name for name in present
                if name not in owned and name not in self.config["profiles"].get(desktop_id, [])]

    def add_shortcut(self, desktop_id, start_menu=False):
        if start_menu:
            start = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs"
            start = start if start.is_dir() else Path(os.environ["ProgramData"]) / "Microsoft/Windows/Start Menu/Programs"
            start_dir = start
        else:
            start_dir = desktop_dir()
        chosen = askopenfilenames(
            title="Pick shortcuts to show on this virtual desktop",
            initialdir=start_dir,
            filetypes=[("Shortcuts", "*.lnk"), ("All files", "*.*")])
        if not chosen:
            return
        names = self.config["profiles"].setdefault(desktop_id, [])
        desktop = desktop_dir()
        target_folder = profile_dir(desktop_id)
        problems = []
        for path_text in chosen:
            path = Path(path_text)
            name = path.name
            if name in names:
                continue
            if path.parent == desktop and desktop_id == self.current_id:
                names.append(name)
                continue
            destination = _unique(target_folder / name)
            taken = False
            if path.parent == desktop:
                taken = _move(path, destination)
            if not taken:
                try:
                    shutil.copy2(path, destination)
                except OSError as exc:
                    problems.append(name + ": " + str(exc))
                    continue
            names.append(destination.name)
        self.save()
        self.debug_apply()
        self.rebuild_tabs()
        if problems:
            log("could not add: " + " | ".join(problems))
            showwarning(APP_NAME, tr("Αυτά δεν μπόρεσαν να προστεθούν:") + chr(10) * 2
                        + chr(10).join(problems))

    def make_shared(self, desktop_id, box):
        selection = box.curselection()
        if not selection:
            return
        name = box.get(selection[0])
        names = self.config["profiles"].get(desktop_id, [])
        if name in names:
            names.remove(name)
        parked = profile_dir(desktop_id) / name
        if parked.exists():
            settle(parked, desktop_dir() / name)
        self.save()
        refresh_desktop()
        self.debug_apply()
        self.rebuild_tabs(keep_selection=True)

    def take_from_shared(self, desktop_id, box):
        selection = box.curselection()
        if not selection:
            return
        name = box.get(selection[0])
        names = self.config["profiles"].setdefault(desktop_id, [])
        source = desktop_dir() / name
        shown_as = name
        if source.exists() and desktop_id != self.current_id:
            destination = _unique(profile_dir(desktop_id) / name)
            if _move(source, destination):
                shown_as = destination.name
        if shown_as not in names:
            names.append(shown_as)
        self.save()
        refresh_desktop()
        self.debug_apply()
        self.rebuild_tabs(keep_selection=True)

    def _start_menu_shortcuts(self):
        """Shortcut names (and their full paths) from the Windows Start Menu."""
        roots = []
        for base in (os.environ.get("APPDATA"), os.environ.get("ProgramData")):
            if base:
                roots.append(Path(base) / "Microsoft/Windows/Start Menu/Programs")
        found = {}
        for root in roots:
            if not root.is_dir():
                continue
            try:
                paths = sorted(root.rglob("*.lnk")) + sorted(root.rglob("*.url"))
            except OSError:
                continue
            for path in paths:
                found.setdefault(path.name.lower(), path)
        return {path.name: path for path in found.values()}

    def apply_preset(self, index):
        """Fill ONE empty desktop with a ready-made scenario.

        Desktops that already have icons or boxes are left completely alone -
        the user's own setup is never overwritten.
        """
        if index >= len(self.guids):
            showinfo(APP_NAME, tr("Δεν βρέθηκε άλλη επιφάνεια για αυτό το σενάριο."),
                     self.window)
            return
        kind = core.PRESET_KINDS[index]
        label = tr(core.PRESET_LABELS[kind])
        desktop_id = self.guids[index]
        if ((self.config.get("profiles") or {}).get(desktop_id)
                or (self.config.get("groups") or {}).get(desktop_id)):
            showinfo(APP_NAME,
                     tr("Αυτή η επιφάνεια έχει ήδη ρυθμίσεις. Δεν άλλαξα τίποτα."),
                     self.window)
            return
        sources = self._start_menu_shortcuts()
        picked = [name for name in sources if core.preset_for_name(name) == kind]
        if not picked:
            if not askyesno(
                    APP_NAME,
                    tr("Δεν βρέθηκαν έτοιμα εικονίδια για αυτό το σενάριο. ")
                    + tr("Να δημιουργηθεί άδειο κουτί;"), self.window):
                return
        question = (tr("Θα δημιουργηθεί ένα κουτί") + " «" + label + "» "
                    + tr("με") + " " + str(len(picked)) + " "
                    + tr("εικονίδια στην επιφάνεια") + " " + str(index + 1)
                    + ". " + tr("Δεν θα αλλάξουμε όσα έχεις ήδη φτιάξει. Συνέχεια;"))
        if not askyesno(APP_NAME, question, self.window):
            return
        group_id = uuid.uuid4().hex[:10]
        folder = APP_DIR / "groups" / group_id
        folder.mkdir(parents=True, exist_ok=True)
        items, failed = [], []
        for name in picked:
            try:
                destination = _unique(folder / sources[name].name)
                shutil.copy2(sources[name], destination)
                items.append(destination.name)
            except OSError as exc:
                failed.append(name + ": " + str(exc))
        groups = self.config.setdefault("groups", {})
        current = groups.get(desktop_id, [])
        spot = (desktop_groups.find_free_spot(
            current, {"columns": 4, "size": 40, "items": items})
            if desktop_groups else (90, 90))
        current.append({
            "id": group_id,
            "name": label,
            "items": items,
            "x": spot[0],
            "y": spot[1],
            "columns": 4,
            "color": (desktop_groups.DEFAULT_COLOR if desktop_groups else "#C86421"),
        })
        groups[desktop_id] = current
        self.config.setdefault("exclusive", {})[desktop_id] = True
        self.config["groups_on"] = True
        variable = self.exclusive_vars.setdefault(desktop_id, _BoolVar(True))
        variable.set(True)
        if hasattr(self, "groups_on"):
            self.groups_on.blockSignals(True)
            self.groups_on.set(True)
            self.groups_on.blockSignals(False)
        self.save()
        self.on_groups_changed()
        self.debug_apply()
        self.rebuild_tabs(keep_selection=True)
        message = (tr("Έγινε! ") + str(len(items)) + " "
                   + tr("εικονίδια μπήκαν στο κουτί") + " «" + label + "».")
        if failed:
            message += chr(10) + tr("Δεν μπόρεσαν να μπουν:") + " " + ", ".join(failed)
        showinfo(APP_NAME, message, self.window)
        log("applied preset " + kind + " to desktop " + desktop_id
            + " (" + str(len(items)) + " icons)")

    def capture_all(self, desktop_id):
        desktop = desktop_dir()
        try:
            present = [p.name for p in desktop.iterdir() if p.name.lower() != "desktop.ini"]
        except OSError:
            return
        if not present:
            showinfo(APP_NAME, tr("Η επιφάνεια δεν έχει εικονίδια αυτή τη στιγμή."))
            return
        names = self.config["profiles"].setdefault(desktop_id, [])
        problems = []
        for name in present:
            if name in names:
                continue
            shown_as = name
            if desktop_id != self.current_id:
                destination = _unique(profile_dir(desktop_id) / name)
                if not _move(desktop / name, destination):
                    problems.append(name)
                    continue
                shown_as = destination.name
            names.append(shown_as)
        self.save()
        if problems:
            log("capture_all could not move: " + ", ".join(problems))
            showwarning(APP_NAME, tr("Αυτά παρέμειναν στη θέση τους:") + chr(10) * 2
                        + chr(10).join(problems))
        self.debug_apply()
        self.rebuild_tabs(keep_selection=True)

    def save_settings_file(self):
        stamp = time.strftime("%Y-%m-%d %H%M")
        name = asksaveasfilename(title="Save the Desktop Switch settings",
                                 defaultextension=".json",
                                 initialfile=f"Desktop Switch settings {stamp}.json",
                                 filetypes=[("Settings file", "*.json")])
        if not name:
            return
        payload = {"app": APP_NAME, "saved": time.strftime("%Y-%m-%d %H:%M"),
                   "config": self.config}
        try:
            Path(name).write_text(json_dumps(payload), encoding="utf-8")
        except OSError as exc:
            showerror(APP_NAME, f"Could not save the file: " + str(exc))
            return
        showinfo(APP_NAME, tr(tr("Οι ρυθμίσεις αποθηκεύτηκαν στο:")) + name)

    def find_icon(self, name):
        places = [desktop_dir(), public_desktop_dir(), parked_dir(),
                  PROFILES_DIR / "_not_placed", PROFILES_DIR / "_duplicates"]
        for folder in sorted(PROFILES_DIR.glob("*")):
            if folder.is_dir() and folder.name not in ("_not_placed", "_duplicates",
                                                       "_shared", "_public"):
                places.append(folder)
        groups_root = APP_DIR / "groups"
        if groups_root.is_dir():
            for folder in sorted(groups_root.glob("*")):
                if folder.is_dir():
                    places.append(folder)
        for folder in places:
            candidate = Path(folder) / name
            if candidate.is_file():
                return candidate
        return None

    def restore_from_config(self):
        desktop = desktop_dir()
        current = self.current_id
        missing = []
        for groups_of_desktop in self.config.get("groups", {}).values():
            for group in groups_of_desktop:
                folder = APP_DIR / "groups" / group["id"]
                folder.mkdir(parents=True, exist_ok=True)
                keep = []
                for name in group.get("items", []):
                    if str(name).startswith("::"):
                        keep.append(name)
                        continue
                    target = folder / name
                    if not target.exists():
                        source = self.find_icon(name)
                        if source is None or source == target or not _move(source, target):
                            missing.append(name)
                            continue
                    keep.append(name)
                group["items"] = keep
        for desktop_id, names in self.config.get("profiles", {}).items():
            if desktop_id == current:
                continue
            folder = profile_dir(desktop_id)
            keep = []
            for name in names:
                target = folder / name
                if not target.exists():
                    source = self.find_icon(name)
                    if source is None or source == target or not _move(source, target):
                        missing.append(name)
                        continue
                keep.append(name)
            self.config["profiles"][desktop_id] = keep
        shared_keep = []
        for name in self.config.get("shared", []):
            target = desktop / name
            if not target.exists():
                source = self.find_icon(name)
                if source is None or not _move(source, target):
                    missing.append(name)
                    continue
            shared_keep.append(name)
        self.config["shared"] = shared_keep
        self.config["unplaced"] = [n for n in self.config.get("unplaced", [])
                                   if (PROFILES_DIR / "_not_placed" / n).exists() or
                                   self.find_icon(n) is not None]
        self.save()
        with self.busy:
            sync_icons(self.config, current)
        refresh_desktop()
        return missing

    def load_settings_file(self):
        name = askopenfilename(title="Load Desktop Switch settings",
                               filetypes=[("Settings file", "*.json"),
                                          ("All files", "*.*")])
        if not name:
            return
        try:
            incoming, saved = config_from_file(name)
        except (OSError, ValueError) as exc:
            showerror(APP_NAME, "That file cannot be read: " + str(exc))
            return
        boxes = sum(len(groups) for groups in incoming.get("groups", {}).values())
        icons = sum(len(names) for names in incoming.get("profiles", {}).values())
        question = (
            "Replace the current settings with the ones in this file?" + chr(10) * 2
            + "The file holds: " + str(len(incoming.get("profiles", {})))
            + " desktop(s), " + str(boxes) + " box(es), " + str(icons)
            + " icon(s) on desktops, " + str(len(incoming.get("shared", [])))
            + " shared." + chr(10)
            + ("Saved: " + saved + chr(10) if saved else "")
            + chr(10) + "Every icon is put back where the file says it was."
            + chr(10) + "A copy of the current settings is kept as "
            + "config.before_load.json.")
        if not askyesno(APP_NAME, question, self.window):
            return
        try:
            (APP_DIR / "config.before_load.json").write_text(
                json_dumps_pretty(self.config), encoding="utf-8")
        except OSError as exc:
            log("could not keep a copy before loading: " + repr(exc))
        self.config = incoming
        try:
            self.apply_language(self.config.get("language", "en"), save=False)
        except Exception as exc:
            log("language after load failed: " + repr(exc))
        # Old variables belong to the old config: rebuild them before the
        # pages are repainted so no checkbox keeps a stale value.
        self.exclusive_vars = {
            desktop_id: _BoolVar(bool((self.config.get("exclusive") or {}).get(desktop_id)))
            for desktop_id in self.config.get("profiles", {})
        }
        self.autoswitch.set(bool(self.config.get("autoswitch", True)))
        self.groups_on.set(bool(self.config.get("groups_on", False)))
        self.hide_icons.set(hide_icons_for(self.config, self.current_id))
        if hasattr(self, "option_checks") and "hide_icons" in self.option_checks:
            try:
                self.option_checks["hide_icons"].setChecked(self.hide_icons.get())
            except Exception:
                pass
        try:
            self.apply_theme(self.config.get("theme", self.theme))
        except Exception as exc:
            log("theme after load failed: " + repr(exc))
        missing = self.restore_from_config()
        if self.group_manager is not None:
            self.group_manager.config = self.config
        # Persist loaded settings immediately; otherwise autosave would see
        # them as an unsaved in-memory change and reload the older file.
        self.save()
        self.show_groups()
        self.rebuild_pages(keep_selection=True)
        log("settings loaded from " + Path(name).name
            + (" (missing: " + ", ".join(sorted(set(missing))) + ")" if missing else ""))
        if missing:
            showwarning(APP_NAME,
                        "Settings loaded, but these could not be found anywhere on this PC:"
                        + chr(10) * 2 + chr(10).join(sorted(set(missing)))
                        + chr(10) * 2 + "They were left out of the lists.")
        else:
            showinfo(APP_NAME, tr("Οι ρυθμίσεις φορτώθηκαν. Όλα τα εικονίδια επανήλθαν στη θέση τους."))

    def toggle_exclusive(self, desktop_id, variable):
        if variable.get():
            self.config["exclusive"][desktop_id] = True
        else:
            self.config["exclusive"].pop(desktop_id, None)
        self.save()
        self.debug_apply()
        self.rebuild_tabs(keep_selection=True)

    def debug_apply(self):
        with self.busy:
            sync_icons(self.config, self.current_id)

    def on_toggle_autoswitch(self):
        self.config["autoswitch"] = bool(self.autoswitch.get())
        self.save()
        self.update_status()

    def on_toggle_hide_bin(self):
        set_recycle_bin_hidden(bool(self.hide_bin.get()))

    def on_toggle_startup(self):
        try:
            set_autostart(bool(self.startup.get()))
        except OSError as exc:
            showerror(APP_NAME, f"Could not change the Windows start-up entry:\n{exc}")

    def on_close(self):
        self.remember_geometry()
        self.save()
        self.hide_window()


# ---------------------------------------------------------------------------
# helpers kept small and local
# ---------------------------------------------------------------------------
import json as _json  # noqa: E402


def json_dumps(value):
    return _json.dumps(value, sort_keys=False, ensure_ascii=False, indent=2)


def json_dumps_pretty(value):
    return _json.dumps(value, indent=2, ensure_ascii=False)


def default_mail_text():
    """Build the default message at call time so it follows the UI language."""
    return (tr("Γεια σου,") + chr(10) + chr(10)
            + tr("Σου γράφω σχετικά με το Desktop Switch.") + chr(10) + chr(10)
            + tr("Μήνυμα: ") + chr(10))


def info_text():
    """The Info page body: translated at call time, with version and mail filled in."""
    return "\n".join(tr(line).format(version=APP_VERSION, mail=MAIL_TO)
                     for line in INFO_TEXT)


# ---------------------------------------------------------------------------
# entry point
# ---------------------------------------------------------------------------
def main(boot_t0=None, boot_log=None, instance_owned=False):
    _t0 = time.perf_counter() if boot_t0 is None else boot_t0

    def phase(stage):
        if callable(boot_log):
            try:
                boot_log(stage)
                return
            except Exception:
                pass
        log(f"startup timing: {stage} (+{int((time.perf_counter() - _t0) * 1000)} ms)")

    phase("ui_qt main entry")
    try:
        import faulthandler
        fault = open(APP_DIR / "crash_trace.log", "a", encoding="utf-8", buffering=1)
        fault.write("\n===== " + time.strftime("%Y-%m-%d %H:%M:%S")
                    + " startup v" + APP_VERSION + " (Qt) =====\n")
        faulthandler.enable(file=fault)
    except Exception:
        pass
    enable_crash_dumps()
    start_minimised = "--show" not in sys.argv
    if not instance_owned:
        first, mutex = only_one_instance()
        if not first:
            if "--autostart" not in sys.argv:
                app = QApplication.instance() or QApplication([])
                QMessageBox.information(None, APP_NAME, "Desktop Switch is already running.")
            return
    phase("single-instance and crash dumps ready")
    core.ensure_packaged_startup_task()
    phase("startup task checked")
    core.mark_session_start()
    phase("session marker written")
    try:
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        k32.SetPriorityClass(k32.GetCurrentProcess(), 0x00000080)  # HIGH
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    sys.excepthook = report_crash

    qt_app = QApplication.instance() or QApplication([])
    if APP_ICON.is_file():
        qt_app.setWindowIcon(QIcon(str(APP_ICON)))
    phase("QApplication ready")
    app = App(start_minimised=start_minimised, phase=phase)
    phase("App constructed - entering event loop")
    qt_app.aboutToQuit.connect(app.shutdown)
    qt_app.exec()


if __name__ == "__main__":
    main()
