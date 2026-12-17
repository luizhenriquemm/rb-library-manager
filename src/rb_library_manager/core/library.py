"""Which library is loaded, and loading it in the background."""

from __future__ import annotations

from enum import Enum, auto
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from ..sources.base import LibrarySource, LoadCancelledError
from ..sources.detect import DetectedRekordbox, find_rekordbox, is_rekordbox_running
from ..sources.masterdb import MasterDbSource
from .capabilities import Capability
from .domain import Library
from .settings import Settings
from .tasks import BackgroundTask

RUNNING_CHECK_MS = 5000


class LibraryState(Enum):
    IDLE = auto()
    LOADING = auto()
    LOADED = auto()
    FAILED = auto()


class LibraryController(QObject):
    state_changed = Signal()
    progress = Signal(int, int, str)
    rekordbox_running_changed = Signal(bool)

    def __init__(self, settings: Settings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.state = LibraryState.IDLE
        self.library: Library | None = None
        self.error: BaseException | None = None
        self.source: LibrarySource | None = None
        self.detected: DetectedRekordbox | None = None
        self.rekordbox_running = False
        self._task: BackgroundTask | None = None

        self._timer = QTimer(self)
        self._timer.setInterval(RUNNING_CHECK_MS)
        self._timer.timeout.connect(self.check_rekordbox_running)

    # --- startup -------------------------------------------------------------

    def start(self, auto_load: bool = True) -> None:
        """Detect Rekordbox, start watching whether it runs, and reload the last library."""
        self.detected = find_rekordbox()
        self.check_rekordbox_running()
        self._timer.start()
        last = self.settings.last_library
        if auto_load and last and Path(last).is_file():
            self.load_file(Path(last))
        else:
            self.state_changed.emit()

    def check_rekordbox_running(self) -> None:
        running = is_rekordbox_running()
        if running != self.rekordbox_running:
            self.rekordbox_running = running
            self.rekordbox_running_changed.emit(running)

    # --- loading -------------------------------------------------------------

    def load_detected(self) -> None:
        if self.detected:
            self.load(MasterDbSource(self.detected.db_path, self.detected.version))

    def load_file(self, db_path: Path) -> None:
        version = None
        if self.detected and _same_file(self.detected.db_path, db_path):
            version = self.detected.version
        self.load(MasterDbSource(db_path, version))

    def reload(self) -> None:
        if self.source is not None:
            self.load(self.source)

    def load(self, source: LibrarySource) -> None:
        self.cancel()
        self.source = source
        self.error = None
        self.state = LibraryState.LOADING
        self.state_changed.emit()

        task = BackgroundTask(source.load)
        task.signals.progress.connect(self.progress)
        task.signals.succeeded.connect(lambda library, t=task: self._loaded(t, library))
        task.signals.failed.connect(lambda error, t=task: self._failed(t, error))
        self._task = task
        task.start()

    def cancel(self) -> None:
        if self._task is not None:
            self._task.cancel()

    def _loaded(self, task: BackgroundTask, library: Library) -> None:
        if task is not self._task:
            return  # a newer load replaced this one
        self._task = None
        self.library = library
        self.state = LibraryState.LOADED
        self.settings.last_library = str(library.source.location)
        self.state_changed.emit()

    def _failed(self, task: BackgroundTask, error: BaseException) -> None:
        if task is not self._task:
            return
        self._task = None
        if isinstance(error, LoadCancelledError):
            # Keep the library that was loaded before, if any.
            self.state = LibraryState.LOADED if self.library else LibraryState.IDLE
        else:
            self.error = error
            self.state = LibraryState.FAILED
        self.state_changed.emit()

    @property
    def capabilities(self) -> frozenset[Capability] | None:
        """What the loaded library supports; None when no library is loaded."""
        if self.state is LibraryState.LOADED and self.library is not None:
            return self.library.source.capabilities
        return None


def _same_file(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return False
