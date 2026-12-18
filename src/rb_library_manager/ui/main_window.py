"""Main window: home and module shell in a stack, the pending-changes bar always at the bottom."""

from __future__ import annotations

import sys
from datetime import datetime

from PySide6.QtCore import QProcess, Qt
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..core.changes import ChangeSet, CreatePlaylist
from ..core.context import AppContext
from ..core.modules import ModuleSpec, availability
from .history_dialog import HistoryDialog
from .home import HomePage
from .module_shell import ModuleShell
from .pending_bar import PendingBar
from .player_bar import PlayerBar
from .preview_dialog import PreviewDialog
from .settings_dialog import SettingsDialog
from .track_browser import TrackBrowser


class MainWindow(QMainWindow):
    def __init__(
        self,
        context: AppContext,
        modules: list[ModuleSpec],
        language: str,
        dev_mode: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.context = context
        self.modules = modules
        self.language = language
        self.dev_mode = dev_mode
        self.setWindowTitle("rb-library-manager")
        self.resize(1100, 720)
        self.setMinimumSize(760, 520)

        self.home = HomePage(modules, context.library)
        self.home.module_requested.connect(self.open_module)
        self.shell = ModuleShell(modules, context)
        self.shell.home_requested.connect(self.show_home)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.home)
        self.stack.addWidget(self.shell)
        self.pending_bar = PendingBar(context.pending)
        self.pending_bar.review_button.clicked.connect(self.open_preview)
        self.pending_bar.history_button.clicked.connect(self.open_history)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.player_bar = PlayerBar(context.player)
        layout.addWidget(self.stack, 1)
        layout.addWidget(self.player_bar)
        layout.addWidget(self.pending_bar)
        self.setCentralWidget(central)

        self._build_menus()
        context.library.state_changed.connect(self.refresh_availability)
        self.refresh_availability()

    def _build_menus(self) -> None:
        file_menu = self.menuBar().addMenu(self.tr("&File"))
        settings = QAction(self.tr("&Settings…"), self)
        settings.setMenuRole(QAction.MenuRole.PreferencesRole)
        settings.setShortcut(QKeySequence.StandardKey.Preferences)
        settings.triggered.connect(self.open_settings)
        file_menu.addAction(settings)
        file_menu.addSeparator()
        quit_action = QAction(self.tr("&Quit"), self)
        quit_action.setMenuRole(QAction.MenuRole.QuitRole)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        if self.dev_mode:
            # Developer tools, only with --dev. Not translated on purpose.
            dev_menu = self.menuBar().addMenu("&Developer")
            test_playlist = QAction("Queue a test playlist (first 3 tracks)", self)
            test_playlist.triggered.connect(self.queue_test_playlist)
            dev_menu.addAction(test_playlist)
            browse = QAction("Browse and play tracks…", self)
            browse.triggered.connect(self.open_track_browser)
            dev_menu.addAction(browse)

        # The keyboard's play/pause media key controls the shared player.
        media_key = QShortcut(QKeySequence(Qt.Key.Key_MediaTogglePlayPause), self)
        media_key.setContext(Qt.ShortcutContext.ApplicationShortcut)
        media_key.activated.connect(self.context.player.toggle)
        media_play = QShortcut(QKeySequence(Qt.Key.Key_MediaPlay), self)
        media_play.setContext(Qt.ShortcutContext.ApplicationShortcut)
        media_play.activated.connect(self.context.player.toggle)

        help_menu = self.menuBar().addMenu(self.tr("&Help"))
        about = QAction(self.tr("&About rb-library-manager"), self)
        about.setMenuRole(QAction.MenuRole.AboutRole)
        about.triggered.connect(self.show_about)
        help_menu.addAction(about)

    def refresh_availability(self) -> None:
        source = self.context.library.capabilities
        self.home.update_availability(source)
        for spec in self.modules:
            state = availability(spec, source)
            self.shell.set_module_enabled(spec.id, state.enabled, state.reason)

    def open_module(self, module_id: str) -> None:
        self.shell.show_module(module_id)
        self.stack.setCurrentWidget(self.shell)

    def show_home(self) -> None:
        self.stack.setCurrentWidget(self.home)

    def closeEvent(self, event) -> None:
        if self.context.writes.busy:
            QMessageBox.information(
                self,
                self.tr("Writing changes"),
                self.tr("Changes are being written. Close the app when they are done."),
            )
            event.ignore()
            return
        super().closeEvent(event)

    def open_preview(self) -> None:
        dialog = PreviewDialog(self.context.writes, self)
        dialog.exec()
        dialog.deleteLater()

    def open_history(self) -> None:
        dialog = HistoryDialog(self.context.writes, self)
        dialog.exec()
        dialog.deleteLater()

    def open_track_browser(self) -> None:
        dialog = TrackBrowser(self.context.library, self.context.player, self)
        dialog.exec()
        dialog.deleteLater()

    def queue_test_playlist(self) -> None:
        library = self.context.library.library
        if library is None:
            QMessageBox.information(self, "Developer", "Load a library first.")
            return
        tracks = sorted(library.tracks.values(), key=lambda t: (t.title.lower(), t.id))[:3]
        name = f"rb-library-manager test {datetime.now():%Y-%m-%d %H.%M.%S}"
        self.context.pending.add(
            ChangeSet(
                title="Developer test playlist",
                changes=(CreatePlaylist(name, tuple(t.id for t in tracks)),),
                module_id="developer",
            )
        )

    def open_settings(self) -> None:
        dialog = SettingsDialog(self.language, self)
        if dialog.exec() != SettingsDialog.DialogCode.Accepted:
            return
        chosen = dialog.selected_language()
        if chosen == self.language:
            return
        self.context.settings.language = chosen
        answer = QMessageBox.question(
            self,
            self.tr("Restart required"),
            self.tr("The new language applies after a restart. Restart now?"),
        )
        if answer == QMessageBox.StandardButton.Yes:
            restart_app()

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            self.tr("About rb-library-manager"),
            self.tr(
                "rb-library-manager {0}\n\nA toolbox for organizing a Rekordbox library."
            ).format(__version__),
        )


def restart_app() -> None:
    if getattr(sys, "frozen", False):
        program, arguments = sys.executable, sys.argv[1:]
    else:
        program, arguments = sys.executable, ["-m", "rb_library_manager", *sys.argv[1:]]
    if QProcess.startDetached(program, arguments)[0]:
        QApplication.quit()
