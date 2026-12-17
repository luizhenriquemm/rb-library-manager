"""Inside a module (layout C, D11): an icon sidebar to switch modules, the module on the right."""

from __future__ import annotations

from PySide6.QtCore import QSize, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core.context import AppContext
from ..core.modules import ModuleSpec
from ..resources import icon


class ModuleShell(QWidget):
    home_requested = Signal()

    def __init__(
        self, modules: list[ModuleSpec], context: AppContext, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._specs = {spec.id: spec for spec in modules}
        self._context = context
        self._pages: dict[str, QWidget] = {}
        self.current_id: str | None = None

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(6, 8, 6, 8)
        side.setSpacing(4)

        self.home_button = self._side_button("home", self.tr("Home"))
        self.home_button.setCheckable(False)
        self.home_button.clicked.connect(self.home_requested)
        side.addWidget(self.home_button)

        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QToolButton] = {}
        for spec in modules:
            button = self._side_button(spec.icon, spec.title())
            button.clicked.connect(lambda _=False, module_id=spec.id: self.show_module(module_id))
            self.group.addButton(button)
            self.buttons[spec.id] = button
            side.addWidget(button)
        side.addStretch(1)

        self.title = QLabel()
        self.title.setObjectName("moduleTitle")
        self.stack = QStackedWidget()
        body = QVBoxLayout()
        body.setContentsMargins(24, 18, 24, 12)
        body.setSpacing(12)
        body.addWidget(self.title)
        body.addWidget(self.stack, 1)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(sidebar)
        layout.addLayout(body, 1)

    def _side_button(self, icon_name: str, tooltip: str) -> QToolButton:
        button = QToolButton()
        button.setIcon(icon(icon_name))
        button.setIconSize(QSize(22, 22))
        button.setToolTip(tooltip)
        button.setAccessibleName(tooltip)
        button.setCheckable(True)
        button.setAutoRaise(True)
        button.setFixedSize(QSize(40, 40))
        return button

    def show_module(self, module_id: str) -> None:
        spec = self._specs[module_id]
        page = self._pages.get(module_id)
        if page is None:
            page = spec.create_widget(self._context)
            self._pages[module_id] = page
            self.stack.addWidget(page)
        self.stack.setCurrentWidget(page)
        self.title.setText(spec.title())
        self.buttons[module_id].setChecked(True)
        self.current_id = module_id

    def set_module_enabled(self, module_id: str, enabled: bool, reason: str | None) -> None:
        button = self.buttons[module_id]
        button.setEnabled(enabled)
        title = self._specs[module_id].title()
        button.setToolTip(f"{title}\n{reason}" if reason else title)
