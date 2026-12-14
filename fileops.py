"""Small file helpers shared by the two halves of the program.

They live in their own module so that desktopswitch.pyw and desktop_groups.py
can use the same code without importing each other.
"""
from pathlib import Path


def free_name(path, start=2, limit=1000):
    """A path that does not exist yet, so an icon is never overwritten.

    "Resolve.lnk" -> "Resolve (2).lnk" -> "Resolve (3).lnk" ...
    If every candidate is taken (practically impossible) the original path is
    returned and the caller's move will fail loudly instead of silently.
    """
    path = Path(path)
    if not path.exists():
        return path
    suffix = path.suffix
    stem = path.name[:-len(suffix)] if suffix else path.name
    for index in range(start, limit):
        candidate = path.with_name(f"{stem} ({index}){suffix}")
        if not candidate.exists():
            return candidate
    return path
