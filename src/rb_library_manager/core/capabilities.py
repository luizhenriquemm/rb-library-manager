"""What a library source can do, and what a module needs from it."""

from __future__ import annotations

from enum import StrEnum

from PySide6.QtCore import QCoreApplication


class Capability(StrEnum):
    READ = "read"
    WRITE = "write"
    MY_TAGS = "my_tags"
    HISTORY = "history"
    CUES = "cues"


def capability_label(capability: Capability) -> str:
    """User-facing name of a capability, translated."""
    labels = {
        Capability.READ: QCoreApplication.translate("Capability", "reading the library"),
        Capability.WRITE: QCoreApplication.translate("Capability", "writing to the library"),
        Capability.MY_TAGS: QCoreApplication.translate("Capability", "My Tags"),
        Capability.HISTORY: QCoreApplication.translate("Capability", "play history"),
        Capability.CUES: QCoreApplication.translate("Capability", "cue points"),
    }
    return labels[capability]
