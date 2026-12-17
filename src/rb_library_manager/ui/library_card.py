"""The library card on the home screen: which library is loaded, and loading it."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QLocale, QSize, Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.domain import Library, PlaylistKind
from ..core.library import LibraryController, LibraryState
from ..resources import icon


class LibraryCard(QFrame):
    def __init__(self, controller: LibraryController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self.setObjectName("card")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(14)

        art = QLabel()
        art.setPixmap(icon("library").pixmap(QSize(36, 36)))
        layout.addWidget(art)

        texts = QVBoxLayout()
        texts.setSpacing(3)
        self.title = QLabel()
        self.title.setObjectName("cardTitle")
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        self.location = QLabel()
        self.location.setObjectName("muted")
        self.location.setWordWrap(True)
        self.running = QLabel()
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setMaximumHeight(6)
        for widget in (self.title, self.detail, self.location, self.running, self.progress):
            texts.addWidget(widget)
        # Library data (paths, names) is never read as rich text.
        for label in (self.title, self.detail, self.location, self.running):
            label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addLayout(texts, 1)

        buttons = QVBoxLayout()
        buttons.setSpacing(6)
        self.primary = QPushButton()
        self.primary.setObjectName("primary")
        self.primary.clicked.connect(self._primary_clicked)
        self.open_other = QPushButton(self.tr("Open master.db…"))
        self.open_other.clicked.connect(self.choose_file)
        buttons.addWidget(self.primary)
        buttons.addWidget(self.open_other)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        controller.state_changed.connect(self.refresh)
        controller.progress.connect(self._on_progress)
        controller.rekordbox_running_changed.connect(self._refresh_running)
        self.refresh()

    # --- state ----------------------------------------------------------------

    def refresh(self) -> None:
        state = self.controller.state
        self.progress.setVisible(state is LibraryState.LOADING)
        self.location.setVisible(True)
        self.open_other.setEnabled(state is not LibraryState.LOADING)
        self.primary.show()

        if state is LibraryState.LOADING:
            self.title.setText(self.tr("Loading library…"))
            self.detail.setText(self.tr("Copying the database…"))
            self.location.setText(
                self.controller.source.describe() if self.controller.source else ""
            )
            self.progress.setRange(0, 0)
            self.primary.setText(self.tr("Cancel"))
        elif state is LibraryState.LOADED and self.controller.library:
            library = self.controller.library
            self.title.setText(self._library_title(library.source.rekordbox_version))
            self.detail.setText(self.summary(library))
            loaded_at = QLocale().toString(
                library.source.loaded_at.time(), QLocale.FormatType.ShortFormat
            )
            self.location.setText(
                self.tr("{0} · loaded at {1}").format(library.source.location, loaded_at)
            )
            self.primary.setText(self.tr("Reload"))
        elif state is LibraryState.FAILED:
            self.title.setText(self.tr("Could not load the library"))
            self.detail.setText(self.error_text(self.controller.error))
            self.location.setText(
                self.controller.source.describe() if self.controller.source else ""
            )
            self.primary.setText(self.tr("Try again"))
        elif self.controller.detected:
            detected = self.controller.detected
            self.title.setText(self.tr("Rekordbox library found"))
            self.detail.setText(self._library_title(detected.version))
            self.location.setText(str(detected.db_path))
            self.primary.setText(self.tr("Load library"))
        else:
            self.title.setText(self.tr("No Rekordbox library found"))
            self.detail.setText(self.tr("Open a master.db file to start."))
            self.location.setVisible(False)
            self.primary.hide()
        self._refresh_running(self.controller.rekordbox_running)

    def _refresh_running(self, running: bool) -> None:
        if running:
            self.running.setObjectName("warning")
            self.running.setText(self.tr("● Rekordbox is running"))
        else:
            self.running.setObjectName("muted")
            self.running.setText(self.tr("Rekordbox is closed"))
        # Re-apply the style sheet after changing the object name.
        self.running.style().unpolish(self.running)
        self.running.style().polish(self.running)

    def _on_progress(self, step: int, total: int, key: str) -> None:
        self.progress.setRange(0, total)
        self.progress.setValue(step)
        messages = {
            "copy": self.tr("Copying the database…"),
            "tracks": self.tr("Reading tracks…"),
            "playlists": self.tr("Reading playlists…"),
            "my_tags": self.tr("Reading My Tags…"),
            "cues": self.tr("Reading cue points…"),
            "history": self.tr("Reading history…"),
        }
        if key in messages:
            self.detail.setText(messages[key])

    # --- actions --------------------------------------------------------------

    def _primary_clicked(self) -> None:
        state = self.controller.state
        if state is LibraryState.LOADING:
            self.controller.cancel()
        elif state in (LibraryState.LOADED, LibraryState.FAILED):
            self.controller.reload()
        else:
            self.controller.load_detected()

    def choose_file(self) -> None:
        start = ""
        if self.controller.detected:
            start = str(self.controller.detected.db_path.parent)
        path, _ = QFileDialog.getOpenFileName(
            self,
            self.tr("Open a Rekordbox library"),
            start,
            self.tr("Rekordbox library (master.db);;All files (*)"),
        )
        if path:
            self.controller.load_file(Path(path))

    # --- texts ----------------------------------------------------------------

    def _library_title(self, version: str | None) -> str:
        if version:
            return self.tr("Rekordbox {0} library").format(version)
        return self.tr("Rekordbox library")

    def summary(self, library: Library) -> str:
        parts = [
            self.tr("%Ln track(s)", "", len(library.tracks)),
            self.tr("%Ln playlist(s)", "", len(library.playlists_of_kind(PlaylistKind.PLAYLIST))),
        ]
        smart = len(library.playlists_of_kind(PlaylistKind.SMART))
        if smart:
            parts.append(self.tr("%Ln smart playlist(s)", "", smart))
        folders = len(library.playlists_of_kind(PlaylistKind.FOLDER))
        if folders:
            parts.append(self.tr("%Ln folder(s)", "", folders))
        tags = sum(not tag.is_group for tag in library.my_tags.values())
        if tags:
            parts.append(self.tr("%Ln My Tag(s)", "", tags))
        return " · ".join(parts)

    def error_text(self, error: BaseException | None) -> str:
        if isinstance(error, FileNotFoundError):
            return self.tr("The file was not found.")
        message = str(error or "")
        if "not a database" in message or "encrypted" in message:
            return self.tr("This file is not a Rekordbox 6 or 7 library, or it can't be decrypted.")
        return self.tr("Unexpected error: {0}").format(message or type(error).__name__)
