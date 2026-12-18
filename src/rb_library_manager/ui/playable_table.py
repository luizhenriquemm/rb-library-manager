"""Lists and trees whose rows play through the shared player (D14, D24).

Double-click or Enter plays the row from the start, Space plays or pauses it,
Left and Right skip back and forward. Subclasses say what a row plays.
"""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtWidgets import QAbstractItemView, QTableView, QTreeWidget, QWidget

from ..core.player import SEEK_STEP_MS, NowPlaying, Player


class PlayableMixin:
    """Play keys for a QAbstractItemView. Call _setup_playable from __init__."""

    player: Player

    def _setup_playable(self, player: Player) -> None:
        self.player = player
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(True)
        self.setWordWrap(False)
        self.doubleClicked.connect(lambda index: self.play_row(index, restart=True))

    def playable_at(self, index: QModelIndex) -> NowPlaying | None:
        raise NotImplementedError

    def play_row(self, index: QModelIndex, restart: bool = False) -> None:
        item = self.playable_at(index)
        if item is None:
            return
        if restart:
            self.player.play(item)
        else:
            self.player.toggle_item(item)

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


class PlayableTable(PlayableMixin, QTableView):
    def __init__(self, player: Player, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._setup_playable(player)
        self.setSortingEnabled(True)
        self.setShowGrid(False)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(26)

    def selected_rows(self) -> list[QModelIndex]:
        """Selected rows in display order (column 0 indexes of the view's model)."""
        return sorted(self.selectionModel().selectedRows(), key=lambda index: index.row())


class PlayableTree(PlayableMixin, QTreeWidget):
    def __init__(self, player: Player, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._setup_playable(player)
        self.setUniformRowHeights(True)
        # Expanding with the keyboard uses Left and Right; those skip here, so
        # groups stay expanded.
        self.setItemsExpandable(False)
        self.setRootIsDecorated(False)
