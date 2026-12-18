"""Read the tags of an audio file (Rekordbox doesn't when a track is added directly)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Tags:
    title: str
    artist: str = ""
    album: str = ""
    genre: str = ""
    year: int | None = None
    length_s: int = 0


def read_tags(path: Path) -> Tags:
    """Title falls back to the file name. Never raises for an unreadable file."""
    path = Path(path)
    try:
        import mutagen

        audio = mutagen.File(str(path), easy=True)
    except Exception:
        audio = None
    if audio is None:
        return Tags(title=path.stem)

    def first(key: str) -> str:
        try:
            values = audio.get(key) or []
        except Exception:
            return ""
        return str(values[0]).strip() if values else ""

    year = None
    match = re.match(r"\d{4}", first("date"))
    if match:
        year = int(match.group())
    length = 0
    info = getattr(audio, "info", None)
    if info is not None and getattr(info, "length", None):
        length = int(info.length)
    return Tags(
        title=first("title") or path.stem,
        artist=first("artist"),
        album=first("album"),
        genre=first("genre"),
        year=year,
        length_s=length,
    )
