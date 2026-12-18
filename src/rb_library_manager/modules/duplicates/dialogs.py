"""Dialogs of the Duplicates module: choosing playlists, confirming a removal."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...core.domain import Library, Track
from ..loose_files.dialogs import playlist_choices


class PlaylistPickerDialog(QDialog):
    """Tick the playlists to search."""

    def __init__(self, library: Library, chosen: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Playlists to search"))
        self.resize(420, 420)
        self.list = QListWidget()
        for label, playlist in playlist_choices(library):
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, playlist.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            checked = playlist.id in chosen
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            self.list.addItem(item)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.list, 1)
        layout.addWidget(buttons)

    def chosen(self) -> list[str]:
        items = (self.list.item(row) for row in range(self.list.count()))
        return [
            item.data(Qt.ItemDataRole.UserRole)
            for item in items
            if item.checkState() == Qt.CheckState.Checked
        ]


class RemoveDialog(QDialog):
    """Confirm removing tracks from the Collection, optionally trashing their files (D15, D17)."""

    def __init__(
        self,
        tracks: list[Track],
        playlists: dict[str, list[str]],
        whole_groups: int,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Remove from the Collection"))
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(self.tr("Remove %n track(s) from the Collection:", "", len(tracks)))
        )
        listing = QListWidget()
        for track in tracks:
            name = f"{track.artist} – {track.title}" if track.artist else track.title
            in_playlists = playlists.get(track.id, [])
            if in_playlists:
                name += "  ·  " + self.tr("in {0}").format(", ".join(in_playlists))
            item = QListWidgetItem(name)
            item.setToolTip(track.path)
            listing.addItem(item)
        listing.setMaximumHeight(160)
        layout.addWidget(listing)

        note = QLabel(
            self.tr(
                "They leave every playlist, and their cues, My Tags and play history "
                "are removed too. A backup is saved before anything is written."
            )
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        if whole_groups:
            warning = QLabel(
                self.tr(
                    "In %n group(s) you chose every copy: no copy will stay in the Collection.",
                    "",
                    whole_groups,
                )
            )
            warning.setObjectName("warning")
            warning.setWordWrap(True)
            layout.addWidget(warning)

        self.trash = QCheckBox(self.tr("Also move their files to the trash"))
        layout.addWidget(self.trash)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(self.tr("Add to pending"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def trash_files(self) -> bool:
        return self.trash.isChecked()
