"""Download Chromaprint's fpcalc for this computer into the package (D27).

The binary is not kept in git. Run once after cloning, and when packaging:

    uv run python scripts/fetch_fpcalc.py

It downloads the official release from GitHub, checks its SHA-256, and copies
only the fpcalc program into src/rb_library_manager/bin/.
"""

from __future__ import annotations

import hashlib
import io
import platform
import stat
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

VERSION = "1.6.2"
BASE = f"https://github.com/acoustid/chromaprint/releases/download/v{VERSION}/"
# Asset name and SHA-256, as published on the release page.
ASSETS = {
    "windows-x86_64": (
        f"chromaprint-fpcalc-{VERSION}-windows-x86_64.zip",
        "b74369726676670af3ab0eadff45f960cf969fdf4a87a971ba37eaf8d530e874",
    ),
    "macos-universal": (
        f"chromaprint-fpcalc-{VERSION}-macos-universal.tar.gz",
        "53d9368f96017fb288d74f6ed4d928f7bbbfb2ff81e69b4ef67b6ceeb217d9b2",
    ),
    "linux-x86_64": (
        f"chromaprint-fpcalc-{VERSION}-linux-x86_64.tar.gz",
        "c968ad4a0821592a79b158fb2e1f46cbe0a22a0a1dbc0743c67d68e75d15d2bb",
    ),
}
TARGET = Path(__file__).resolve().parent.parent / "src" / "rb_library_manager" / "bin"


def current_platform() -> str:
    if sys.platform == "win32":
        return "windows-x86_64"
    if sys.platform == "darwin":
        return "macos-universal"
    if sys.platform.startswith("linux") and platform.machine() in ("x86_64", "AMD64"):
        return "linux-x86_64"
    raise SystemExit(f"No fpcalc download for {sys.platform} {platform.machine()}")


def main() -> None:
    name, digest = ASSETS[current_platform()]
    print(f"Downloading {name}…")
    with urllib.request.urlopen(BASE + name) as response:
        data = response.read()
    actual = hashlib.sha256(data).hexdigest()
    if actual != digest:
        raise SystemExit(f"SHA-256 mismatch for {name}: {actual}")
    program = "fpcalc.exe" if name.endswith(".zip") else "fpcalc"
    if name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            member = next(n for n in archive.namelist() if n.endswith("/" + program))
            binary = archive.read(member)
    else:
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            member = next(m for m in archive.getmembers() if m.name.endswith("/" + program))
            binary = archive.extractfile(member).read()
    TARGET.mkdir(parents=True, exist_ok=True)
    destination = TARGET / program
    destination.write_bytes(binary)
    destination.chmod(destination.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    print(f"fpcalc {VERSION} saved to {destination}")


if __name__ == "__main__":
    main()
