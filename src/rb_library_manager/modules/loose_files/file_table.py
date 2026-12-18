"""The list of loose files: play any of them, see which missing track each may be."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import (
    QAbstractTableModel,
    QDateTime,
    QLocale,
    QModelIndex,
    QPersistentModelIndex,
    QSortFilterProxyModel,
    Qt,
)
from PySide6.QtWidgets import QHeaderView, QWidget

from ...core.player import NowPlaying, Player
from ...resources import icon
from ...ui.playable_table import PlayableTable
from ...ui.track_table import SORT_ROLE
from .logic import LooseFile, MatchKind, path_key

(
    COLUMN_STATE,
    COLUMN_NAME,
    COLUMN_FOLDER,
    COLUMN_SIZE,
    COLUMN_MODIFIED,
    COLUMN_MATCH,
    COLUMN_PENDING,
) = range(7)


class FileTableModel(QAbstractTableModel):
    def __init__(self, player: Player, parent=None) -> None:
        super().__init__(parent)
        self.player = player
        self.files: list[LooseFile] = []
        self.pending: dict[str, str] = {}  # path_key -> what is queued for the file
        self._headers = [
            "",
            self.tr("File"),
            self.tr("Folder"),
            self.tr("Size"),
            self.tr("Modified"),
            self.tr("Missing track it may be"),
            self.tr("Pending"),
        ]
        player.item_changed.connect(self._refresh_state)
        player.playing_changed.connect(lambda _: self._refresh_state())

    def set_files(self, files: Sequence[LooseFile]) -> None:
        self.beginResetModel()
        self.files = list(files)
        self.endResetModel()

    def set_pending(self, pending: dict[str, str]) -> None:
        self.pending = pending
        if self.files:
            top = self.index(0, COLUMN_PENDING)
            self.dataChanged.emit(top, self.index(len(self.files) - 1, COLUMN_PENDING))

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex | None = None) -> int:
        return 0 if parent is not None and parent.isValid() else len(self.files)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex | None = None) -> int:
        return 0 if parent is not None and parent.isValid() else len(self._headers)

    def headerData(self, section: int, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self._headers[section]
        return None

    def data(self, index: QModelIndex | QPersistentModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        file = self.files[index.row()]
        column = index.column()
        if role == Qt.ItemDataRole.DecorationRole and column == COLUMN_STATE:
            current = self.player.current
            if current is not None and current.track_id is None and current.path == file.path:
                return icon("pause" if self.player.is_playing else "play")
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            return self._display(file, column)
        if role == SORT_ROLE:
            if column == COLUMN_SIZE:
                return file.size
            if column == COLUMN_MODIFIED:
                return file.modified.timestamp()
            value = self._display(file, column)
            return value.casefold() if isinstance(value, str) else ""
        if role == Qt.ItemDataRole.ToolTipRole:
            if column in (COLUMN_NAME, COLUMN_FOLDER):
                return str(file.path)
            if column == COLUMN_MATCH and file.match is not None:
                return self._match_tooltip(file)
        if role == Qt.ItemDataRole.TextAlignmentRole and column == COLUMN_SIZE:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return None

    def _display(self, file: LooseFile, column: int):
        if column == COLUMN_NAME:
            return file.path.name
        if column == COLUMN_FOLDER:
            return str(file.path.parent)
        if column == COLUMN_SIZE:
            return QLocale().formattedDataSize(file.size)
        if column == COLUMN_MODIFIED:
            moment = QDateTime.fromSecsSinceEpoch(int(file.modified.timestamp()))
            return QLocale().toString(moment, QLocale.FormatType.ShortFormat)
        if column == COLUMN_MATCH:
            if file.match is None:
                return ""
            track = file.match
            name = f"{track.artist} – {track.title}" if track.artist else track.title
            return f"{name} ({self._match_label(file.match_kind)})"
        if column == COLUMN_PENDING:
            return self.pending.get(path_key(file.path), "")
        return None

    def _match_label(self, kind: MatchKind | None) -> str:
        if kind is MatchKind.NAME_AND_SIZE:
            return self.tr("same name and size")
        if kind is MatchKind.NAME:
            return self.tr("same name")
        return self.tr("same size")

    def _match_tooltip(self, file: LooseFile) -> str:
        return self.tr(
            "This Collection track can't find its file. Rekordbox expects it at:\n{0}"
        ).format(file.match.path)

    def _refresh_state(self) -> None:
        if self.files:
            top = self.index(0, COLUMN_STATE)
            bottom = self.index(len(self.files) - 1, COLUMN_STATE)
            self.dataChanged.emit(top, bottom, [Qt.ItemDataRole.DecorationRole])


class FileFilter(QSortFilterProxyModel):
    """Matches every word of the filter against the path and the matched track."""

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
        file = self.sourceModel().files[row]
        haystack = str(file.path)
        if file.match is not None:
            haystack += f" {file.match.title} {file.match.artist}"
        haystack = haystack.casefold()
        return all(word in haystack for word in self._words)


class FileTable(PlayableTable):
    def __init__(self, player: Player, parent: QWidget | None = None) -> None:
        super().__init__(player, parent)
        self.source_model = FileTableModel(player, self)
        self.proxy = FileFilter(self)
        self.proxy.setSourceModel(self.source_model)
        self.setModel(self.proxy)
        self.sortByColumn(COLUMN_NAME, Qt.SortOrder.AscendingOrder)
        header = self.horizontalHeader()
        header.setSectionResizeMode(COLUMN_STATE, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(COLUMN_STATE, 28)
        header.setSectionResizeMode(COLUMN_NAME, QHeaderView.ResizeMode.Stretch)
        header.resizeSection(COLUMN_FOLDER, 220)
        header.resizeSection(COLUMN_SIZE, 80)
        header.resizeSection(COLUMN_MODIFIED, 120)
        header.resizeSection(COLUMN_MATCH, 240)
        header.resizeSection(COLUMN_PENDING, 90)

    def set_files(self, files: Sequence[LooseFile]) -> None:
        self.source_model.set_files(files)

    def set_pending(self, pending: dict[str, str]) -> None:
        self.source_model.set_pending(pending)

    def set_filter(self, text: str) -> None:
        self.proxy.set_text(text)

    def file_at(self, index: QModelIndex) -> LooseFile | None:
        if not index.isValid():
            return None
        return self.source_model.files[self.proxy.mapToSource(index).row()]

    def selected_files(self) -> list[LooseFile]:
        return [self.file_at(index) for index in self.selected_rows()]

    def playable_at(self, index: QModelIndex) -> NowPlaying | None:
        file = self.file_at(index)
        if file is None:
            return None
        return NowPlaying(file.path, file.path.stem)
