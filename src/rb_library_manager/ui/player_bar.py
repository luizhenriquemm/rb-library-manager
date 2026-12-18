"""The player bar above the pending-changes bar. It appears the first time something plays."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QSlider,
    QStyle,
    QToolButton,
    QWidget,
)

from ..core.player import Player
from ..resources import icon

ERROR_SHOWN_MS = 6000


def format_time(ms: int) -> str:
    seconds = max(ms, 0) // 1000
    return f"{seconds // 60}:{seconds % 60:02d}"


class ElidedLabel(QLabel):
    """A one-line label that ends in "…" when it doesn't fit."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def set_full_text(self, text: str) -> None:
        self._full = text
        self.setToolTip(text)
        self._elide()

    def full_text(self) -> str:
        return self._full

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        metrics = self.fontMetrics()
        self.setText(metrics.elidedText(self._full, Qt.TextElideMode.ElideRight, self.width()))


class SeekSlider(QSlider):
    """A slider that jumps to where it is clicked, instead of stepping a page."""

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.maximum() > 0:
            value = QStyle.sliderValueFromPosition(
                self.minimum(), self.maximum(), int(event.position().x()), self.width()
            )
            self.setValue(value)
            self.sliderMoved.emit(value)
        super().mousePressEvent(event)


class PlayerBar(QFrame):
    def __init__(self, player: Player, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.player = player
        self.setObjectName("playerBar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(10)

        self.play_button = self._button("play", self.tr("Play / pause"))
        self.play_button.clicked.connect(player.toggle)

        self.title = ElidedLabel()
        self.title.setObjectName("cardTitle")
        self.artist = ElidedLabel()
        self.artist.setObjectName("muted")
        names = QHBoxLayout()
        names.setSpacing(8)
        names.addWidget(self.title, 3)
        names.addWidget(self.artist, 2)

        self.elapsed = QLabel("0:00")
        self.seek = SeekSlider(Qt.Orientation.Horizontal)
        self.seek.setAccessibleName(self.tr("Position"))
        self.seek.sliderMoved.connect(player.seek)
        self.total = QLabel("0:00")

        self.volume_icon = QLabel()
        self.volume_icon.setPixmap(icon("volume").pixmap(QSize(18, 18)))
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setFixedWidth(90)
        self.volume.setAccessibleName(self.tr("Volume"))
        self.volume.setValue(round(player.volume * 100))
        self.volume.valueChanged.connect(lambda value: player.set_volume(value / 100))

        self.close_button = self._button("close", self.tr("Stop and close the player"))
        self.close_button.clicked.connect(player.clear)

        self.message = QLabel()
        self.message.setObjectName("warning")
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.hide()
        self._message_timer = QTimer(self)
        self._message_timer.setSingleShot(True)
        self._message_timer.timeout.connect(self._hide_message)

        layout.addWidget(self.play_button)
        layout.addLayout(names, 3)
        layout.addWidget(self.message, 3)
        layout.addWidget(self.elapsed)
        layout.addWidget(self.seek, 4)
        layout.addWidget(self.total)
        layout.addSpacing(6)
        layout.addWidget(self.volume_icon)
        layout.addWidget(self.volume)
        layout.addWidget(self.close_button)

        player.item_changed.connect(self._on_item)
        player.playing_changed.connect(self._on_playing)
        player.position_changed.connect(self._on_position)
        player.duration_changed.connect(self._on_duration)
        player.error.connect(self.show_message)
        self.hide()

    def _button(self, icon_name: str, tooltip: str) -> QToolButton:
        button = QToolButton()
        button.setIcon(icon(icon_name))
        button.setIconSize(QSize(20, 20))
        button.setAutoRaise(True)
        button.setToolTip(tooltip)
        button.setAccessibleName(tooltip)
        return button

    def _on_item(self) -> None:
        item = self.player.current
        if item is None:
            self.hide()
            return
        self._hide_message()
        self.title.set_full_text(item.title)
        self.artist.set_full_text(item.artist)
        self.show()

    def _on_playing(self, playing: bool) -> None:
        self.play_button.setIcon(icon("pause" if playing else "play"))

    def _on_position(self, ms: int) -> None:
        if not self.seek.isSliderDown():
            self.seek.setValue(ms)
        self.elapsed.setText(format_time(ms))

    def _on_duration(self, ms: int) -> None:
        self.seek.setRange(0, max(ms, 0))
        self.total.setText(format_time(ms))

    def show_message(self, text: str) -> None:
        self.message.setText(text)
        self.message.setToolTip(text)
        self.message.show()
        self.title.hide()
        self.artist.hide()
        self.show()
        self._message_timer.start(ERROR_SHOWN_MS)

    def _hide_message(self) -> None:
        self.message.hide()
        self.title.show()
        self.artist.show()
        if self.player.current is None:
            self.hide()
