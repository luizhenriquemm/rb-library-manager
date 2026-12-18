"""Duplicates: list duplicate tracks and let the user decide case by case (D15)."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication

from ...core.capabilities import Capability
from ...core.modules import ModuleSpec


def _create_widget(context):
    from .widget import DuplicatesWidget  # Qt widgets load only when the module opens

    return DuplicatesWidget(context)


SPEC = ModuleSpec(
    id="duplicates",
    title=lambda: QCoreApplication.translate("Duplicates", "Duplicates"),
    description=lambda: QCoreApplication.translate(
        "Duplicates", "Find repeated tracks, listen to them and decide which to keep."
    ),
    icon="duplicates",
    requires=frozenset({Capability.READ, Capability.WRITE}),
    create_widget=_create_widget,
)
