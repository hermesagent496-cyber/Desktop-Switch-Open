![Desktop Switch](assets/banner.png)

# Desktop Switch

**Every desktop. Its own icons. Its own boxes. Its own wallpaper.** Different icons, boxes and wallpaper on **every** Windows virtual desktop — in one tool.

Windows gives you multiple virtual desktops, but the same pile of icons follows you everywhere. Desktop Switch fixes that:

- **Different icons on every desktop** — work here, personal there, gaming on the third. Switch desktop (Ctrl+Win+arrow) and the icons switch with it.
- **Shared icons** everywhere, for whatever you want to see on all desktops.
- **Fences-style boxes** — their own on each desktop. Drag files in straight from Explorer.
- **Wallpaper per desktop and per monitor.**
- **Safety first:** your icons are never deleted. If the app crashes, a watchdog restores everything automatically, and settings are backed up automatically.
- **English and Greek** interface, **fully local** — no internet, no accounts, no ads.

![Desktop Switch compared with other tools](assets/compare.png)

## How we compare

| | Box tools (Fences-style) | Desktop switchers | Desktop Switch |
| --- | --- | --- | --- |
| Different real icons on each Windows desktop | No | Yes | **Yes** |
| Fences-style boxes on each desktop | Yes | No | **Yes** |
| Wallpaper per desktop and per monitor | No | Partial | **Yes** |
| Icons restored if the app crashes | No | No | **Yes** |
| Greek interface, fully offline | No | No | **Yes** |

*Based on public product pages, December 2026. "Box tools" means Fences-style organisers; "desktop switchers" means tools that show or hide icons per virtual desktop. Some products offer part of this separately.*

![Without and with Desktop Switch](assets/before-after.png)

## Every desktop, its own setup

![Three desktops with different icons](assets/three-desktops.png)

*The images above are illustrative mockups, not real screenshots.*

## License and editions

This source code is **open source under GPLv3** (see `LICENSE`). You can download it, run it and modify it freely.

The ready-to-use packaged edition in the Microsoft Store is **exactly the same application** — you pay only for convenience: one-click installation, automatic updates from the Store, and a 14-day free trial with everything included before the one-time purchase. (The Store release is in preparation.)

## Run from source

Requirements: Windows 10 (19041+) / Windows 11, Python 3.11+.

```powershell
pip install PyQt6 Pillow winsdk
pythonw desktopswitch.pyw
```

`winsdk` is only needed by the packaged (MSIX) build for the startup task; running from source works without it.

## Building the Store package (MSIX)

With the Windows SDK and PyInstaller installed:

```powershell
.\scripts\build-store-package.ps1
```

The script generates the icon assets (`scripts\make_assets.py`), builds both executables (main app + watchdog), assembles the package from `packaging\AppxManifest.xml` and packs it with `makeappx`. The identity in the manifest is a placeholder — the final one is issued by Partner Center at publishing time.

## Contact

From inside the app: **Info → Write to the developer** (form with categories: Problem / bug, Suggestion, Question, Other).
Or by email: gia2efarmoges@gmail.com

---

*Desktop Switch © Theodor Nikoles. Distributed under GPLv3 — see `LICENSE` and `THIRD-PARTY-LICENSES.txt`.*
