"""Review pending changes before anything is written (D6)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.changes import RemoveTrack, TrashFile
from ..core.writes import Outcome, WriteResult, WriteService
from .messages import blocker_text, result_text


class PreviewDialog(QDialog):
    def __init__(self, writes: WriteService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.writes = writes
        self.setWindowTitle(self.tr("Review changes"))
        self.resize(620, 440)

        intro = QLabel(
            self.tr(
                "These changes are not written yet. When you apply them, the app first "
                "backs up your library, then writes everything at once."
            )
        )
        intro.setWordWrap(True)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemSelectionChanged.connect(self._update_buttons)

        self.notice = QLabel()
        self.notice.setObjectName("warning")
        self.notice.setWordWrap(True)
        self.notice.hide()
        self.status = QLabel()
        self.status.setObjectName("warning")
        self.status.setWordWrap(True)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.hide()

        self.remove_button = QPushButton(self.tr("Remove"))
        self.remove_button.clicked.connect(self._remove_selected)
        self.close_button = QPushButton(self.tr("Close"))
        self.close_button.clicked.connect(self.reject)
        self.apply_button = QPushButton(self.tr("Apply"))
        self.apply_button.setObjectName("primary")
        self.apply_button.setDefault(True)
        self.apply_button.clicked.connect(self._apply)

        buttons = QHBoxLayout()
        buttons.addWidget(self.remove_button)
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)
        buttons.addWidget(self.apply_button)

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(self.tree, 1)
        layout.addWidget(self.notice)
        layout.addWidget(self.status)
        layout.addWidget(self.progress)
        layout.addLayout(buttons)

        writes.pending.changed.connect(self._fill)
        writes.library.rekordbox_running_changed.connect(lambda _: self._update_buttons())
        writes.started.connect(self._on_started)
        writes.progress.connect(self._on_progress)
        writes.finished.connect(self._on_finished)
        self._fill()

    def _fill(self) -> None:
        self.tree.clear()
        for changeset in self.writes.pending.changesets:
            parent = QTreeWidgetItem([changeset.title])
            parent.setData(0, Qt.ItemDataRole.UserRole, changeset.id)
            for change in changeset.changes:
                parent.addChild(QTreeWidgetItem([change.describe()]))
            self.tree.addTopLevelItem(parent)
            parent.setExpanded(True)
        changes = [c for changeset in self.writes.pending.changesets for c in changeset.changes]
        removed = sum(isinstance(change, RemoveTrack) for change in changes)
        trash = sum(isinstance(change, TrashFile) for change in changes)
        # D17: say plainly what leaves the library and the disk, and where it goes.
        notices = []
        if removed:
            notices.append(
                self.tr(
                    "%n track(s) will be removed from the Collection and from their playlists, "
                    "with their cues, My Tags and play history.",
                    "",
                    removed,
                )
            )
        if trash:
            notices.append(
                self.tr(
                    "%n file(s) will be moved to the system trash. "
                    "You can put them back from there; the backup doesn't keep files.",
                    "",
                    trash,
                )
            )
        self.notice.setText("\n".join(notices))
        self.notice.setVisible(bool(notices))
        self._update_buttons()

    def _selected_changeset(self) -> str | None:
        item = self.tree.currentItem()
        while item is not None and item.parent() is not None:
            item = item.parent()
        return item.data(0, Qt.ItemDataRole.UserRole) if item else None

    def _update_buttons(self) -> None:
        blocked = self.writes.blocker()
        busy = self.writes.busy
        self.status.setText(blocker_text(blocked) if blocked else "")
        self.status.setVisible(bool(blocked))
        self.apply_button.setEnabled(blocked is None and not busy)
        self.remove_button.setEnabled(self._selected_changeset() is not None and not busy)
        self.close_button.setEnabled(not busy)

    def _remove_selected(self) -> None:
        changeset_id = self._selected_changeset()
        if changeset_id:
            self.writes.pending.remove(changeset_id)

    def _apply(self) -> None:
        self.writes.apply()

    def _on_started(self) -> None:
        self.progress.setRange(0, 0)
        self.progress.show()
        self._update_buttons()

    def _on_progress(self, step: int, total: int, _message: str) -> None:
        self.progress.setRange(0, max(total, 1))
        self.progress.setValue(step)

    def _on_finished(self, result: WriteResult) -> None:
        if not self.isVisible():
            return
        self.progress.hide()
        self._update_buttons()
        if result.outcome is Outcome.OK:
            QMessageBox.information(self, self.tr("Changes applied"), result_text(result))
            self.accept()
        elif result.outcome is not Outcome.NOTHING_TO_APPLY:
            QMessageBox.warning(self, self.tr("Changes not applied"), result_text(result))
