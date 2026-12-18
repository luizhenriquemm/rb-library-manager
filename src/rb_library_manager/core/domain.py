"""The app's own model of a Rekordbox library (architecture principle 1).

Modules only see these objects, never SQL or XML. They are plain, immutable
values, so they can be built in a worker thread and handed to the UI.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from pathlib import Path

from .capabilities import Capability


class PlaylistKind(Enum):
    PLAYLIST = 0
    FOLDER = 1
    SMART = 4


@dataclass(frozen=True, slots=True)
class Track:
    id: str
    title: str
    artist: str
    album: str
    genre: str
    key: str
    bpm: float | None
    length_s: int
    rating: int
    path: str
    file_size: int
    file_type: str
    bitrate: int
    sample_rate: int
    date_added: date | None
    analysed: bool
    my_tag_ids: tuple[str, ...] = ()
    # Rekordbox's built-in sampler sounds are Collection entries too.
    in_sampler: bool = False


@dataclass(frozen=True, slots=True)
class Playlist:
    id: str
    name: str
    parent_id: str | None
    kind: PlaylistKind
    seq: int
    # For smart playlists: the tracks that match the rules when the library was loaded.
    track_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class MyTag:
    id: str
    name: str
    group_id: str | None
    is_group: bool


@dataclass(frozen=True, slots=True)
class Cue:
    track_id: str
    kind: int
    position_ms: int
    end_ms: int | None
    comment: str


@dataclass(frozen=True)
class SourceInfo:
    """Where a library came from."""

    kind: str
    location: Path
    rekordbox_version: str | None
    capabilities: frozenset[Capability]
    loaded_at: datetime
    # SHA-256 of the database as it was read. Writing refuses if the file changed since.
    fingerprint: str | None = None


@dataclass(frozen=True)
class Library:
    source: SourceInfo
    tracks: dict[str, Track]
    playlists: dict[str, Playlist]
    my_tags: dict[str, MyTag]
    cues: dict[str, tuple[Cue, ...]] = field(default_factory=dict)
    history_sessions: int = 0

    def playlists_of_kind(self, kind: PlaylistKind) -> list[Playlist]:
        return [p for p in self.playlists.values() if p.kind is kind]

    def children(self, parent_id: str | None) -> list[Playlist]:
        """Playlists and folders directly under a folder (None for the top level), in order."""
        return sorted(
            (p for p in self.playlists.values() if p.parent_id == parent_id),
            key=lambda p: p.seq,
        )

    def tracks_in(self, playlist_id: str) -> Iterator[Track]:
        for track_id in self.playlists[playlist_id].track_ids:
            track = self.tracks.get(track_id)
            if track is not None:
                yield track
