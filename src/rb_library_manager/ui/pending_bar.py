"""The bottom bar: the visible side of the ChangeSet. Nothing is written until Apply."""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from ..core.pending import PendingChanges


class PendingBar(QFrame):
    def __init__(self, pending: PendingChanges, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.pending = pending
        self.setObjectName("pendingBar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 8)
        self.summary = QLabel()
        self.discard_button = QPushButton(self.tr("Discard"))
        self.discard_button.clicked.connect(pending.clear)
        self.review_button = QPushButton(self.tr("Review and apply…"))
        self.review_button.setObjectName("primary")
        self.history_button = QPushButton(self.tr("History"))
        self.history_button.setFlat(True)
        layout.addWidget(self.summary, 1)
        layout.addWidget(self.discard_button)
        layout.addWidget(self.review_button)
        layout.addSpacing(12)
        layout.addWidget(self.history_button)
        pending.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        count = self.pending.count
        if count == 0:
            self.summary.setObjectName("muted")
            self.summary.setText(self.tr("No pending changes"))
        else:
            self.summary.setObjectName("warning")
            self.summary.setText(self.tr("%n pending change(s), not written yet", "", count))
        self.summary.style().unpolish(self.summary)
        self.summary.style().polish(self.summary)
        self.discard_button.setEnabled(count > 0)
        self.review_button.setEnabled(count > 0)
