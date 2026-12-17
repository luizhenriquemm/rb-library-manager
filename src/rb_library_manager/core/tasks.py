"""Run slow work (loading, scanning) off the UI thread, with progress and cancel."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

# work(progress, cancelled) -> result
WorkFn = Callable[[Callable[[int, int, str], None], Callable[[], bool]], Any]


class _Signals(QObject):
    progress = Signal(int, int, str)
    succeeded = Signal(object)
    failed = Signal(object)  # the exception


class BackgroundTask(QRunnable):
    """One piece of work on Qt's thread pool. Signals arrive on the UI thread."""

    def __init__(self, work: WorkFn) -> None:
        super().__init__()
        self._work = work
        self._cancel = threading.Event()
        self.signals = _Signals()
        # Python keeps the object; Qt must not delete it after run().
        self.setAutoDelete(False)

    def cancel(self) -> None:
        self._cancel.set()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel.is_set()

    def run(self) -> None:
        try:
            result = self._work(self.signals.progress.emit, self._cancel.is_set)
        except BaseException as exc:  # reported to the UI, never lost in the thread
            self.signals.failed.emit(exc)
        else:
            self.signals.succeeded.emit(result)

    def start(self) -> None:
        QThreadPool.globalInstance().start(self)
