"""The bottom bar: the visible side of the ChangeSet. Nothing is written until Apply."""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget


class PendingBar(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("pendingBar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 8)
        self.summary = QLabel()
        self.summary.setObjectName("muted")
        self.review_button = QPushButton(self.tr("Review"))
        self.apply_button = QPushButton(self.tr("Apply"))
        self.apply_button.setObjectName("primary")
        self.log_button = QPushButton(self.tr("Log"))
        self.log_button.setFlat(True)
        self.log_button.setEnabled(False)
        self.log_button.setToolTip(self.tr("Coming soon"))
        layout.addWidget(self.summary, 1)
        layout.addWidget(self.review_button)
        layout.addWidget(self.apply_button)
        layout.addSpacing(12)
        layout.addWidget(self.log_button)
        self.set_pending(0)

    def set_pending(self, count: int) -> None:
        if count == 0:
            self.summary.setText(self.tr("No pending changes"))
        else:
            self.summary.setText(self.tr("%n pending change(s)", "", count))
        self.review_button.setEnabled(count > 0)
        self.apply_button.setEnabled(count > 0)
