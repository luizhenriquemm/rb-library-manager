"""Shared state handed to every module."""

from __future__ import annotations

from dataclasses import dataclass

from .library import LibraryController
from .pending import PendingChanges
from .player import Player
from .settings import Settings
from .writes import WriteService


@dataclass
class AppContext:
    settings: Settings
    library: LibraryController
    pending: PendingChanges
    writes: WriteService
    player: Player
