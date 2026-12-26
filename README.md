![Desktop Switch](assets/banner.png)

<p align="center">
  <img src="icons/Desktop_Switch_512.png" width="140" alt="Desktop Switch logo">
</p>

# Desktop Switch

**Every desktop. Its own icons. Its own boxes. Its own wallpaper.** Different icons, boxes and wallpaper on **every** Windows virtual desktop — in one tool.

Windows gives you multiple virtual desktops, but the same pile of icons follows you everywhere. Desktop Switch fixes that:

- **Different icons on every desktop** — work here, personal there, gaming on the third. Switch desktop (Ctrl+Win+arrow) and the icons switch with it.
- **Shared icons** everywhere, for whatever you want to see on all desktops.
- **Fences-style boxes** — their own on each desktop. Drag files in straight from Explorer.
- **Wallpaper per desktop and per monitor.**
- **Ready-made presets** — Work, Personal and Gaming, with a one-click setup for each desktop.
- **Safety first:** your icons are never deleted. If the app crashes, a watchdog restores everything automatically, and settings are backed up automatically.
- **English and Greek** interface, **fully local** — no internet, no accounts, no ads.

![Desktop Switch — real screenshot](assets/screenshot-main.png)

*Real screenshot from a clean Windows Sandbox with demo shortcuts (the header shows “Unavailable” because Windows Sandbox does not provide the Windows 11 virtual-desktop API).*

## What makes it different?

Most tools solve only one part of the problem: Fences-style apps organise icons into boxes but do not give each virtual desktop its own real icons, and desktop switchers show or hide icons per desktop but have no boxes or per-desktop wallpaper. Desktop Switch does all of it together:

- **Real icons per desktop**, not just hidden or filtered icons.
- **Boxes per desktop**, with files dragged in from Explorer.
- **Wallpaper per desktop and per monitor.**
- **Crash recovery and automatic settings backup** — your icons are never deleted.
- **Fully offline, no account, no telemetry**, with English and Greek interfaces.
- **Free edition that never expires**, with every feature included. Open source under GPLv3.

## How we compare

| | Box tools (Fences-style) | Desktop switchers | Desktop Switch |
| --- | --- | --- | --- |
| Different real icons on each Windows desktop | No | Yes | **Yes** |
| Fences-style boxes on each desktop | Yes | No | **Yes** |
| Wallpaper per desktop and per monitor | No | Partial | **Yes** |
| Icons restored if the app crashes | No | No | **Yes** |
| Greek interface, fully offline | No | No | **Yes** |

*Based on public product pages, December 2026. “Box tools” means Fences-style organisers; “desktop switchers” means tools that show or hide icons per virtual desktop. Some products offer part of this separately.*

## Download

Download the ready-to-use portable build from the latest GitHub release:

**[Download Desktop Switch (free) — GitHub Releases](https://github.com/hermesagent496-cyber/Desktop-Switch-Open/releases/latest)**

The ZIP contains `Desktop Switch.exe`, the `icons` folder, the license files and the README. No installation is required: extract the ZIP to any folder you like and run `Desktop Switch.exe` from there.

Requirements: Windows 10 (build 19041 or newer, 64-bit) or Windows 11.

> The executable is not code-signed, so Windows may show a SmartScreen warning. Click **More info → Run anyway** to start it. The download is served from the official GitHub release page.

## Language

The fresh-install default interface is **English**. Greek is included: switch it from **Settings → Language** (or **Ρυθμίσεις → Γλώσσα** once Greek is active).

## A free edition that stays free

This edition is **free and never expires**. Every feature is included at no cost. The application is open source under GPLv3, so you can download, run, study and modify it freely.

## Run from source

Requirements: Windows 10 (19041+) / Windows 11, Python 3.11+.

```powershell
pip install PyQt6 Pillow
pythonw desktopswitch.pyw
```

`winsdk` is optional and only needed for the Windows startup-task integration; running from source works without it.

To build your own portable executable and release ZIP:

```powershell
pip install pyinstaller
python scripts\build_portable.py
```

The same script is used by the GitHub Actions workflow (`.github/workflows/build.yml`). It reads the version from `core.py`, embeds the Windows file metadata (product name and version) and writes the ZIP to `dist\Desktop-Switch-v<version>-win64.zip`.

## Privacy

Desktop Switch runs fully offline on your computer. It does not collect, store or send any personal data, telemetry or usage information, and it does not require an account or an internet connection. **This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it.** The optional "Write to the developer" form only opens your own email program; nothing is sent unless you choose to send it.

## Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org).

- Committers and reviewers: [Theodor Nikoles (@hermesagent496-cyber)](https://github.com/hermesagent496-cyber) — project owner and sole maintainer.
- Approvers: [Theodor Nikoles (@hermesagent496-cyber)](https://github.com/hermesagent496-cyber) — every signing request is approved manually before a release is signed.

The automated build and signing setup is documented in [SIGNPATH.md](SIGNPATH.md).

## License

This source code is **open source under GPLv3** (see `LICENSE`). You can download it, run it and modify it freely.

The third-party components and their licenses are listed in `THIRD-PARTY-LICENSES.txt`.

## Contact

From inside the app: **Info → Write to the developer** (categories: Problem / bug, Suggestion, Question, Other).

Or by email: **gia2efarmoges@gmail.com**

---

*Desktop Switch © Theodor Nikoles. Distributed under GPLv3 — see `LICENSE` and `THIRD-PARTY-LICENSES.txt`.*
