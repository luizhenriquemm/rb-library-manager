from rb_library_manager.core.library import LibraryController, LibraryState
from rb_library_manager.sources.detect import DetectedRekordbox
from rb_library_manager.ui.library_card import LibraryCard


def wait_until_settled(qtbot, controller):
    qtbot.waitUntil(lambda: controller.state is not LibraryState.LOADING, timeout=10000)


def test_first_launch_with_detected_rekordbox(qtbot, settings, fake_library, monkeypatch):
    detected = DetectedRekordbox("7.3.0", fake_library)
    monkeypatch.setattr("rb_library_manager.core.library.find_rekordbox", lambda: detected)
    controller = LibraryController(settings)
    card = LibraryCard(controller)
    qtbot.addWidget(card)
    controller.start()

    # Nothing loads on its own the first time: the user chooses.
    assert controller.state is LibraryState.IDLE
    assert card.title.text() == "Rekordbox library found"
    assert card.primary.text() == "Load library"

    card.primary.click()
    wait_until_settled(qtbot, controller)
    assert controller.state is LibraryState.LOADED
    assert controller.library.source.rekordbox_version == "7.3.0"
    assert card.title.text() == "Rekordbox 7.3.0 library"
    assert card.detail.text() == "3 tracks · 2 playlists · 1 smart playlist · 1 folder · 2 My Tags"
    assert settings.last_library == str(fake_library)


def test_last_library_reloads_on_startup(qtbot, settings, fake_library):
    settings.last_library = str(fake_library)
    controller = LibraryController(settings)
    controller.start()
    wait_until_settled(qtbot, controller)
    assert controller.state is LibraryState.LOADED
    assert len(controller.library.tracks) == 3


def test_no_rekordbox_found(qtbot, settings):
    controller = LibraryController(settings)
    card = LibraryCard(controller)
    qtbot.addWidget(card)
    controller.start()
    assert card.title.text() == "No Rekordbox library found"
    assert card.primary.isHidden()
    assert controller.capabilities is None


def test_failed_load_shows_error(qtbot, settings, tmp_path):
    bad = tmp_path / "master.db"
    bad.write_bytes(b"garbage" * 100)
    controller = LibraryController(settings)
    card = LibraryCard(controller)
    qtbot.addWidget(card)
    controller.load_file(bad)
    wait_until_settled(qtbot, controller)
    assert controller.state is LibraryState.FAILED
    assert card.title.text() == "Could not load the library"
    assert "can't be decrypted" in card.detail.text()
    assert settings.last_library is None


def test_rekordbox_running_indicator(qtbot, settings, monkeypatch):
    controller = LibraryController(settings)
    card = LibraryCard(controller)
    qtbot.addWidget(card)
    assert card.running.text() == "Rekordbox is closed"
    monkeypatch.setattr("rb_library_manager.core.library.is_rekordbox_running", lambda: True)
    controller.check_rekordbox_running()
    assert card.running.text() == "● Rekordbox is running"
