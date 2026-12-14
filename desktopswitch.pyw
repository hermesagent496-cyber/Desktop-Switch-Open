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
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ui_qt import main  # noqa: E402

if __name__ == "__main__":
    main()
