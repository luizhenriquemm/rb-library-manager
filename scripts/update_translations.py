"""Refresh the translation sources and compile them.

1. pyside6-lupdate scans the code for tr()/translate() strings and updates
   translations/rb_library_manager_<lang>.ts (existing translations are kept).
2. Translate the new entries in the .ts file (by hand or with Qt Linguist).
3. pyside6-lrelease compiles each .ts into src/rb_library_manager/i18n/*.qm,
   which the app loads at runtime.

Usage: uv run python scripts/update_translations.py [--no-update]
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "src" / "rb_library_manager"
TS_DIR = ROOT / "translations"
QM_DIR = SOURCES / "i18n"
# English is the source language: its file only holds plural forms ("%n track(s)").
LANGUAGES = {"pt_BR": [], "en": ["-pluralonly"]}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--no-update", action="store_true", help="only compile, don't scan the code"
    )
    args = parser.parse_args()

    py_files = sorted(str(p) for p in SOURCES.rglob("*.py"))
    for lang, options in LANGUAGES.items():
        ts = TS_DIR / f"rb_library_manager_{lang}.ts"
        if not args.no_update:
            subprocess.run(
                [
                    "pyside6-lupdate",
                    *py_files,
                    "-no-obsolete",
                    *options,
                    "-target-language",
                    lang,
                    "-ts",
                    str(ts),
                ],
                check=True,
            )
        QM_DIR.mkdir(exist_ok=True)
        qm = QM_DIR / f"rb_library_manager_{lang}.qm"
        subprocess.run(["pyside6-lrelease", str(ts), "-qm", str(qm)], check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
