"""History: the operation log and the backups, with restore."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QLocale, Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.writes import Outcome, WriteResult, WriteService
from .messages import result_text


def _when(moment: datetime) -> str:
    return QLocale().toString(moment, QLocale.FormatType.ShortFormat)


class HistoryDialog(QDialog):
    def __init__(self, writes: WriteService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.writes = writes
        self.setWindowTitle(self.tr("History"))
        self.resize(760, 460)

        self.operations = QTreeWidget()
        self.operations.setHeaderLabels(
            [self.tr("When"), self.tr("Action"), self.tr("Result"), self.tr("What")]
        )
        self.operations.setRootIsDecorated(True)

        self.backups = QTreeWidget()
        self.backups.setHeaderLabels([self.tr("When"), self.tr("Reason"), self.tr("Size")])
        self.backups.setRootIsDecorated(False)
        self.backups.itemSelectionChanged.connect(self._update_buttons)
        self.restore_button = QPushButton(self.tr("Restore this backup…"))
        self.restore_button.clicked.connect(self._restore)

        backups_tab = QWidget()
        backups_layout = QVBoxLayout(backups_tab)
        backups_layout.addWidget(self.backups, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.restore_button)
        backups_layout.addLayout(row)

        tabs = QTabWidget()
        tabs.addTab(self.operations, self.tr("Operations"))
        tabs.addTab(backups_tab, self.tr("Backups"))

        close = QPushButton(self.tr("Close"))
        close.clicked.connect(self.accept)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(close)

        layout = QVBoxLayout(self)
        layout.addWidget(tabs, 1)
        layout.addLayout(bottom)

        writes.finished.connect(self._on_finished)
        self.refresh()

    def refresh(self) -> None:
        actions = {"apply": self.tr("Apply"), "restore": self.tr("Restore")}
        results = {
            "ok": self.tr("Done"),
            "failed": self.tr("Failed"),
            "refused": self.tr("Refused"),
        }
        self.operations.clear()
        for entry in self.writes.log.entries():
            item = QTreeWidgetItem(
                [
                    _when(datetime.fromisoformat(entry.time)),
                    actions.get(entry.action, entry.action),
                    results.get(entry.result, entry.result),
                    entry.title,
                ]
            )
            for detail in entry.details:
                item.addChild(QTreeWidgetItem(["", "", "", detail]))
            if entry.error:
                item.addChild(QTreeWidgetItem(["", "", "", entry.error]))
            self.operations.addTopLevelItem(item)
        for column in range(3):
            self.operations.resizeColumnToContents(column)

        self.backups.clear()
        for backup in self.writes.backups.list():
            size = QLocale().formattedDataSize(backup.size)
            item = QTreeWidgetItem([_when(backup.created_at), backup.reason, size])
            item.setData(0, Qt.ItemDataRole.UserRole, backup.id)
            self.backups.addTopLevelItem(item)
        self.backups.resizeColumnToContents(0)
        self.backups.setColumnWidth(1, 420)
        self._update_buttons()

    def _selected_backup(self):
        item = self.backups.currentItem()
        if item is None:
            return None
        backup_id = item.data(0, Qt.ItemDataRole.UserRole)
        return next((b for b in self.writes.backups.list() if b.id == backup_id), None)

    def _update_buttons(self) -> None:
        self.restore_button.setEnabled(self._selected_backup() is not None and not self.writes.busy)

    def _restore(self) -> None:
        backup = self._selected_backup()
        if backup is None:
            return
        answer = QMessageBox.question(
            self,
            self.tr("Restore backup"),
            self.tr(
                "Replace the library with the backup from {0}?\n\n"
                "The current library is backed up first, so this can be undone."
            ).format(_when(backup.created_at)),
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.writes.restore(backup)

    def _on_finished(self, result: WriteResult) -> None:
        self.refresh()
        if not self.isVisible():
            return
        if result.outcome is Outcome.OK:
            QMessageBox.information(
                self, self.tr("Backup restored"), self.tr("The library was restored.")
            )
        elif result.outcome is not Outcome.NOTHING_TO_APPLY:
            QMessageBox.warning(self, self.tr("Backup not restored"), result_text(result))
