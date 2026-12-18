"""Changes a module proposes (architecture principle 3). Nothing here writes anything.

A change is plain data. The core previews it, and the source's writer applies it.
New kinds of change are added as modules need them.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from PySide6.QtCore import QCoreApplication


@dataclass(frozen=True)
class CreatePlaylist:
    name: str
    track_ids: tuple[str, ...] = ()
    parent_id: str | None = None

    def describe(self) -> str:
        text = QCoreApplication.translate(
            "Changes", "Create playlist “{0}” with %n track(s)", None, len(self.track_ids)
        )
        return text.format(self.name)


@dataclass(frozen=True)
class AddToPlaylist:
    playlist_id: str
    playlist_name: str
    track_ids: tuple[str, ...]

    def describe(self) -> str:
        text = QCoreApplication.translate(
            "Changes", "Add %n track(s) to playlist “{0}”", None, len(self.track_ids)
        )
        return text.format(self.playlist_name)


# A track added in the same apply has no ID yet: changes refer to it as "new:<ref>".
NEW_TRACK_PREFIX = "new:"


def new_track_ref() -> str:
    return NEW_TRACK_PREFIX + uuid.uuid4().hex


@dataclass(frozen=True)
class AddTrack:
    """Add an audio file to the Collection. Rekordbox analyzes it later."""

    ref: str
    path: str
    title: str
    artist: str = ""
    album: str = ""
    genre: str = ""
    year: int | None = None

    def describe(self) -> str:
        text = QCoreApplication.translate("Changes", "Add “{0}” to the Collection ({1})")
        return text.format(self.title, self.path)


@dataclass(frozen=True)
class RelinkTrack:
    """Point a track whose file is missing to the file where it is now."""

    track_id: str
    title: str
    old_path: str
    new_path: str

    def describe(self) -> str:
        text = QCoreApplication.translate("Changes", "Point “{0}” to {1}")
        return text.format(self.title, self.new_path)


@dataclass(frozen=True)
class RemoveTrack:
    """Remove a track from the Collection, as Rekordbox's "Remove from Collection" does.

    It leaves every playlist, and its cues, My Tags and history go with it (D17).
    The file itself stays, unless a TrashFile change is queued with it.
    """

    track_id: str
    title: str
    path: str
    playlists: tuple[str, ...] = ()  # names of the playlists it leaves, for the preview

    def describe(self) -> str:
        if not self.playlists:
            text = QCoreApplication.translate("Changes", "Remove “{0}” from the Collection")
            return text.format(self.title)
        text = QCoreApplication.translate(
            "Changes",
            "Remove “{0}” from the Collection and from %n playlist(s): {1}",
            None,
            len(self.playlists),
        )
        return text.format(self.title, ", ".join(self.playlists))


@dataclass(frozen=True)
class RemoveRepeats:
    """Keep only the first entry of a track that appears more than once in a playlist."""

    playlist_id: str
    playlist_name: str
    track_id: str
    title: str
    count: int  # entries removed

    def describe(self) -> str:
        text = QCoreApplication.translate(
            "Changes",
            "Remove %n repeated entry(ies) of “{0}” from playlist “{1}”",
            None,
            self.count,
        )
        return text.format(self.title, self.playlist_name)


@dataclass(frozen=True)
class TrashFile:
    """Move a file to the system trash (D17). Never a permanent delete."""

    path: str

    def describe(self) -> str:
        text = QCoreApplication.translate("Changes", "Move {0} to the trash")
        return text.format(self.path)


Change = (
    CreatePlaylist
    | AddToPlaylist
    | AddTrack
    | RelinkTrack
    | RemoveTrack
    | RemoveRepeats
    | TrashFile
)


def touches_library(change: Change) -> bool:
    """True for changes written to the library database; False for file-only changes."""
    return not isinstance(change, TrashFile)


@dataclass(frozen=True)
class ChangeSet:
    """A group of changes from one action, applied together or not at all."""

    title: str
    changes: tuple[Change, ...]
    module_id: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
