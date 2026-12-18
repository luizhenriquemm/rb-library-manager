"""Connecting to Spotify with the user's own developer app (D28)."""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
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
