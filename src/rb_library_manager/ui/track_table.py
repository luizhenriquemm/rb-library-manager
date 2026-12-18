"""A sortable, filterable list of tracks that plays through the shared player (D14).

Modules reuse it for any list of tracks. To play: double-click or Enter plays the
row, Space plays or pauses it, Left and Right skip back and forward.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import (
    QAbstractTableModel,
    QLocale,
    QModelIndex,
    QPersistentModelIndex,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableView, QWidget

from ..core.domain import Track
from ..core.player import SEEK_STEP_MS, NowPlaying, Player
from ..resources import icon
from .player_bar import format_time

SORT_ROLE = Qt.ItemDataRole.UserRole + 1

COLUMN_STATE, COLUMN_TITLE, COLUMN_ARTIST, COLUMN_BPM, COLUMN_KEY, COLUMN_LENGTH, COLUMN_TYPE = (
    range(7)
)


class TrackTableModel(QAbstractTableModel):
    def __init__(self, player: Player, parent=None) -> None:
        super().__init__(parent)
        self.player = player
        self.tracks: list[Track] = []
        self._headers = [
            "",
            self.tr("Title"),
            self.tr("Artist"),
            self.tr("BPM"),
            self.tr("Key"),
            self.tr("Length"),
            self.tr("Type"),
        ]
        player.item_changed.connect(self._refresh_state)
        player.playing_changed.connect(lambda _: self._refresh_state())

    def set_tracks(self, tracks: Sequence[Track]) -> None:
        self.beginResetModel()
        self.tracks = list(tracks)
        self.endResetModel()

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex | None = None) -> int:
        return 0 if parent is not None and parent.isValid() else len(self.tracks)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex | None = None) -> int:
        return 0 if parent is not None and parent.isValid() else len(self._headers)

    def headerData(self, section: int, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self._headers[section]
        return None

    def data(self, index: QModelIndex | QPersistentModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        track = self.tracks[index.row()]
        column = index.column()
        if role == Qt.ItemDataRole.DecorationRole and column == COLUMN_STATE:
            current = self.player.current
            if current is not None and current.track_id == track.id:
                return icon("pause" if self.player.is_playing else "play")
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            return self._display(track, column)
        if role == SORT_ROLE:
            return self._sort_key(track, column)
        if role == Qt.ItemDataRole.ToolTipRole and column == COLUMN_TITLE:
            return track.path
        if role == Qt.ItemDataRole.TextAlignmentRole and column in (COLUMN_BPM, COLUMN_LENGTH):
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return None

    def _display(self, track: Track, column: int):
        if column == COLUMN_TITLE:
            return track.title
        if column == COLUMN_ARTIST:
            return track.artist
        if column == COLUMN_BPM:
            return QLocale().toString(track.bpm, "f", 2) if track.bpm else ""
        if column == COLUMN_KEY:
            return track.key
        if column == COLUMN_LENGTH:
            return format_time(track.length_s * 1000)
        if column == COLUMN_TYPE:
            return track.file_type
        return None

    def _sort_key(self, track: Track, column: int):
        if column == COLUMN_BPM:
            return track.bpm or 0.0
        if column == COLUMN_LENGTH:
            return track.length_s
        value = self._display(track, column)
        return value.casefold() if isinstance(value, str) else ""

    def _refresh_state(self) -> None:
        if self.tracks:
            top = self.index(0, COLUMN_STATE)
            bottom = self.index(len(self.tracks) - 1, COLUMN_STATE)
            self.dataChanged.emit(top, bottom, [Qt.ItemDataRole.DecorationRole])


class TrackFilter(QSortFilterProxyModel):
    """Matches every word of the filter against title, artist and file name."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setSortRole(SORT_ROLE)
        self._words: list[str] = []

    def set_text(self, text: str) -> None:
        if hasattr(self, "beginFilterChange"):  # Qt 6.10+
            self.beginFilterChange()
            self._words = text.casefold().split()
            self.endFilterChange()
        else:
            self._words = text.casefold().split()
            self.invalidateFilter()

    def filterAcceptsRow(self, row: int, parent) -> bool:
        if not self._words:
            return True
        track = self.sourceModel().tracks[row]
        haystack = f"{track.title} {track.artist} {track.path}".casefold()
        return all(word in haystack for word in self._words)


class TrackTable(QTableView):
    track_activated = Signal(object)  # Track

    def __init__(self, player: Player, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.player = player
        self.source_model = TrackTableModel(player, self)
        self.proxy = TrackFilter(self)
        self.proxy.setSourceModel(self.source_model)
        self.setModel(self.proxy)

        self.setSortingEnabled(True)
        self.sortByColumn(COLUMN_TITLE, Qt.SortOrder.AscendingOrder)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(26)
        header = self.horizontalHeader()
        header.setSectionResizeMode(COLUMN_STATE, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(COLUMN_STATE, 28)
        header.setSectionResizeMode(COLUMN_TITLE, QHeaderView.ResizeMode.Stretch)
        header.resizeSection(COLUMN_ARTIST, 220)
        for column in (COLUMN_BPM, COLUMN_KEY, COLUMN_LENGTH, COLUMN_TYPE):
            header.resizeSection(column, 70)
        self.doubleClicked.connect(lambda index: self.play_row(index, restart=True))

    def set_tracks(self, tracks: Sequence[Track]) -> None:
        self.source_model.set_tracks(tracks)

    def set_filter(self, text: str) -> None:
        self.proxy.set_text(text)

    def track_at(self, index: QModelIndex) -> Track | None:
        if not index.isValid():
            return None
        return self.source_model.tracks[self.proxy.mapToSource(index).row()]

    def selected_tracks(self) -> list[Track]:
        rows = sorted({index.row() for index in self.selectionModel().selectedRows()})
        return [self.track_at(self.proxy.index(row, 0)) for row in rows]

    def play_row(self, index: QModelIndex, restart: bool = False) -> None:
        track = self.track_at(index)
        if track is None:
            return
        item = NowPlaying(Path(track.path), track.title, track.artist, track.id)
        if restart:
            self.player.play(item)
        else:
            self.player.toggle_item(item)
        self.track_activated.emit(track)

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key == Qt.Key.Key_Space:
            self.play_row(self.currentIndex())
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.play_row(self.currentIndex(), restart=True)
        elif key == Qt.Key.Key_Left and self.player.current is not None:
            self.player.skip(-SEEK_STEP_MS)
        elif key == Qt.Key.Key_Right and self.player.current is not None:
            self.player.skip(SEEK_STEP_MS)
        else:
            super().keyPressEvent(event)
