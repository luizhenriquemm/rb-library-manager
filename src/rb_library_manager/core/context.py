"""Shared state handed to every module."""

from __future__ import annotations

from dataclasses import dataclass

from .library import LibraryController
from .settings import Settings


@dataclass
class AppContext:
    settings: Settings
    library: LibraryController
