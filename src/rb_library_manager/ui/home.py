"""Home screen (layout C, D11): the library card on top, then a grid of module cards."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..core.capabilities import Capability
from ..core.modules import ModuleSpec, availability
from ..resources import icon

GRID_COLUMNS = 3


class LibraryCard(QFrame):
    """Shows which library is loaded. Loading arrives in roadmap step 2."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(14)

        art = QLabel()
        art.setPixmap(icon("library").pixmap(QSize(36, 36)))
        layout.addWidget(art)

        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.title = QLabel(self.tr("No library loaded"))
        self.title.setObjectName("cardTitle")
        self.detail = QLabel(self.tr("Connecting to your Rekordbox library is coming soon."))
        self.detail.setObjectName("muted")
        self.detail.setWordWrap(True)
        texts.addWidget(self.title)
        texts.addWidget(self.detail)
        layout.addLayout(texts, 1)

        self.open_button = QPushButton(self.tr("Load library…"))
        self.open_button.setEnabled(False)
        self.open_button.setToolTip(self.tr("Coming soon"))
        layout.addWidget(self.open_button)


class ModuleCard(QPushButton):
    """A clickable card. A button underneath, so it gets focus, Enter and accessibility."""

    def __init__(self, spec: ModuleSpec, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.spec = spec
        self.setObjectName("moduleCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(132)
        self.setAccessibleName(spec.title())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(6)
        art = QLabel()
        art.setPixmap(icon(spec.icon).pixmap(QSize(28, 28)))
        title = QLabel(spec.title())
        title.setObjectName("cardTitle")
        description = QLabel(spec.description())
        description.setObjectName("muted")
        description.setWordWrap(True)
        self.reason = QLabel()
        self.reason.setObjectName("warning")
        self.reason.setWordWrap(True)
        self.reason.hide()
        for widget in (art, title, description, self.reason):
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            layout.addWidget(widget)
        layout.addStretch(1)

    def set_availability(self, enabled: bool, reason: str | None) -> None:
        self.setEnabled(enabled)
        self.reason.setText(reason or "")
        self.reason.setVisible(bool(reason))
        self.setToolTip(reason or "")


class HomePage(QWidget):
    module_requested = Signal(str)

    def __init__(self, modules: list[ModuleSpec], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.cards: dict[str, ModuleCard] = {}

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(20)

        self.library_card = LibraryCard()
        layout.addWidget(self.library_card)

        heading = QLabel(self.tr("Modules"))
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        grid = QGridLayout()
        grid.setSpacing(16)
        for index, spec in enumerate(modules):
            card = ModuleCard(spec)
            card.clicked.connect(
                lambda _=False, module_id=spec.id: self.module_requested.emit(module_id)
            )
            self.cards[spec.id] = card
            grid.addWidget(card, index // GRID_COLUMNS, index % GRID_COLUMNS)
        for column in range(GRID_COLUMNS):
            grid.setColumnStretch(column, 1)
        layout.addLayout(grid)
        layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    def update_availability(self, source: frozenset[Capability] | None) -> None:
        for card in self.cards.values():
            state = availability(card.spec, source)
            card.set_availability(state.enabled, state.reason)
