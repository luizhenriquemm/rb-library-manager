"""Entry point: build the application and show the main window."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from . import __version__
from .core import i18n
from .core.context import AppContext
from .core.library import LibraryController
from .core.settings import APPLICATION, ORGANIZATION, Settings
from .modules import all_modules
from .resources import icon
from .ui.main_window import MainWindow
from .ui.style import STYLE_SHEET


def main() -> int:
    app = QApplication(sys.argv)
    app.setOrganizationName(ORGANIZATION)
    app.setApplicationName(APPLICATION)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(icon("library"))
    app.setStyleSheet(STYLE_SHEET)

    settings = Settings()
    language = i18n.pick_language(settings.language, i18n.system_locale())
    app._translators = i18n.install_translators(app, language)  # keep them alive

    library = LibraryController(settings)
    window = MainWindow(AppContext(settings=settings, library=library), all_modules(), language)
    window.show()
    library.start()
    return app.exec()
