"""The one place that writes to the library (architecture principle 3, D8).

Order of an apply: a library is loaded -> Rekordbox is closed -> the file is
unchanged since it was loaded -> backup -> apply in one transaction -> log ->
reload. Any failed check refuses the apply and writes nothing.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject, Signal
from send2trash import send2trash

from . import library as library_module
from .backups import Backup, BackupStore, sha256
from .changes import ChangeSet, TrashFile, touches_library
from .library import LibraryController, LibraryState
from .oplog import LogEntry, OperationLog
from .pending import PendingChanges
from .tasks import BackgroundTask

TRASH_ATTEMPTS = 5
TRASH_RETRY_SECONDS = 0.3


def _move_to_trash(path: str) -> Exception | None:
    """Move a file to the trash; the error if it still fails after a few tries.

    A file the player just let go of can stay locked for a moment on Windows.
    """
    for attempt in range(TRASH_ATTEMPTS):
        try:
            send2trash(path)
            return None
        except FileNotFoundError as exc:
            return exc
        except Exception as exc:
            if attempt == TRASH_ATTEMPTS - 1:
                return exc
            time.sleep(TRASH_RETRY_SECONDS)
    return None


class Outcome(Enum):
    OK = auto()
    NOTHING_TO_APPLY = auto()
    NO_LIBRARY = auto()
    NOT_WRITABLE = auto()
    REKORDBOX_RUNNING = auto()
    LIBRARY_CHANGED = auto()
    FAILED = auto()


@dataclass(frozen=True)
class WriteResult:
    outcome: Outcome
    backup: Backup | None = None
    error: str | None = None
    # False only if a failed write left the file different from its backup.
    library_intact: bool = True
    # Problems that didn't stop the apply, such as a file that couldn't go to the trash.
    warnings: tuple[str, ...] = ()
    # Files that stayed where they were, often because a program has them open
    # (on Windows, a track loaded in a Rekordbox deck). They stay pending.
    kept_files: tuple[str, ...] = ()


class WriteService(QObject):
    started = Signal()
    progress = Signal(int, int, str)
    finished = Signal(object)  # WriteResult
    # Files about to go to the trash, so whoever holds them open (the player) lets go.
    releasing_files = Signal(object)  # tuple[str, ...]

    def __init__(
        self,
        library: LibraryController,
        pending: PendingChanges,
        data_dir: Path,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.library = library
        self.pending = pending
        self.data_dir = Path(data_dir)
        self.backups = BackupStore(Path(data_dir) / "backups")
        self.log = OperationLog(Path(data_dir) / "operations.jsonl")
        self.busy = False

    # --- checks ---------------------------------------------------------------

    def _touches_library(self) -> bool:
        return any(touches_library(change) for c in self.pending.changesets for change in c.changes)

    def blocker(self) -> Outcome | None:
        """Why applying can't start now, or None. Cheap: no file hashing."""
        if not self.pending.changesets:
            return Outcome.NOTHING_TO_APPLY
        if not self._touches_library():
            return None  # only file changes, such as moving files to the trash
        if self.library.state is not LibraryState.LOADED or self.library.library is None:
            return Outcome.NO_LIBRARY
        if not hasattr(self.library.source, "apply"):
            return Outcome.NOT_WRITABLE
        if library_module.is_rekordbox_running():
            return Outcome.REKORDBOX_RUNNING
        return None

    # --- apply ----------------------------------------------------------------

    def apply(self) -> None:
        if self.busy:
            return
        blocked = self.blocker()
        changesets = self.pending.changesets
        title = " · ".join(c.title for c in changesets)
        details = [change.describe() for c in changesets for change in c.changes]
        if blocked is not None:
            if blocked is not Outcome.NOTHING_TO_APPLY:
                self.log.append(LogEntry("apply", "refused", title, details, error=blocked.name))
            self.finished.emit(WriteResult(blocked))
            return

        touches = self._touches_library()
        source = self.library.source
        library = self.library.library
        db_path = Path(library.source.location) if library else None
        fingerprint = library.source.fingerprint if library else None
        trash = [ch.path for c in changesets for ch in c.changes if isinstance(ch, TrashFile)]

        def work(progress, cancelled) -> WriteResult:
            backup = None
            if touches:
                # Check again right before writing: Rekordbox may have started meanwhile.
                if library_module.is_rekordbox_running():
                    return WriteResult(Outcome.REKORDBOX_RUNNING)
                if fingerprint is None or sha256(db_path) != fingerprint:
                    return WriteResult(Outcome.LIBRARY_CHANGED)
                backup = self.backups.create(db_path, title)
                try:
                    source.apply(
                        changesets, progress, lambda path: self.backups.keep_extra(backup, path)
                    )
                except BaseException as exc:
                    intact = sha256(db_path) == backup.files.get("master.db")
                    error = f"{type(exc).__name__}: {exc}"
                    return WriteResult(Outcome.FAILED, backup, error, intact)
            # File changes come after the library write succeeded.
            warnings, kept = [], []
            for path in trash:
                error = _move_to_trash(path)
                if error is not None:
                    warnings.append(f"{path}: {error}")
                    kept.append(path)
            return WriteResult(Outcome.OK, backup, warnings=tuple(warnings), kept_files=tuple(kept))

        if trash:
            self.releasing_files.emit(tuple(trash))
        self._run(work, lambda result: self._applied(result, title, details, changesets))

    def _applied(
        self,
        result: WriteResult,
        title: str,
        details: list[str],
        changesets: tuple[ChangeSet, ...] = (),
    ) -> None:
        backup_id = result.backup.id if result.backup else None
        if result.outcome is Outcome.OK:
            error = "\n".join(result.warnings) or None
            self.log.append(LogEntry("apply", "ok", title, details, backup_id, error))
            self.pending.clear()
            # Everything else was applied; files still in place wait for another try.
            kept = set(result.kept_files)
            for changeset in changesets:
                left = tuple(
                    ch for ch in changeset.changes if isinstance(ch, TrashFile) and ch.path in kept
                )
                if left:
                    self.pending.add(ChangeSet(changeset.title, left, changeset.module_id))
            self.library.reload()
        else:
            status = "failed" if result.outcome is Outcome.FAILED else "refused"
            error = result.error or result.outcome.name
            self.log.append(LogEntry("apply", status, title, details, backup_id, error))

    # --- restore --------------------------------------------------------------

    def restore(self, backup: Backup) -> None:
        if self.busy:
            return
        if library_module.is_rekordbox_running():
            self.finished.emit(WriteResult(Outcome.REKORDBOX_RUNNING))
            return
        db_path = backup.source
        when = backup.created_at.strftime("%Y-%m-%d %H:%M:%S")
        title = QCoreApplication.translate("Writes", "Backup from {0} ({1})").format(
            when, backup.reason
        )
        safety_reason = QCoreApplication.translate(
            "Writes", "Before restoring the backup from {0}"
        ).format(when)

        def work(progress, cancelled) -> WriteResult:
            if library_module.is_rekordbox_running():
                return WriteResult(Outcome.REKORDBOX_RUNNING)
            # Back up what is there now, so a restore can be undone too.
            safety = self.backups.create(db_path, safety_reason)
            for original in backup.extras.values():
                self.backups.keep_extra(safety, Path(original))
            try:
                self.backups.restore(backup, db_path)
            except BaseException as exc:
                return WriteResult(Outcome.FAILED, safety, f"{type(exc).__name__}: {exc}", False)
            return WriteResult(Outcome.OK, safety)

        def done(result: WriteResult) -> None:
            status = {Outcome.OK: "ok", Outcome.FAILED: "failed"}.get(result.outcome, "refused")
            self.log.append(
                LogEntry("restore", status, title, [backup.id],
                         result.backup.id if result.backup else None, result.error)
            )  # fmt: skip
            if result.outcome is Outcome.OK and self.library.state is not LibraryState.LOADING:
                self.library.load_file(db_path)

        self._run(work, done)

    # --- plumbing -------------------------------------------------------------

    def _run(self, work, on_result) -> None:
        self.busy = True
        self.started.emit()
        task = BackgroundTask(work)
        task.signals.progress.connect(self.progress)

        def succeeded(result: WriteResult) -> None:
            self.busy = False
            on_result(result)
            self.finished.emit(result)

        def failed(error: BaseException) -> None:
            self.busy = False
            result = WriteResult(Outcome.FAILED, error=f"{type(error).__name__}: {error}")
            on_result(result)
            self.finished.emit(result)

        task.signals.succeeded.connect(succeeded)
        task.signals.failed.connect(failed)
        self._task = task
        task.start()
