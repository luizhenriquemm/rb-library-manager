import pytest
from PySide6.QtCore import QCoreApplication

from rb_library_manager.core import i18n


@pytest.mark.parametrize(
    ("saved", "system", "expected"),
    [
        ("en", "pt_BR", "en"),  # the saved choice wins
        ("pt_BR", "en_US", "pt_BR"),
        (None, "pt_BR", "pt_BR"),  # first launch follows the OS
        (None, "pt_PT", "pt_BR"),  # any Portuguese gets pt_BR
        (None, "en_GB", "en"),
        (None, "de_DE", "en"),  # unsupported falls back to English
        ("xx", "de_DE", "en"),  # an unknown saved value is ignored
    ],
)
def test_pick_language(saved, system, expected):
    assert i18n.pick_language(saved, system) == expected


def test_every_language_has_compiled_translation():
    for code in i18n.LANGUAGES:
        if code != i18n.DEFAULT_LANGUAGE:
            assert (i18n.TRANSLATIONS_DIR / f"rb_library_manager_{code}.qm").is_file()


def test_portuguese_translation_loads(qapp):
    translators = i18n.install_translators(qapp, "pt_BR")
    try:
        assert translators, "no translator was installed"
        assert QCoreApplication.translate("Duplicates", "Duplicates") == "Duplicadas"
    finally:
        for translator in translators:
            qapp.removeTranslator(translator)
