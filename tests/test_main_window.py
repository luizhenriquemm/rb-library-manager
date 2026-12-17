import pytest
from PySide6.QtCore import Qt

from rb_library_manager.core.context import AppContext
from rb_library_manager.modules import all_modules
from rb_library_manager.ui.main_window import MainWindow


@pytest.fixture
def window(qtbot, settings):
    win = MainWindow(AppContext(settings=settings), all_modules(), "en")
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
    assert not window.pending_bar.apply_button.isEnabled()


def test_language_setting_is_saved(settings):
    settings.language = "pt_BR"
    assert settings.language == "pt_BR"
