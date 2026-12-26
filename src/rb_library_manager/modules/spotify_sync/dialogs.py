"""Connecting to Spotify with the user's own developer app (D28)."""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from ...core.tasks import BackgroundTask
from .spotify_api import DASHBOARD_URL, REDIRECT_URI, SignInCancelledError, sign_in


def open_url(url: str) -> None:
    QDesktopServices.openUrl(QUrl(url))


class ConnectDialog(QDialog):
    """Explains how to create the Spotify app, takes its Client ID and signs in."""

    def __init__(self, client_id: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Connect to Spotify"))
        self.resize(620, 0)
        self.refresh_token: str | None = None
        self._task: BackgroundTask | None = None

        steps = QLabel(
            self.tr(
                "<p>Spotify lets each person read their own playlists through an app they "
                "create for themselves, free of charge. You do this once:</p>"
                "<ol>"
                "<li>Open the <a href='{0}'>Spotify Developer Dashboard</a> and sign in "
                "with your Spotify account.</li>"
                "<li>Create an app. Any name and description will do.</li>"
                "<li>Under <b>Redirect URIs</b>, add the address below.</li>"
                "<li>Under <b>Which API/SDKs are you planning to use?</b>, tick "
                "<b>Web API</b>, and save.</li>"
                "<li>Copy the app's <b>Client ID</b> and paste it here.</li>"
                "</ol>"
                "<p>The app only reads your playlists. It never sees your password, and "
                "it can't change anything in your Spotify account.</p>"
            ).format(DASHBOARD_URL)
        )
        steps.setWordWrap(True)
        steps.setOpenExternalLinks(True)
        steps.setTextFormat(Qt.TextFormat.RichText)

        self.redirect = QLineEdit(REDIRECT_URI)
        self.redirect.setReadOnly(True)
        copy = QPushButton(self.tr("Copy"))
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(REDIRECT_URI))
        redirect_row = QHBoxLayout()
        redirect_row.addWidget(QLabel(self.tr("Redirect URI:")))
        redirect_row.addWidget(self.redirect, 1)
        redirect_row.addWidget(copy)

        self.client_id = QLineEdit(client_id)
        self.client_id.setPlaceholderText(self.tr("Paste the Client ID"))
        self.client_id.textChanged.connect(lambda *_: self._sync())
        id_row = QHBoxLayout()
        id_row.addWidget(QLabel(self.tr("Client ID:")))
        id_row.addWidget(self.client_id, 1)

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setObjectName("muted")

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.connect_button = self.buttons.addButton(
            self.tr("Connect"), QDialogButtonBox.ButtonRole.ActionRole
        )
        self.connect_button.setDefault(True)
        self.connect_button.clicked.connect(self.start)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(steps)
        layout.addLayout(redirect_row)
        layout.addLayout(id_row)
        layout.addWidget(self.status)
        layout.addWidget(self.buttons)
        self._sync()

    def chosen_client_id(self) -> str:
        return self.client_id.text().strip()

    def _sync(self) -> None:
        self.connect_button.setEnabled(bool(self.chosen_client_id()) and self._task is None)
        self.client_id.setEnabled(self._task is None)

    def start(self) -> None:
        client_id = self.chosen_client_id()
        if not client_id or self._task is not None:
            return

        def work(_progress, cancelled):
            return sign_in(client_id, open_url, cancelled)

        task = BackgroundTask(work)
        task.signals.succeeded.connect(self._signed_in)
        task.signals.failed.connect(self._failed)
        self._task = task
        self.status.setText(
            self.tr("Your browser opened Spotify's page. Allow access there, then come back.")
        )
        self._sync()
        task.start()

    def _signed_in(self, refresh_token: str) -> None:
        self._task = None
        self.refresh_token = refresh_token
        self.accept()

    def _failed(self, error: BaseException) -> None:
        self._task = None
        self._sync()
        if isinstance(error, SignInCancelledError):
            self.status.setText(self.tr("Sign-in cancelled or timed out."))
        else:
            self.status.setText(
                self.tr(
                    "Spotify didn't connect: {0}. Check the Client ID and that the "
                    "Redirect URI is saved in your app."
                ).format(error)
            )

    def reject(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None
        super().reject()


class MissingPlaylistDialog(QDialog):
    """Put the songs missing from Rekordbox in a private Spotify playlist."""

    def __init__(
        self,
        missing: int,
        doubts: int,
        local: int,
        existing_name: str | None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Spotify playlist with the missing songs"))
        self.resize(520, 0)
        self.missing, self.doubts = missing, doubts
        self.summary = QLabel()
        self.summary.setWordWrap(True)

        intro = QLabel(
            self.tr(
                "Creates a private playlist in your Spotify account with the songs that "
                "have no file in Rekordbox, from all the compared playlists, each song once."
            )
        )
        intro.setWordWrap(True)

        self.new = QRadioButton(self.tr("New playlist named:"))
        self.name = QLineEdit(self.tr("Missing in Rekordbox"))
        self.name.textChanged.connect(lambda *_: self._sync())
        new_row = QHBoxLayout()
        new_row.addWidget(self.new)
        new_row.addWidget(self.name, 1)
        self.replace = QRadioButton()
        group = QButtonGroup(self)
        group.addButton(self.new)
        group.addButton(self.replace)
        self.has_existing = bool(existing_name)
        if existing_name:
            self.replace.setText(
                self.tr("Replace the songs in “{0}”, made last time").format(existing_name)
            )
            self.replace.setChecked(True)
        else:
            self.replace.hide()
            self.new.setChecked(True)

        group.buttonToggled.connect(lambda *_: self._sync())
        self.include_doubts = QCheckBox(
            self.tr("Also add the %n song(s) still waiting for you to choose a file", "", doubts)
        )
        self.include_doubts.setVisible(doubts > 0)
        self.include_doubts.toggled.connect(lambda *_: self._sync())
        notes = []
        if local:
            notes.append(
                self.tr(
                    "%n Spotify local file(s) can't be added: they have no Spotify ID.", "", local
                )
            )
        self.notes = QLabel(" ".join(notes))
        self.notes.setWordWrap(True)
        self.notes.setObjectName("muted")
        self.notes.setVisible(bool(notes))

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(self.replace)
        layout.addLayout(new_row)
        layout.addWidget(self.include_doubts)
        layout.addWidget(self.summary)
        layout.addWidget(self.notes)
        layout.addWidget(self.buttons)
        self._sync()

    def count(self) -> int:
        return self.missing + (self.doubts if self.include_doubts.isChecked() else 0)

    def playlist_name(self) -> str:
        return self.name.text().strip()

    def replaces(self) -> bool:
        return self.has_existing and self.replace.isChecked()

    def _sync(self) -> None:
        self.name.setEnabled(self.new.isChecked())
        self.summary.setText(self.tr("%n song(s) will be in the playlist.", "", self.count()))
        ok = self.count() > 0 and (self.replaces() or bool(self.playlist_name()))
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(ok)
