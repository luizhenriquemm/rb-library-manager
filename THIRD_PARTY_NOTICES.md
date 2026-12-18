# Third-party notices

rb-library-manager is free software under the GNU General Public License, version 3 or later (see [LICENSE](LICENSE)). It uses the software below, under their own licenses.

## Shipped with the app

### Chromaprint `fpcalc` 1.6.2

- Used by the Duplicates module to compute audio fingerprints. It runs as a separate program; the app does not link to it.
- Copyright (C) 2010-2016 Lukas Lalinsky. Chromaprint's own code is under the MIT license; it includes parts of FFmpeg, under the GNU Lesser General Public License 2.1, so the program as a whole is under the **LGPL 2.1**. The `fpcalc` binaries are built with FFmpeg (LGPL 2.1).
- Source code: <https://github.com/acoustid/chromaprint> (release `v1.6.2`, <https://github.com/acoustid/chromaprint/releases/tag/v1.6.2>). FFmpeg: <https://ffmpeg.org>.
- Binary: the official release file, downloaded by [scripts/fetch_fpcalc.py](scripts/fetch_fpcalc.py), which checks its SHA-256. It can be replaced by any other `fpcalc` build: the app also uses one found on the system `PATH`.
- License texts: LGPL 2.1 at <https://www.gnu.org/licenses/old-licenses/lgpl-2.1.html>; Chromaprint's MIT notice below.

```
Copyright (C) 2010-2016  Lukas Lalinsky

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```

## Python packages

Installed as dependencies; each package carries its own license file.

| Package | License |
|---|---|
| PySide6, shiboken6 (Qt for Python) | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only (used under the LGPL 3.0) |
| pyrekordbox | MIT |
| mutagen | GPL-2.0-or-later |
| Send2Trash | BSD-3-Clause |
| SQLAlchemy | MIT |
| sqlcipher3-wheels | zlib/libpng |
| construct | MIT |
| bidict | MPL-2.0 |
| numpy | BSD-3-Clause and others |
| psutil | BSD-3-Clause |
| python-dateutil | BSD-3-Clause |
| packaging | Apache-2.0 OR BSD-2-Clause |
| tzdata | Apache-2.0 |
| typing_extensions | PSF-2.0 |
| keyring | MIT |
| jaraco.classes, jaraco.context, jaraco.functools | MIT |
| more-itertools | MIT |
| pywin32-ctypes (Windows only) | BSD-3-Clause |
