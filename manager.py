"""Three-column manager: the icons still to place | the chosen place | boxes.

The left list holds the icons that are not on any desktop yet.  Drag one to a
desktop (or to Shared) and it leaves the list.  "Show all icons" brings every
icon back so it can be moved somewhere else.  Right click an icon that is
already in a desktop or in Shared to take it off again: it goes back to the
left list and is shown on no desktop.
"""
import os
import shutil
import subprocess
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

try:
    from PIL import ImageTk
except Exception:
    ImageTk = None

try:
    import desktopswitch as core
except Exception:
    core = None
if core is None:
    try:
        import sys
        core = sys.modules.get("__main__")
    except Exception:
        core = None
from desktop_groups import load_photo

try:
    import shellicons
    SHELL_TARGETS = getattr(shellicons, "SHELL_TARGETS", {}) or {}
except Exception:
    SHELL_TARGETS = {}

ICON = 40
TILE_W = 92
SHARED = "shared"
PARKED = "parked"
SPECIALS = {"::computer": "This PC", "::recycle": "Recycle Bin",
            "::network": "Network", "::control": "Control Panel"}
SPECIAL_NAMES = ["::computer", "::recycle", "::network", "::control"]



SHELL_GUIDS = {
    "::computer": "{20D04FE0-3AEA-1069-A2D8-08002B30309D}",
    "::recycle": "{645FF040-5081-101B-9F08-00AA002F954E}",
    "::network": "{F02C1A0D-BE21-4350-88B0-7367FC96EF3C}",
    "::control": "{26EE0668-A00A-44D7-9371-BEB064C98683}",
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
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x1000, None, None)
    except Exception:
        pass

def label_of(name):
    if str(name).startswith("::"):
        return SPECIALS.get(name, name)
    return Path(name).stem


def parked_dir():
    folder = core.PROFILES_DIR / "_not_placed"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


