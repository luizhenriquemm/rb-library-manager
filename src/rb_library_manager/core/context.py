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

    def __post_init__(self) -> None:
        # A file loaded in the player can't go to the trash on Windows: unload it first.
        self.writes.releasing_files.connect(self.player.release)
