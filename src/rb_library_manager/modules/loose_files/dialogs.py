"""Dialogs of the Loose files module: folders to scan, adding files, choosing a playlist."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from ...core.domain import Library, Playlist, PlaylistKind


def playlist_choices(library: Library) -> list[tuple[str, Playlist]]:
    """Regular playlists in tree order, labeled with their folders ("Sets / Friday")."""
    choices: list[tuple[str, Playlist]] = []

    def walk(parent_id: str | None, prefix: str) -> None:
        for playlist in library.children(parent_id):
            label = f"{prefix}{playlist.name}"
            if playlist.kind is PlaylistKind.FOLDER:
                walk(playlist.id, f"{label} / ")
            elif playlist.kind is PlaylistKind.PLAYLIST:
                choices.append((label, playlist))

    walk(None, "")
    return choices


class FoldersDialog(QDialog):
    """Edit the folders the scan looks in."""

    def __init__(
        self,
        folders: list[str],
        suggested: list[str],
        parent: QWidget | None = None,
        intro: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Folders to scan"))
        self.resize(560, 320)
        self.suggested = suggested
        intro = QLabel(
            intro
            or self.tr(
                "Music files in these folders and their subfolders are compared "
                "with the Collection."
            )
        )
        intro.setWordWrap(True)
        self.list = QListWidget()
        self.list.addItems(folders)
        add = QPushButton(self.tr("Add…"))
        add.clicked.connect(self.add_folder)
        self.remove = QPushButton(self.tr("Remove"))
        self.remove.clicked.connect(self.remove_selected)
        suggest = QPushButton(self.tr("Use suggested"))
        suggest.setToolTip("\n".join(suggested))
        suggest.setEnabled(bool(suggested))
        suggest.clicked.connect(self.use_suggested)
        side = QVBoxLayout()
        for button in (add, self.remove, suggest):
            side.addWidget(button)
        side.addStretch(1)
        row = QHBoxLayout()
        row.addWidget(self.list, 1)
        row.addLayout(side)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addLayout(row, 1)
        layout.addWidget(buttons)

    def add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, self.tr("Add a folder to scan"))
        if folder and folder not in self.folders():
            self.list.addItem(str(Path(folder)))

    def remove_selected(self) -> None:
        for item in self.list.selectedItems():
            self.list.takeItem(self.list.row(item))

    def use_suggested(self) -> None:
        self.list.clear()
        self.list.addItems(self.suggested)

    def folders(self) -> list[str]:
        return [self.list.item(row).text() for row in range(self.list.count())]


class PlaylistStep(Enum):
    NONE = "none"
    NEW = "new"
    EXISTING = "existing"


@dataclass(frozen=True)
class PlaylistChoice:
    step: PlaylistStep
    name: str = ""
    playlist: Playlist | None = None


class PlaylistStepBox(QGroupBox):
    """Also put the added tracks in a playlist: none, a new one, or an existing one (D19)."""

    def __init__(self, library: Library, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setTitle(self.tr("Playlist"))
        self.none = QRadioButton(self.tr("Don't add to a playlist"))
        self.new = QRadioButton(self.tr("New playlist:"))
        self.existing = QRadioButton(self.tr("Existing playlist:"))
        self.name = QLineEdit()
        self.name.setPlaceholderText(self.tr("Playlist name"))
        self.combo = QComboBox()
        for label, playlist in playlist_choices(library):
            self.combo.addItem(label, playlist)
        self.existing.setEnabled(self.combo.count() > 0)
        self.group = QButtonGroup(self)
        for button in (self.none, self.new, self.existing):
            self.group.addButton(button)
        self.none.setChecked(True)
        self.group.buttonToggled.connect(lambda *_: self._sync())
        self.name.textChanged.connect(lambda *_: self._sync())

        layout = QVBoxLayout(self)
        layout.addWidget(self.none)
        new_row = QHBoxLayout()
        new_row.addWidget(self.new)
        new_row.addWidget(self.name, 1)
        layout.addLayout(new_row)
        existing_row = QHBoxLayout()
        existing_row.addWidget(self.existing)
        existing_row.addWidget(self.combo, 1)
        layout.addLayout(existing_row)
        self._sync()

    def set_existing_allowed(self, allowed: bool) -> None:
        self.existing.setEnabled(allowed and self.combo.count() > 0)
        if not self.existing.isEnabled() and self.existing.isChecked():
            self.none.setChecked(True)
        self._sync()

    def _sync(self) -> None:
        self.name.setEnabled(self.new.isChecked())
        self.combo.setEnabled(self.existing.isChecked())

    def is_valid(self) -> bool:
        return not self.new.isChecked() or bool(self.name.text().strip())

    def choice(self) -> PlaylistChoice:
        if self.new.isChecked():
            return PlaylistChoice(PlaylistStep.NEW, name=self.name.text().strip())
        if self.existing.isChecked():
            playlist = self.combo.currentData()
            return PlaylistChoice(PlaylistStep.EXISTING, playlist.name, playlist)
        return PlaylistChoice(PlaylistStep.NONE)


class AddMethod(Enum):
    DIRECT = "direct"
    XML = "xml"


class AddDialog(QDialog):
    """How to add loose files to the Collection (D16), and the playlist step (D19)."""

    def __init__(
        self, library: Library, count: int, matched: int, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Add to the Collection"))
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(self.tr("Add %n file(s) to the Collection.", "", count)))
        if matched:
            note = QLabel(
                self.tr(
                    "%n of them look like a Collection track whose file is missing. "
                    "Relinking keeps that track's cues, playlists and analysis; "
                    "adding creates a new track.",
                    "",
                    matched,
                )
            )
            note.setObjectName("warning")
            note.setWordWrap(True)
            layout.addWidget(note)

        method = QGroupBox(self.tr("How"))
        self.direct = QRadioButton(self.tr("Directly into the library"))
        direct_note = QLabel(
            self.tr(
                "Written to the library when you apply the pending changes. "
                "Rekordbox analyzes the tracks when you load them."
            )
        )
        self.xml = QRadioButton(self.tr("Export an XML file to import in Rekordbox"))
        xml_note = QLabel(
            self.tr(
                "Saved now. The library is not changed: you import the file "
                "from Rekordbox's “rekordbox xml” view."
            )
        )
        for note in (direct_note, xml_note):
            note.setObjectName("muted")
            note.setWordWrap(True)
        self.direct.setChecked(True)
        method_layout = QVBoxLayout(method)
        method_layout.addWidget(self.direct)
        method_layout.addWidget(direct_note)
        method_layout.addWidget(self.xml)
        method_layout.addWidget(xml_note)
        layout.addWidget(method)

        self.playlist = PlaylistStepBox(library)
        layout.addWidget(self.playlist)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self.xml.toggled.connect(self._sync)
        self.playlist.group.buttonToggled.connect(lambda *_: self._sync())
        self.playlist.name.textChanged.connect(lambda *_: self._sync())
        self._sync()

    def _sync(self) -> None:
        # An XML import creates its own playlist; it can't add to an existing one.
        self.playlist.set_existing_allowed(not self.xml.isChecked())
        ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setEnabled(self.playlist.is_valid())

    def method(self) -> AddMethod:
        return AddMethod.XML if self.xml.isChecked() else AddMethod.DIRECT


class ChoosePlaylistDialog(QDialog):
    def __init__(self, library: Library, count: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Add to playlist"))
        self.setMinimumWidth(400)
        self.combo = QComboBox()
        for label, playlist in playlist_choices(library):
            self.combo.addItem(label, playlist)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(self.combo.count() > 0)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(self.tr("Add %n track(s) to:", "", count)))
        layout.addWidget(self.combo)
        layout.addWidget(buttons)

    def playlist(self) -> Playlist | None:
        return self.combo.currentData()
