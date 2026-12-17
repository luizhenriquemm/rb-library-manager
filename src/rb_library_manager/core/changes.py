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


Change = CreatePlaylist | AddToPlaylist


@dataclass(frozen=True)
class ChangeSet:
    """A group of changes from one action, applied together or not at all."""

    title: str
    changes: tuple[Change, ...]
    module_id: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
