"""Main window: home and module shell in a stack, the pending-changes bar always at the bottom."""

from __future__ import annotations

import sys

from PySide6.QtCore import QProcess
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..core.context import AppContext
from ..core.modules import ModuleSpec, availability
from .home import HomePage
from .module_shell import ModuleShell
from .pending_bar import PendingBar
from .settings_dialog import SettingsDialog


class MainWindow(QMainWindow):
    def __init__(
        self,
        context: AppContext,
        modules: list[ModuleSpec],
        language: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.context = context
        self.modules = modules
        self.language = language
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
        self.pending_bar = PendingBar()

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.stack, 1)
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
