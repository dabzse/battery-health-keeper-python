#!/usr/bin/env python3

"""
Build a portable one-file binary with PyInstaller and archive it.

Run on the target platform (Linux, Windows or macOS):

    pip install pyinstaller
    python tools/build.py

Produces dist/bhk-<os>-<arch>.<tar.xz|zip>.
"""

from __future__ import annotations

import argparse
import os
import platform
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_NAME = "bhk"

ICONS = {
    "win32": "assets/icon.ico",
    "darwin": "assets/icon.icns",
}


def _run(cmd: list[str]) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=ROOT, check=True)


def build() -> Path:
    system = platform.system().lower()          # linux / windows / darwin
    exe = "bhk.exe" if system == "windows" else "bhk"

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",
        "--name", APP_NAME,
        "--clean",
        "--noconfirm",
        "--add-data", f"assets{os.pathsep}assets",
        "--distpath", "dist",
        "--workpath", "build",
        "--specpath", ".",
    ]
    icon = ICONS.get(sys.platform)
    if icon and (ROOT / icon).exists():
        cmd += ["--icon", icon]
    cmd.append("bhk.py")
    _run(cmd)

    binary = ROOT / "dist" / exe
    if not binary.exists():
        raise SystemExit(f"expected output missing: {binary}")
    return binary


def archive(binary: Path) -> Path:
    system = platform.system().lower()
    machine = platform.machine().lower().replace("amd64", "x86_64")
    tag = f"{APP_NAME}-{system}-{machine}"
    out_dir = ROOT / "dist"

    if system == "linux":
        out = out_dir / f"{tag}.tar.xz"
        with tarfile.open(out, "w:xz") as tf:
            tf.add(binary, arcname=APP_NAME)
        # dist/bhk already sits alongside the archive for convenience
    else:
        out = out_dir / f"{tag}.zip"
        exe = "bhk.exe" if system == "windows" else "bhk"
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(binary, arcname=exe)
    print(f"archive: {out}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--skip-build", action="store_true",
                    help="reuse an existing dist/bhk binary")
    args = ap.parse_args()

    binary = ROOT / "dist" / ("bhk.exe" if sys.platform == "win32" else "bhk")
    if args.skip_build and binary.exists():
        print(f"reusing {binary}")
    else:
        binary = build()
    archive(binary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
