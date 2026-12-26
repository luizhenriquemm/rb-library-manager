"""The shared audio player (D14, D17): one player for the whole app, used by every module."""

from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from .domain import Track
from .settings import Settings

SEEK_STEP_MS = 5000


def same_file_key(path: str | Path) -> str:
    """A path in one spelling, so two spellings of the same file compare equal."""
    return os.path.normcase(os.path.abspath(path))


@dataclass(frozen=True)
class NowPlaying:
    """What is loaded in the player. track_id is None for a file outside the Collection."""

    path: Path
    title: str
    artist: str = ""
    track_id: str | None = None


class Player(QObject):
    item_changed = Signal()  # a new item was loaded, or the player was cleared
    playing_changed = Signal(bool)
    position_changed = Signal(int)  # ms
    duration_changed = Signal(int)  # ms
    error = Signal(str)  # user-facing, already translated

    def __init__(self, settings: Settings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.current: NowPlaying | None = None
        self._output = QAudioOutput(self)
        self._output.setVolume(settings.volume)
        self._media = QMediaPlayer(self)
        self._media.setAudioOutput(self._output)
        self._media.playbackStateChanged.connect(
            lambda state: self.playing_changed.emit(
                state == QMediaPlayer.PlaybackState.PlayingState
            )
        )
        self._media.positionChanged.connect(lambda ms: self.position_changed.emit(int(ms)))
        self._media.durationChanged.connect(lambda ms: self.duration_changed.emit(int(ms)))
        self._media.errorOccurred.connect(self._on_error)

    # --- loading --------------------------------------------------------------

    def play_track(self, track: Track) -> None:
        self.play(NowPlaying(Path(track.path), track.title, track.artist, track.id))

    def play_file(self, path: Path) -> None:
        self.play(NowPlaying(Path(path), Path(path).stem))

    def play(self, item: NowPlaying) -> None:
        if not item.path.is_file():
            self.error.emit(self.tr("File not found: {0}").format(item.path))
            return
        self.current = item
        self._media.setSource(QUrl.fromLocalFile(str(item.path)))
        self.item_changed.emit()
        self._media.play()

    def toggle_item(self, item: NowPlaying) -> None:
        """Play/pause if this item is loaded; otherwise start it. What a list row's play does."""
        if self.current is not None and self.current.path == item.path:
            self.toggle()
        else:
            self.play(item)

    def clear(self) -> None:
        self._media.stop()
        self._media.setSource(QUrl())
        self.current = None
        self.item_changed.emit()

    def release(self, paths: Iterable[str | Path]) -> None:
        """Unload the player if it holds one of these files, so they can be moved.

        On Windows a loaded file can't go to the trash.
        """
        if self.current is None:
            return
        if same_file_key(self.current.path) in {same_file_key(p) for p in paths}:
            self.clear()

    # --- transport ------------------------------------------------------------

    def toggle(self) -> None:
        if self.current is None:
            return
        if self.is_playing:
            self._media.pause()
        else:
            self._media.play()

    def pause(self) -> None:
        self._media.pause()

    def seek(self, position_ms: int) -> None:
        self._media.setPosition(max(0, min(position_ms, self.duration)))

    def skip(self, delta_ms: int) -> None:
        self.seek(self.position + delta_ms)

    @property
    def is_playing(self) -> bool:
        return self._media.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    @property
    def position(self) -> int:
        return self._media.position()

    @property
    def duration(self) -> int:
        return self._media.duration()

    # --- volume ---------------------------------------------------------------

    @property
    def volume(self) -> float:
        return self._output.volume()

    def set_volume(self, volume: float) -> None:
        volume = max(0.0, min(volume, 1.0))
        self._output.setVolume(volume)
        self.settings.volume = volume

    # --- errors ---------------------------------------------------------------

    def _on_error(self, _error, message: str) -> None:
        name = self.current.path.name if self.current else ""
        self.error.emit(self.tr("Can't play {0}: {1}").format(name, message))
