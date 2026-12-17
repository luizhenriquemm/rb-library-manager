"""Loose files: music outside the Collection, and tracks in no playlist (D16, D18, D19)."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication

from ..core.capabilities import Capability
from ..core.modules import ModuleSpec
from .placeholder import PlaceholderWidget

SPEC = ModuleSpec(
    id="loose_files",
    title=lambda: QCoreApplication.translate("LooseFiles", "Loose files"),
    description=lambda: QCoreApplication.translate(
        "LooseFiles",
        "Find music files outside the Collection and tracks in no playlist.",
    ),
    icon="loose_files",
    requires=frozenset({Capability.READ, Capability.WRITE}),
    create_widget=PlaceholderWidget,
)
