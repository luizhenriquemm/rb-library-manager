"""The modules shown on the home screen, in display order."""

from __future__ import annotations

from ..core.modules import ModuleSpec
from . import duplicates, loose_files, spotify_sync


def all_modules() -> list[ModuleSpec]:
    return [loose_files.SPEC, duplicates.SPEC, spotify_sync.SPEC]
