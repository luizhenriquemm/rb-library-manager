"""Entry point: build the application and show the main window."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QStandardPaths, QThreadPool
from PySide6.QtWidgets import QApplication

from . import __version__
from .core import i18n
from .core.context import AppContext
from .core.library import LibraryController
from .core.pending import PendingChanges
from .core.player import Player
from .core.settings import APPLICATION, ORGANIZATION, Settings
from .core.writes import WriteService
from .modules import all_modules
from .resources import icon
from .ui.main_window import MainWindow
from .ui.style import STYLE_SHEET


def main() -> int:
    # Qt Multimedia's FFmpeg backend prints every file it opens; keep the console quiet.
    os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia.ffmpeg*=false")
    app = QApplication(sys.argv)
    app.setOrganizationName(ORGANIZATION)
    app.setApplicationName(APPLICATION)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(icon("library"))
    app.setStyleSheet(STYLE_SHEET)

    settings = Settings()
    language = i18n.pick_language(settings.language, i18n.system_locale())
    app._translators = i18n.install_translators(app, language)  # keep them alive

    data_dir = Path(
        QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    )
    library = LibraryController(settings)
    pending = PendingChanges()
    writes = WriteService(library, pending, data_dir)
    player = Player(settings)
    context = AppContext(
        settings=settings, library=library, pending=pending, writes=writes, player=player
    )
    dev_mode = "--dev" in sys.argv[1:]
    window = MainWindow(context, all_modules(), language, dev_mode=dev_mode)
    window.show()
    library.start()
    code = app.exec()
    # Let background work end cleanly: loads are cancelled, writes always finish.
    library.cancel()
    QThreadPool.globalInstance().waitForDone()
    return code
