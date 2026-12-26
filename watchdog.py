#!/usr/bin/env pythonw
# -*- coding: utf-8 -*-
"""Hidden guardian for Desktop Switch.

Started by the UI after the boxes are on screen, as a detached process.  It does
nothing while the main process is alive.  If the main process disappears
without writing the clean-exit flag - a hard crash, a fatal Qt exception, a
kill from Task Manager - it returns every parked icon to the desktop so the
user never sees an empty desktop with missing boxes.
"""
import sys
import time
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import core  # noqa: E402  (path must be set first)

POLL_SECONDS = 1.0
RELAUNCH_GRACE = 3.0


def main():
    if len(sys.argv) < 2:
        return
    try:
        parent = int(sys.argv[1])
    except ValueError:
        return

    try:
        while core.pid_alive(parent):
            time.sleep(POLL_SECONDS)
    except Exception:
        pass

    # A relaunching instance needs a moment to overwrite the session marker.
    # When that happens the new instance owns the icons and we must not move
    # them out from under it.
    time.sleep(RELAUNCH_GRACE)
    try:
        if core.CLEAN_EXIT_FILE.exists():
            return
        owner = core.SESSION_FILE.read_text(encoding="ascii").strip()
        if owner != str(parent) and core.pid_alive(int(owner)):
            core.log("watchdog: new instance " + owner + " took over")
            return
    except Exception:
        pass

    try:
        core.log("watchdog: main process " + str(parent) + " is gone, restoring")
        core.restore_crashed()
    except Exception as exc:
        try:
            core.log("watchdog restore failed: " + repr(exc))
        except Exception:
            pass


if __name__ == "__main__":
    main()
