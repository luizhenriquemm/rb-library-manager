import pytest
from PySide6.QtCore import Qt

from rb_library_manager.core.context import AppContext
from rb_library_manager.core.library import LibraryController, LibraryState
from rb_library_manager.core.pending import PendingChanges
from rb_library_manager.core.player import Player
from rb_library_manager.core.writes import WriteService
from rb_library_manager.modules import all_modules
from rb_library_manager.ui.main_window import MainWindow


@pytest.fixture
def window(qtbot, settings, tmp_path):
    library = LibraryController(settings)
    pending = PendingChanges()
    writes = WriteService(library, pending, tmp_path / "data")
    context = AppContext(
        settings=settings, library=library, pending=pending, writes=writes, player=Player(settings)
    )
    win = MainWindow(context, all_modules(), "en")
    qtbot.addWidget(win)
    win.show()
    return win


def test_starts_on_home_with_a_card_per_module(window):
    assert window.stack.currentWidget() is window.home
    assert set(window.home.cards) == {spec.id for spec in all_modules()}


def test_card_opens_module_and_home_returns(qtbot, window):
    qtbot.mouseClick(window.home.cards["duplicates"], Qt.MouseButton.LeftButton)
    assert window.stack.currentWidget() is window.shell
    assert window.shell.current_id == "duplicates"
    assert window.shell.title.text() == "Duplicates"

    qtbot.mouseClick(window.shell.home_button, Qt.MouseButton.LeftButton)
    assert window.stack.currentWidget() is window.home


def test_sidebar_switches_module(qtbot, window):
    window.open_module("duplicates")
    qtbot.mouseClick(window.shell.buttons["loose_files"], Qt.MouseButton.LeftButton)
    assert window.shell.current_id == "loose_files"
    assert window.shell.buttons["loose_files"].isChecked()
    assert not window.shell.buttons["duplicates"].isChecked()


def test_pending_bar_starts_empty(window):
    assert window.pending_bar.summary.text() == "No pending changes"
    assert not window.pending_bar.review_button.isEnabled()


def test_language_setting_is_saved(settings):
    settings.language = "pt_BR"
    assert settings.language == "pt_BR"


def test_module_text_follows_library_state(qtbot, window, fake_library):
    window.open_module("duplicates")
    page = window.shell.stack.currentWidget()
    assert page.stack.currentWidget() is page.no_library
    assert "No library loaded" in page.no_library.text()
    window.context.library.load_file(fake_library)
    qtbot.waitUntil(lambda: window.context.library.state is LibraryState.LOADED, timeout=10000)
    assert page.stack.currentWidget() is page.content
