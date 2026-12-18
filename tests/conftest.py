import os
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings

from rb_library_manager.core import i18n
from rb_library_manager.core.settings import Settings

from .fakelib import make_fake_library

# Keep Qt Multimedia's FFmpeg backend quiet, as the app does.
os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia.ffmpeg*=false")


@pytest.fixture
def settings(tmp_path):
    """Settings in a temporary file, never the user's real settings."""
    return Settings(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))


@pytest.fixture(scope="session")
def fake_library_template(tmp_path_factory):
    return make_fake_library(tmp_path_factory.mktemp("template"))


@pytest.fixture
def fake_library(tmp_path, fake_library_template):
    """A fresh copy of the fake encrypted library for each test."""
    import shutil

    folder = tmp_path / "rekordbox"
    folder.mkdir()
    return Path(shutil.copy2(fake_library_template, folder / "master.db"))


@pytest.fixture(autouse=True)
def no_real_rekordbox(monkeypatch):
    """Tests never detect or watch the Rekordbox installed on this computer."""
    monkeypatch.setattr("rb_library_manager.core.library.find_rekordbox", lambda: None)
    monkeypatch.setattr("rb_library_manager.core.library.is_rekordbox_running", lambda: False)
    # pyrekordbox's own check before committing, so tests pass with Rekordbox open.
    monkeypatch.setattr("pyrekordbox.masterdb.database.get_rekordbox_pid", lambda: 0)


@pytest.fixture(scope="session", autouse=True)
def english_ui(qapp):
    """Run the UI in English, with the plural forms the app loads at startup."""
    translators = i18n.install_translators(qapp, "en")
    yield
    for translator in translators:
        qapp.removeTranslator(translator)
