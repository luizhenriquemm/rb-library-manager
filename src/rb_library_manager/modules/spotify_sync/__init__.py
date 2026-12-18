"""Spotify playlists: replicate the user's Spotify playlists as Rekordbox playlists (D28)."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication

from ...core.capabilities import Capability
from ...core.modules import ModuleSpec


def _create_widget(context):
    from .widget import SpotifySyncWidget  # Qt widgets load only when the module opens

    return SpotifySyncWidget(context)


SPEC = ModuleSpec(
    id="spotify_sync",
    title=lambda: QCoreApplication.translate("SpotifySync", "Spotify playlists"),
    description=lambda: QCoreApplication.translate(
        "SpotifySync",
        "Replicate your Spotify playlists in Rekordbox with the files you already have.",
    ),
    icon="spotify_sync",
    requires=frozenset({Capability.READ, Capability.WRITE}),
    create_widget=_create_widget,
)
