"""Changes waiting for the user to review and apply them."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from .changes import ChangeSet


class PendingChanges(QObject):
    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._changesets: list[ChangeSet] = []

    def add(self, changeset: ChangeSet) -> None:
        if changeset.changes:
            self._changesets.append(changeset)
            self.changed.emit()

    def remove(self, changeset_id: str) -> None:
        self._changesets = [c for c in self._changesets if c.id != changeset_id]
        self.changed.emit()

    def clear(self) -> None:
        self._changesets.clear()
        self.changed.emit()

    @property
    def changesets(self) -> tuple[ChangeSet, ...]:
        return tuple(self._changesets)

    @property
    def count(self) -> int:
        """Number of individual changes, for the pending bar."""
        return sum(len(c.changes) for c in self._changesets)
