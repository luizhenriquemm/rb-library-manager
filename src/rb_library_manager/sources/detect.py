"""Find the installed Rekordbox and tell whether it is running."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DetectedRekordbox:
    version: str | None
    db_path: Path


def find_rekordbox() -> DetectedRekordbox | None:
    """The newest Rekordbox 6/7 library on this computer, from Rekordbox's own config."""
    from pyrekordbox.config import get_config

    for name in ("rekordbox7", "rekordbox6"):
        try:
            config = get_config(name) or {}
        except Exception:
            continue
        db_path = config.get("db_path")
        if db_path and Path(db_path).is_file():
            return DetectedRekordbox(config.get("version"), Path(db_path))
    return None


def is_rekordbox_running() -> bool:
    from pyrekordbox.utils import get_rekordbox_pid

    try:
        return bool(get_rekordbox_pid())
    except Exception:
        return False
