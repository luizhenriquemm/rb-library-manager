"""Loose files logic, without UI: scan folders, compare with the Collection, find matches."""

from __future__ import annotations

import os
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path

from ...core.domain import Library, PlaylistKind, Track
from ...sources.base import CancelledFn, LoadCancelledError, ProgressFn

# Formats Rekordbox plays (ALAC comes in .m4a).
AUDIO_EXTENSIONS = frozenset({".mp3", ".wav", ".aiff", ".aif", ".flac", ".m4a", ".aac"})


class MatchKind(Enum):
    NAME_AND_SIZE = "name_and_size"  # same file name and same size: almost certainly it
    NAME = "name"  # same file name, different size
    SIZE = "size"  # same size, different name (renamed)


@dataclass(frozen=True)
class LooseFile:
    path: Path
    size: int
    modified: datetime
    match: Track | None = None
    match_kind: MatchKind | None = None


@dataclass(frozen=True)
class ScanResult:
    folders: tuple[Path, ...]
    files_seen: int
    loose: tuple[LooseFile, ...]
    missing: tuple[Track, ...]  # Collection tracks whose file is not where Rekordbox expects


def path_key(path: str | Path) -> str:
    """Compare paths the way the file system does: same separators, Unicode form and case.

    macOS stores names decomposed (NFD) and Windows and macOS ignore case by default.
    """
    text = unicodedata.normalize("NFC", str(path).replace("\\", "/"))
    return text.casefold().rstrip("/")


def suggested_folders(library: Library) -> list[Path]:
    """Where the Collection's files live: the common folder per drive, if it isn't the root."""
    by_anchor: dict[str, list[str]] = defaultdict(list)
    for track in library.tracks.values():
        if track.in_sampler or not track.path:
            continue
        folder = Path(track.path).parent
        by_anchor[folder.anchor.casefold()].append(str(folder))
    suggestions = []
    for folders in by_anchor.values():
        try:
            common = Path(os.path.commonpath(folders))
        except ValueError:
            continue
        if len(common.parts) > 1:
            suggestions.append(common)
    return sorted(suggestions)


def scan(
    library: Library,
    folders: list[Path],
    progress: ProgressFn = lambda *_: None,
    cancelled: CancelledFn = lambda: False,
) -> ScanResult:
    known = {path_key(track.path) for track in library.tracks.values()}
    missing = tuple(
        track
        for track in library.tracks.values()
        if track.path and not track.in_sampler and not Path(track.path).is_file()
    )
    by_name: dict[str, list[Track]] = defaultdict(list)
    by_size: dict[int, list[Track]] = defaultdict(list)
    for track in missing:
        by_name[Path(track.path).name.casefold()].append(track)
        if track.file_size:
            by_size[track.file_size].append(track)

    loose: list[LooseFile] = []
    seen = 0
    for folder in folders:
        for root, dirs, files in os.walk(folder):
            if cancelled():
                raise LoadCancelledError
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            for name in files:
                path = Path(root) / name
                if path.suffix.lower() not in AUDIO_EXTENSIONS or name.startswith("._"):
                    continue
                seen += 1
                if seen % 200 == 0:
                    progress(seen, 0, str(path.parent))
                if path_key(path) in known:
                    continue
                try:
                    stat = path.stat()
                except OSError:
                    continue
                match, kind = _best_match(name, stat.st_size, by_name, by_size)
                loose.append(
                    LooseFile(
                        path=path,
                        size=stat.st_size,
                        modified=datetime.fromtimestamp(stat.st_mtime),
                        match=match,
                        match_kind=kind,
                    )
                )
    return ScanResult(tuple(folders), seen, tuple(loose), missing)


def _best_match(name, size, by_name, by_size) -> tuple[Track | None, MatchKind | None]:
    named = by_name.get(name.casefold(), [])
    for track in named:
        if track.file_size == size:
            return track, MatchKind.NAME_AND_SIZE
    if named:
        return named[0], MatchKind.NAME
    sized = by_size.get(size, [])
    if len(sized) == 1:  # a size shared by several missing tracks says nothing
        return sized[0], MatchKind.SIZE
    return None, None


def tracks_in_no_playlist(library: Library) -> list[Track]:
    """Collection tracks in no regular playlist (D18, D19: smart playlists don't count)."""
    listed: set[str] = set()
    for playlist in library.playlists_of_kind(PlaylistKind.PLAYLIST):
        listed.update(playlist.track_ids)
    return [t for t in library.tracks.values() if t.id not in listed and not t.in_sampler]


def smart_playlists_by_track(library: Library) -> dict[str, list[str]]:
    """Names of the smart playlists each track matches, for the extra column (D19)."""
    names: dict[str, list[str]] = defaultdict(list)
    for playlist in sorted(library.playlists_of_kind(PlaylistKind.SMART), key=lambda p: p.name):
        for track_id in playlist.track_ids:
            names[track_id].append(playlist.name)
    return names
