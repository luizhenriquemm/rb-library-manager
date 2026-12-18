"""Developer tool (--dev): browse every track of the library and play it."""

from __future__ import annotations

from PySide6.QtWidgets import QDialog, QLineEdit, QVBoxLayout, QWidget

from ..core.library import LibraryController
from ..core.player import Player
from .track_table import TrackTable


class TrackBrowser(QDialog):
    def __init__(
        self, library: LibraryController, player: Player, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Tracks (developer)")
        self.resize(900, 560)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter by title, artist or path")
        self.search.setClearButtonEnabled(True)
        self.table = TrackTable(player)
        self.search.textChanged.connect(self.table.set_filter)
        layout = QVBoxLayout(self)
        layout.addWidget(self.search)
        layout.addWidget(self.table, 1)
        if library.library is not None:
            self.table.set_tracks(list(library.library.tracks.values()))
