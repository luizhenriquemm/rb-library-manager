import pytest
from PySide6.QtCore import QSettings

from rb_library_manager.core.settings import Settings


@pytest.fixture
def settings(tmp_path):
    """Settings in a temporary file, never the user's real settings."""
    return Settings(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
