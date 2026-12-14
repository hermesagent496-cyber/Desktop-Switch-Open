"""Generate MSIX store logos from icons/Desktop_Switch.ico.

Usage: python scripts/make_assets.py <output Assets dir>
Creates logo44.png, logo71.png, logo150.png, logo310.png.
"""
import sys
from pathlib import Path

from PIL import Image

SIZES = (44, 71, 150, 310)


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: make_assets.py <output Assets dir>")
        return 2
    repo = Path(__file__).resolve().parent.parent
    ico = repo / "icons" / "Desktop_Switch.ico"
    out_dir = Path(sys.argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)
    img = Image.open(ico)
    # ICO may be multi-frame; pick the largest frame.
    try:
        img.size = max(img.info.get("sizes", {(256, 256)}))
    except Exception:
        pass
    img = img.convert("RGBA")
    for s in SIZES:
        resized = img.resize((s, s), Image.LANCZOS)
        resized.save(out_dir / f"logo{s}.png")
    print(f"wrote {len(SIZES)} logos to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