class Manager:
    def __init__(self, app, parent):
        self.app = app
        self.parent = parent
        self.selected = app.current_id or SHARED
        self.search = ""
        self.show_all = False
        self.photos = {}
        self.drag = None
        self.ghost = None
        self.build()
        self.refresh()

    # ------------------------------------------------------------------ look
    @property
    def p(self):
        return self.app.PALETTES.get(self.app.theme, self.app.PALETTES["dark"])

    def build(self):
        p = self.p
        self.holder = tk.Frame(self.parent, bg=p["bg"])
        self.holder.pack(fill="both", expand=True)
        self.holder.grid_columnconfigure(0, weight=56, uniform="cols")
        self.holder.grid_columnconfigure(1, weight=44, uniform="cols")
        self.holder.grid_rowconfigure(0, weight=1)

        self.left = self.card(self.holder, "All icons", "Icons that are not on any desktop yet")
        self.left.card.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self.right = self.card(self.holder, "Desktop", "Where this icon lives")
        self.right.card.grid(row=0, column=1, sticky="nsew")

        # left: search, the show-all button, the pool
        bar = tk.Frame(self.left.body, bg=p["card"])
        bar.pack(fill="x", pady=(0, 6))
        tk.Label(bar, text="🔍", bg=p["card"], fg=p["dim"]).pack(side="left")
        self.search_var = tk.StringVar()
        entry = tk.Entry(bar, textvariable=self.search_var, bd=0, relief="flat",
                         width=1, bg=p["field"], fg=p["ink"],
                         insertbackground=p["ink"], font=("Segoe UI", 9))
        entry.pack(side="left", fill="x", expand=True, ipady=5, padx=(6, 0))
        entry.bind("<KeyRelease>", self.on_search)

        self.show_button = tk.Label(self.left.body, text="Show all icons",
                                    cursor="hand2", bg=p["card2"], fg=p["ink"],
                                    padx=10, pady=5, font=("Segoe UI", 9))
        self.show_button.pack(anchor="w", pady=(0, 6))
        self.show_button.bind("<Button-1>", lambda e: self.toggle_show_all())

        self.left_canvas, self.left_grid = self.area(self.left.body)

        # right: the place chips, the grid and the boxes strip
        self.chips = tk.Frame(self.right.body, bg=p["card"])
        self.chips.pack(fill="x", pady=(0, 6))
        self.boxes_row = tk.Frame(self.right.body, bg=p["card"])
        self.boxes_row.pack(side="bottom", fill="x", pady=(6, 0))
        self.right_canvas, self.right_grid = self.area(self.right.body)

    def card(self, parent, title, subtitle):
        p = self.p
        outer = tk.Frame(parent, bg=p["card"], highlightthickness=1,
                         highlightbackground=p["line"])
        inner = tk.Frame(outer, bg=p["card"])
        inner.pack(fill="both", expand=True, padx=12, pady=10)
        head = tk.Frame(inner, bg=p["card"])
        head.pack(fill="x")
        title_label = tk.Label(head, text=title, bg=p["card"], fg=p["ink"],
                               font=("Segoe UI", 11, "bold"))
        title_label.pack(side="left")
        count = tk.Label(head, text="", bg=p["card"], fg=p["dim"],
                         font=("Segoe UI", 9))
        count.pack(side="left", padx=6)
        tk.Label(inner, text=subtitle, bg=p["card"], fg=p["dim"],
                 font=("Segoe UI", 8), anchor="w").pack(fill="x", pady=(0, 6))
        body = tk.Frame(inner, bg=p["card"])
        body.pack(fill="both", expand=True)
        card = type("Card", (), {})
        card.card, card.body, card.count = outer, body, count
        card.title = title_label
        return card

    def area(self, parent):
        p = self.p
        canvas = tk.Canvas(parent, bd=0, highlightthickness=1,
                           highlightbackground=p["line"], bg=p["card"],
                           height=120)
        scroll = tk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        grid = tk.Frame(canvas, bg=p["card"])
        canvas.create_window((0, 0), window=grid, anchor="nw", tags="inner")
        for widget in (grid, canvas):
            widget.bind("<MouseWheel>",
                        lambda e, c=canvas: c.yview_scroll(int(-e.delta / 120), "units"))
        grid.bind("<Configure>",
                  lambda e, c=canvas: c.configure(scrollregion=c.bbox("all")))
        canvas.bind("<Configure>",
                    lambda e, c=canvas: c.itemconfigure("inner", width=e.width))
        canvas.bind("<Configure>", self.on_resize, add="+")
        return canvas, grid

    def columns(self, canvas, box=TILE_W, minimum=2):
        width = canvas.winfo_width()
        if width < 40:
            return minimum
        return max(minimum, int((width - 18) // box))

    def on_resize(self, event=None):
        widths = {name: self.columns(canvas)
                  for name, canvas in (("left", self.left_canvas),
                                       ("right", self.right_canvas))}
        if widths == getattr(self, "_widths", None):
            return
        self._widths = widths
        self.paint_pool()
        self.paint_place()

    # -------------------------------------------------------------- contents
    def disk_signature(self):
        """Folder timestamps, so a repaint does not re-scan every folder.

        The lists are painted two or three times per refresh; reading the
        folders once for each of them was pure waste.
        """
        folders = [core.desktop_dir(), core.public_desktop_dir(),
                   core.PROFILES_DIR / "_not_placed", core.APP_DIR / "groups"]
        for root in (core.PROFILES_DIR, core.APP_DIR / "groups"):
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
        """name -> (kind, path, owner).  Built from the files on disk, so an
        icon can never be invisible, and stale entries are dropped."""
        signature = self.disk_signature()
        if signature == getattr(self, "_inv_signature", None):
            return self._inv_cache
        config = self.app.config
        found = {}
        desktop = core.desktop_dir()
        shared = set(config.get("shared", []))
        profiles = config.get("profiles", {})

        for desktop_id, names in profiles.items():
            folder = core.PROFILES_DIR / desktop_id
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
        for item in saved.iterdir():
            found[item.name] = ("parked", item, None)

        # duplicates: files that couldn't be placed because of name conflict
        dupes = core.PROFILES_DIR / "_duplicates"
        if dupes.is_dir():
            for item in dupes.iterdir():
                if item.is_file():
                    found[item.name] = ("duplicate", item, None)

        for groups in config.get("groups", {}).values():
            for group in groups:
                folder = core.APP_DIR / "groups" / group["id"]
                for name in group.get("items", []):
                    if str(name).startswith("::"):
                        found.setdefault(name, ("box", None, group["id"]))
                    elif (folder / name).exists():
                        found[name] = ("box", folder / name, group["id"])

        public = core.public_desktop_dir()
        if public.is_dir():
            for item in public.iterdir():
                if item.name == "desktop.ini":
                    continue
                if item.name in found:
                    # an icon that is written down but had no path yet (it
                    # lives in the all-users desktop): give it its real path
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
        """A deleted icon must not linger in the settings."""
        removed = []
        for desktop_id, names in config.get("profiles", {}).items():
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
                if path is None:
                    removed.append(name)
                    continue
                keep.append(name)
            config["shared"] = keep
        if removed:
            core.log("dropped missing icons: " + ", ".join(sorted(set(removed))))
            core.save_config(config)

    def place_names(self, inventory):
        if self.selected == SHARED:
            return sorted([n for n, (kind, _, _) in inventory.items()
                           if kind == "shared"], key=str.lower)
        return list(self.app.config.get("profiles", {}).get(self.selected, []))

    def pool(self, inventory):
        """Everything that visually sits on the first desktop: its own icons
        plus any file that is not claimed by another desktop."""
        if self.show_all:
            return sorted(inventory, key=str.lower)
        home = self.home()
        names = []
        for name, (kind, path, owner) in inventory.items():
            if kind == "loose":
                names.append(name)
            elif kind == "parked":
                # taken off every desktop on purpose: it waits here
                names.append(name)
            elif kind == "duplicate":
                # duplicates are shown when "Show all" is on, or in the pool
                names.append(name)
            elif kind == "desktop" and owner == home:
                names.append(name)
        return sorted(names, key=str.lower)

    def box_for(self, desktop_id):
        """The first box of a desktop, made on the spot when there is none."""
        groups = self.app.config.setdefault("groups", {}).setdefault(desktop_id, [])
        if groups:
            return groups[0]
        import uuid
        group = {"id": uuid.uuid4().hex[:10], "name": "Special", "items": [],
                 "x": 120, "y": 140, "columns": 3, "color": "#8a5a2b", "size": 40}
        (core.APP_DIR / "groups" / group["id"]).mkdir(parents=True, exist_ok=True)
        groups.append(group)
        return group

    def toggle_shell(self, name):
        set_shell_visible(name, not shell_visible(name))
        self.refresh()

    def toggle_in_box(self, name, group):
        items = group.setdefault("items", [])
        if name in items:
            items.remove(name)
        else:
            items.append(name)
        core.save_config(self.app.config)
        try:
            self.app.on_groups_changed()
        except Exception:
            pass
        self.refresh()

    def home(self):
        guids = self.guids()
        return guids[0] if guids else None

    def guids(self):
        return list(getattr(self.app, 'guids', []) or [])

    def profiles_of(self, desktop_id):
        if not desktop_id:
            return []
        return list(self.app.config.get('profiles', {}).get(desktop_id, []))

    # ---------------------------------------------------------------- paints
    def refresh(self):
        # the settings may have moved an icon without touching the folders
        self._inv_signature = None
        if self.selected != SHARED and self.selected not in self.app.guids                 and self.selected not in self.app.config.get("profiles", {}):
            self.selected = SHARED
        self.paint_chips()
        self.paint_pool()
        self.paint_place()
        self.paint_boxes()

    def on_search(self, event=None):
        self.search = self.search_var.get().strip().lower()
        self.paint_pool()

    def toggle_show_all(self):
        self.show_all = not self.show_all
        self.paint_pool()

    def photo(self, name, path):
        # the file's date is part of the key: replacing a shortcut gives it a
        # new icon, and the old picture must not stay in the cache
        stamp = None
        if path is not None:
            try:
                stamp = os.stat(str(path)).st_mtime_ns
            except OSError:
                stamp = None
        key = (name, ICON, stamp)
        if key in self.photos:
            return self.photos[key]
        image = None
        try:
            picture = None
            if shellicons is not None:
                picture = shellicons.image_for(name if str(name).startswith("::")
                                               else str(path), ICON)
            if picture is not None and ImageTk is not None:
                image = ImageTk.PhotoImage(picture)
        except Exception:
            image = None
        if image is None and path is not None:
            try:
                image = load_photo(path, ICON)
            except Exception:
                image = None
        self.photos[key] = image
        return image

    def tile(self, parent, name, path, tag, kind, index, columns):
        p = self.p
        cell = tk.Frame(parent, bg=p["card"], cursor="hand2")
        cell.grid(row=index // columns, column=index % columns, padx=3, pady=4,
                  sticky="nsew")
        parent.grid_columnconfigure(index % columns, weight=1, uniform="tile")
        image = self.photo(name, path)
        if image is not None:
            icon = tk.Label(cell, bg=p["card"], image=image)
            icon.image = image
        else:
            icon = tk.Label(cell, bg=p["card2"], fg=p["ink"], width=3, height=2,
                            font=("Segoe UI", 9, "bold"), text=label_of(name)[:2].upper())
        icon.pack(pady=(6, 2))
        caption = label_of(name)
        if len(caption) > 24:
            caption = caption[:23] + "…"
        text = tk.Label(cell, text=caption, bg=p["card"], fg=p["dim"],
                        font=("Segoe UI", 8), wraplength=TILE_W - 6,
                        justify="center", height=3)
        text.pack()
        if tag:
            badge = tk.Label(icon, text=tag, bg=self.badge_bg(kind), fg=p["ink"],
                             font=("Segoe UI", 6, "bold"), padx=3)
            badge.place(relx=1.0, y=0, anchor="ne")
        for widget in (cell, icon, text):
            widget.bind("<ButtonPress-1>", lambda e, n=name: self.begin_drag(n, e))
            widget.bind("<B1-Motion>", self.move_drag)
            widget.bind("<ButtonRelease-1>", self.end_drag)
            widget.bind("<Double-Button-1>", lambda e, n=name, q=path: self.open_icon(n, q))
            widget.bind("<Button-3>", lambda e, n=name, q=path: self.icon_menu(n, q, e))
        return cell

    def badge_bg(self, kind):
        return {"desktop": "#4a3520", "shared": "#2e4634", "box": "#332a40",
                "shell": "#44303a", "public": "#41403a",
                "parked": "#3a3a44", "duplicate": "#4a3a3a"}.get(kind, "#3a3a44")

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

    def clear(self, grid):
        for child in grid.winfo_children():
            child.destroy()

    def paint_pool(self):
        grid = self.left_grid
        self.clear(grid)
        inventory = self.inventory()
        names = self.pool(inventory)
        columns = self.columns(self.left_canvas)
        shown = 0
        if not self.search:
            head = tk.Label(grid, text="Special icons · This PC, Recycle Bin, Network,"
                                      " Control Panel", bg=self.p["card"],
                            fg=self.p["dim"], font=("Segoe UI", 8, "bold"),
                            anchor="w")
            head.grid(row=0, column=0, columnspan=max(2, columns), sticky="w",
                      padx=4, pady=(2, 4))
            for name in SPECIAL_NAMES:
                self.tile(grid, name, None, "SYS", "shell", shown, columns)
                shown += 1
            row = shown // columns + (1 if shown % columns else 0)
            gap = tk.Label(grid, text="Your icons", bg=self.p["card"], fg=self.p["dim"],
                           font=("Segoe UI", 8, "bold"), anchor="w")
            gap.grid(row=row, column=0, columnspan=max(2, columns), sticky="w",
                     padx=4, pady=(8, 4))
            shown = (row + 1) * columns
        offset = shown
        for name in names:
            kind, path, owner = inventory.get(name, ("parked", None, None))
            if self.search and self.search not in name.lower() \
                    and self.search not in label_of(name).lower():
                continue
            tag, badge_kind = self.badge_tag(kind, owner)
            self.tile(grid, name, path, tag, badge_kind, shown, columns)
            shown += 1
        self.left.count.configure(text="· %d" % (shown - offset))
        if self.show_all:
            self.show_button.configure(
                text="Showing all %d icons — click for the unplaced only" % len(inventory),
                bg=self.p["accent"], fg=self.p["accent_ink"])
        else:
            self.show_button.configure(
                text="Show all icons (%d)" % len(inventory),
                bg=self.p["card2"], fg=self.p["ink"])
        if shown == offset:
            hint = ("Nothing left to place — press “Show all icons” to move one."
                    if not self.show_all else "No icons match.")
            empty = tk.Label(grid, text=hint, bg=self.p["card"], fg=self.p["dim"],
                             font=("Segoe UI", 9), wraplength=260)
            hint_row = offset // columns + (1 if offset % columns else 0)
            empty.grid(row=hint_row, column=0, columnspan=max(2, columns),
                       padx=4, pady=(2, 10), sticky="w")

    def paint_place(self):
        grid = self.right_grid
        self.clear(grid)
        inventory = self.inventory()
        names = self.place_names(inventory)
        columns = self.columns(self.right_canvas)
        index = 0
        for name in names:
            kind, path, owner = inventory.get(name, ("shared", None, None))
            self.tile(grid, name, path, "", kind, index, columns)
            index += 1

        # shared icons are shown on every desktop, so list them here as well
        if self.selected != SHARED:
            shared = sorted([n for n, (kind, _p, _o) in inventory.items()
                             if kind == "shared"], key=str.lower)
            if shared:
                row = index // columns + (1 if index % columns else 0)
                head = tk.Label(grid, text="Shared · shown on every desktop (%d)"
                                % len(shared), bg=self.p["card"], fg=self.p["dim"],
                                font=("Segoe UI", 8, "bold"), anchor="w")
                head.grid(row=row, column=0, columnspan=max(2, columns),
                          sticky="w", padx=4, pady=(12, 2))
                index = (row + 1) * columns
                for name in shared:
                    kind, path, owner = inventory[name]
                    self.tile(grid, name, path, "S", "shared", index, columns)
                    index += 1
        if self.selected == SHARED:
            self.right.title.configure(text="Shared")
        else:
            index = self.app.guids.index(self.selected) + 1                 if self.selected in self.app.guids else None
            self.right.title.configure(
                text=("Desktop %d" % index) if index else "Closed desktop")
        self.right.count.configure(text="· %d" % len(names))
        if not names:
            hint = ("Drag icons here from the left to show them on every desktop"
                    if self.selected == SHARED else
                    "Drag icons here to show them only on this desktop")
            empty = tk.Label(grid, text=hint, bg=self.p["card"], fg=self.p["dim"],
                             font=("Segoe UI", 9), wraplength=300)
            empty.grid(row=0, column=0, columnspan=max(2, columns), pady=30)

    def paint_chips(self):
        for child in self.chips.winfo_children():
            child.destroy()
        for desktop_id in self.app.guids:
            label = "D%d" % (self.app.guids.index(desktop_id) + 1)
            if desktop_id == self.app.current_id:
                label += " ●"
            self.chip(label, self.selected == desktop_id,
                      lambda d=desktop_id: self.select(d))
        self.chip("Shared", self.selected == SHARED, lambda: self.select(SHARED))
        self.chip("+", False, self.new_desktop)

    def chip(self, text, active, command):
        p = self.p
        label = tk.Label(self.chips, text=text, cursor="hand2", padx=9, pady=5,
                         bg=p["accent"] if active else p["card2"],
                         fg=p["accent_ink"] if active else p["dim"],
                         font=("Segoe UI", 9, "bold" if active else "normal"))
        label.pack(side="left", padx=(0, 5), pady=1)
        label.bind("<Button-1>", lambda e: command())
        return label

    def paint_boxes(self):
        for child in self.boxes_row.winfo_children():
            child.destroy()
        if self.selected == SHARED:
            return
        p = self.p
        groups = self.app.config.get("groups", {}).get(self.selected, [])
        tk.Label(self.boxes_row, text="Boxes:", bg=p["card"], fg=p["dim"],
                 font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 5))
        for index, group in enumerate(groups):
            chip = tk.Label(self.boxes_row, text=group["name"], bg=p["card2"],
                            fg=p["ink"], padx=8, pady=3, cursor="hand2",
                            font=("Segoe UI", 8))
            chip.pack(side="left", padx=(0, 4))
            chip.bind("<Button-3>", lambda e, i=index: self.box_menu(e, i))
        add = tk.Label(self.boxes_row, text="+ box", bg=p["card2"], fg=p["dim"],
                       padx=8, pady=3, cursor="hand2", font=("Segoe UI", 8))
        add.pack(side="left")
        add.bind("<Button-1>", lambda e: self.app.new_group(self.selected))

    # --------------------------------------------------------------- actions
    def select(self, place):
        self.selected = place
        self.paint_chips()
        self.paint_place()
        self.paint_boxes()

    def new_desktop(self):
        messagebox.showinfo(
            core.APP_NAME,
            "Press Win + Ctrl + D to create a new virtual desktop, then click"
            + chr(10) + "“Refresh lists”. It will appear here as a new button.")

    def open_icon(self, name, path):
        if str(name).startswith("::"):
            target = SHELL_TARGETS.get(name)
            if target:
                try:
                    subprocess.Popen(["explorer.exe", target], close_fds=True)
                except OSError:
                    pass
            return
        if path is not None and Path(path).exists():
            try:
                os.startfile(str(path))
            except OSError:
                pass

    def icon_menu(self, name, path, event):
        p = self.p
        menu = tk.Menu(self.parent, tearoff=0, bg=p["card"], fg=p["ink"],
                       activebackground=p["accent"], activeforeground=p["accent_ink"])
        menu.add_command(label="Open", command=lambda: self.open_icon(name, path))
        if str(name).startswith("::"):
            menu.add_separator()
            visible = shell_visible(name)
            menu.add_command(
                label="Hide it from the desktop" if visible else "Show it on the desktop",
                command=lambda: self.toggle_shell(name))
            where = self.selected if self.selected != SHARED else self.app.current_id
            boxes = self.app.config.get("groups", {}).get(where, [])
            if boxes:
                sub = tk.Menu(menu, tearoff=0, bg=p["card"], fg=p["ink"],
                              activebackground=p["accent"],
                              activeforeground=p["accent_ink"])
                for group in boxes:
                    inside = name in group.get("items", [])
                    sub.add_command(
                        label=("Remove from " if inside else "Put in ") + group["name"],
                        command=lambda g=group: self.toggle_in_box(name, g))
                menu.add_cascade(label="Box", menu=sub)
            else:
                menu.add_command(
                    label="Put it in a new box on this desktop",
                    command=lambda: self.toggle_in_box(name, self.box_for(where)))
            menu.tk_popup(event.x_root, event.y_root)
            return
        menu.add_separator()
        in_place = name in self.place_names(self.inventory())
        if in_place:
            where = "Shared" if self.selected == SHARED else "this desktop"
            menu.add_command(label="Take it off " + where,
                             command=lambda: self.assign(name, PARKED))
        for desktop_id in self.app.guids:
            label = "Put on Desktop %d" % (self.app.guids.index(desktop_id) + 1)
            menu.add_command(label=label,
                             command=lambda d=desktop_id: self.assign(name, d))
        menu.add_command(label="Show on every desktop (Shared)",
                         command=lambda: self.assign(name, SHARED))
        menu.tk_popup(event.x_root, event.y_root)

    def _move_file(self, path, folder):
        try:
            folder.mkdir(parents=True, exist_ok=True)
            move = getattr(core, "settle", None)
            if move is not None:
                move(Path(path), folder / Path(path).name)
            else:
                destination = folder / Path(path).name
                if not destination.exists():
                    shutil.move(str(path), str(destination))
        except OSError:
            pass

    def assign(self, name, target):
        app = self.app
        config = app.config
        special = str(name).startswith("::")
        if special and target in (PARKED,):
            return
        if special and target != SHARED:
            # the Windows icons can live inside a box of the chosen desktop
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
                self._move_file(path, core.desktop_dir())
        elif target == PARKED:
            # take it off every desktop: the file waits in profiles\_not_placed,
            # so Windows stops showing it and it sits in "All icons" until it is
            # given a desktop. On Desktop 1 this used to move the file to the
            # desktop it was already on - a menu entry that did nothing.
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
                    self._move_file(path, core.desktop_dir())
                else:
                    self._move_file(path, core.PROFILES_DIR / target)

        core.save_config(config)
        try:
            core.sync_icons(config, app.current_id)
            core.refresh_desktop()
        except Exception:
            pass
        if kind == "box":
            try:
                app.on_groups_changed()
            except Exception:
                pass
        # after placing something, go back to the "what is left" list
        self.show_all = False
        self.refresh()

    # ----------------------------------------------------------- drag & drop
    def begin_drag(self, name, event):
        self.drag = {"name": name, "x": event.x_root, "y": event.y_root, "moved": False}
        self.ghost = None

    def move_drag(self, event):
        drag = self.drag
        if drag is None:
            return
        if not drag["moved"]:
            if abs(event.x_root - drag["x"]) < 6 and abs(event.y_root - drag["y"]) < 6:
                return
            drag["moved"] = True
            self.make_ghost(drag["name"])
        if self.ghost is not None:
            try:
                self.ghost.geometry("+%d+%d" % (event.x_root + 14, event.y_root + 12))
            except tk.TclError:
                self.ghost = None
        self.highlight(event.x_root, event.y_root)

    def make_ghost(self, name):
        try:
            p = self.p
            self.ghost = tk.Toplevel(self.parent)
            self.ghost.overrideredirect(True)
            self.ghost.attributes("-topmost", True)
            self.ghost.attributes("-alpha", 0.9)
            tk.Label(self.ghost, text=label_of(name)[:22], bg=p["accent"],
                     fg=p["accent_ink"], font=("Segoe UI", 8, "bold"),
                     padx=8, pady=4).pack()
        except tk.TclError:
            self.ghost = None

    def area_at(self, x, y):
        widget = self.parent.winfo_containing(x, y)
        while widget is not None:
            if widget is self.right_canvas:
                return "place"
            widget = getattr(widget, "master", None)
        return None

    def highlight(self, x, y):
        p = self.p
        hot = self.area_at(x, y) == "place"
        self.right_canvas.configure(highlightbackground=p["accent"] if hot else p["line"])

    def end_drag(self, event):
        drag, self.drag = self.drag, None
        if self.ghost is not None:
            try:
                self.ghost.destroy()
            except tk.TclError:
                pass
            self.ghost = None
        self.right_canvas.configure(highlightbackground=self.p["line"])
        if drag is None or not drag["moved"]:
            return
        if self.area_at(event.x_root, event.y_root) == "place" and self.selected:
            self.assign(drag["name"], self.selected)

    def box_menu(self, event, index):
        p = self.p
        groups = self.app.config.get("groups", {}).get(self.selected, [])
        if index >= len(groups):
            return
        menu = tk.Menu(self.parent, tearoff=0, bg=p["card"], fg=p["ink"],
                       activebackground=p["accent"], activeforeground=p["accent_ink"])
        menu.add_command(label="Rename / colour…",
                         command=lambda: self.app.rename_group(self.selected,
                                                               _Pick(index)))
        menu.add_command(label="Delete box (icons go back to the desktop)",
                         command=lambda: self.app.delete_group(self.selected,
                                                               _Pick(index)))
        menu.tk_popup(event.x_root, event.y_root)

    def apply_theme(self):
        self.refresh()


class _Pick:
    """Looks like a listbox selection so the older box actions still work."""

    def __init__(self, index):
        self.index = index

    def curselection(self):
        return (self.index,)
