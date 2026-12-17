"""Temporary module body until each module is built."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ..core.context import AppContext


class PlaceholderWidget(QWidget):
    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if context.source is None:
            text = self.tr("No library loaded. Load your Rekordbox library from the home screen.")
        else:
            text = self.tr("This module is not built yet.")
        label = QLabel(text)
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setObjectName("emptyState")
        label.setMinimumWidth(420)
        layout.addWidget(label)
