"""User settings, stored by Qt in the OS's usual place (registry on Windows, plist on macOS)."""

from __future__ import annotations

from PySide6.QtCore import QSettings

ORGANIZATION = "rb-library-manager"
APPLICATION = "rb-library-manager"


class Settings:
    def __init__(self, qsettings: QSettings | None = None) -> None:
        self._s = qsettings or QSettings(ORGANIZATION, APPLICATION)

    @property
    def language(self) -> str | None:
        value = self._s.value("ui/language")
        return str(value) if value else None

    @language.setter
    def language(self, value: str) -> None:
        self._s.setValue("ui/language", value)
        self._s.sync()

    @property
    def last_library(self) -> str | None:
        """Path of the last library loaded successfully, reloaded on startup."""
        value = self._s.value("library/last_path")
        return str(value) if value else None

    @last_library.setter
    def last_library(self, value: str | None) -> None:
        self._s.setValue("library/last_path", value or "")
        self._s.sync()

    @property
    def volume(self) -> float:
        try:
            return float(self._s.value("player/volume", 0.8))
        except (TypeError, ValueError):
            return 0.8

    @volume.setter
    def volume(self, value: float) -> None:
        self._s.setValue("player/volume", float(value))

    @property
    def loose_folders(self) -> list[str]:
        """Folders the Loose files module scans."""
        value = self._s.value("loose_files/folders", [])
        if isinstance(value, str):  # one item comes back as a string from INI files
            value = [value] if value else []
        return [str(v) for v in value or []]

    @loose_folders.setter
    def loose_folders(self, folders: list[str]) -> None:
        self._s.setValue("loose_files/folders", list(folders))
        self._s.sync()

    @property
    def spotify_client_id(self) -> str:
        """The Client ID of the user's own Spotify app (D28). Not a secret."""
        return str(self._s.value("spotify/client_id", "") or "")

    @spotify_client_id.setter
    def spotify_client_id(self, value: str) -> None:
        self._s.setValue("spotify/client_id", value)
        self._s.sync()

    @property
    def spotify_folders(self) -> list[str]:
        """Folders the Spotify module searches; until set, the Loose files folders."""
        if not self._s.contains("spotify/folders"):
            return self.loose_folders
        value = self._s.value("spotify/folders", [])
        if isinstance(value, str):
            value = [value] if value else []
        return [str(v) for v in value or []]

    @spotify_folders.setter
    def spotify_folders(self, folders: list[str]) -> None:
        self._s.setValue("spotify/folders", list(folders))
        self._s.sync()
