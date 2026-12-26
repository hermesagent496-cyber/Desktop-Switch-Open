"""Build the portable Windows release ZIP from the checked-out source.

Used locally and by GitHub Actions so every reviewed release is built the same
way from the source in this repository.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def app_version() -> str:
    text = (ROOT / "core.py").read_text(encoding="utf-8")
    match = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if not match:
        raise SystemExit("APP_VERSION not found in core.py")
    return match.group(1)


def version_tuple(version: str) -> tuple[int, int, int, int]:
    parts = [int(p) for p in re.findall(r"\d+", version)]
    if not parts:
        raise SystemExit(f"Invalid version: {version}")
    parts = (parts + [0, 0, 0, 0])[:4]
    return tuple(parts)  # type: ignore[return-value]


def write_version_file(path: Path, version: str) -> None:
    v = version_tuple(version)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={v},
    prodvers={v},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('CompanyName', 'Theodor Nikoles'),
        StringStruct('FileDescription', 'Desktop Switch'),
        StringStruct('FileVersion', '{version}'),
        StringStruct('InternalName', 'Desktop Switch'),
        StringStruct('LegalCopyright', 'Copyright (c) Theodor Nikoles. GPLv3.'),
        StringStruct('OriginalFilename', 'Desktop Switch.exe'),
        StringStruct('ProductName', 'Desktop Switch'),
        StringStruct('ProductVersion', '{version}')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""",
        encoding="utf-8",
    )


def package(version: str) -> int:
    exe = ROOT / "dist" / "Desktop Switch.exe"
    if not exe.exists():
        raise SystemExit(f"Missing {exe}")

    stage = ROOT / "dist" / f"Desktop-Switch-v{version}-win64"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    shutil.copy2(exe, stage / "Desktop Switch.exe")
    shutil.copytree(ROOT / "icons", stage / "icons")
    for name in ("LICENSE", "README.md", "THIRD-PARTY-LICENSES.txt"):
        shutil.copy2(ROOT / name, stage / name)

    zip_path = ROOT / "dist" / f"Desktop-Switch-v{version}-win64.zip"
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(stage).as_posix())

    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    print(f"Built {zip_path} ({zip_path.stat().st_size} bytes)")
    print(f"SHA256 {digest}")
    return 0


def main() -> int:
    version = app_version()

    if "--repackage" in sys.argv[1:]:
        return package(version)

    version_file = ROOT / "build" / "version_info.txt"
    write_version_file(version_file, version)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        "Desktop Switch",
        "--version-file",
        str(version_file),
        "--icon",
        str(ROOT / "icons" / "Desktop_Switch.ico"),
        "--collect-submodules",
        "PIL",
        str(ROOT / "desktopswitch.pyw"),
    ]
    subprocess.run(cmd, cwd=ROOT, check=True)

    exe = ROOT / "dist" / "Desktop Switch.exe"
    if not exe.exists():
        raise SystemExit(f"PyInstaller did not create {exe}")

    return package(version)


if __name__ == "__main__":
    raise SystemExit(main())
