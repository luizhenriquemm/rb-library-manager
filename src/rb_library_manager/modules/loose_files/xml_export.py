"""Write loose files to a Rekordbox XML file, for users who prefer to import (D16).

Rekordbox imports from XML through its "rekordbox xml" view: nothing touches master.db.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from pyrekordbox.rbxml import RekordboxXml

from ... import __version__
from ...core.tags import Tags


def export_xml(
    destination: Path,
    files: Sequence[tuple[Path, Tags]],
    playlist_name: str | None = None,
) -> None:
    xml = RekordboxXml(name="rb-library-manager", version=__version__, company="")
    ids = []
    for number, (path, tags) in enumerate(files, start=1):
        attributes = {
            "TrackID": number,
            "Name": tags.title,
            "Artist": tags.artist,
            "Album": tags.album,
            "Genre": tags.genre,
            "Kind": _kind(path),
            "Size": path.stat().st_size if path.exists() else 0,
            "TotalTime": tags.length_s,
        }
        if tags.year:
            attributes["Year"] = tags.year
        xml.add_track(str(path), **attributes)
        ids.append(number)
    if playlist_name:
        playlist = xml.add_playlist(playlist_name)
        for track_id in ids:
            playlist.add_track(track_id)
    xml.save(str(destination))


def _kind(path: Path) -> str:
    kinds = {
        ".mp3": "MP3 File",
        ".wav": "WAV File",
        ".aiff": "AIFF File",
        ".aif": "AIFF File",
        ".flac": "FLAC File",
        ".m4a": "M4A File",
        ".aac": "AAC File",
    }
    return kinds.get(path.suffix.lower(), "")
