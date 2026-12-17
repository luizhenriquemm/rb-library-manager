"""What every library source provides."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from ..core.capabilities import Capability
from ..core.domain import Library

# progress(step, total_steps, message)
ProgressFn = Callable[[int, int, str], None]
CancelledFn = Callable[[], bool]


class LoadCancelledError(Exception):
    """The user cancelled loading."""


class LibrarySource(Protocol):
    @property
    def capabilities(self) -> frozenset[Capability]: ...

    def describe(self) -> str:
        """A short, untranslated description for logs, such as the file path."""
        ...

    def load(self, progress: ProgressFn, cancelled: CancelledFn) -> Library:
        """Read the whole library. Runs in a worker thread."""
        ...
