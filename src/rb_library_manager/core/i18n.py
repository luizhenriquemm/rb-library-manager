"""UI languages (D10, D12). English is the source language; pt_BR ships as a translation."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
from PySide6.QtWidgets import QApplication

DEFAULT_LANGUAGE = "en"

# Language names are shown in their own language, never translated.
LANGUAGES: dict[str, str] = {
    "en": "English",
    "pt_BR": "Português (Brasil)",
}

TRANSLATIONS_DIR = Path(__file__).resolve().parent.parent / "i18n"


def pick_language(saved: str | None, system_locale: str) -> str:
    """The saved choice wins; on first launch follow the OS language when supported."""
    if saved in LANGUAGES:
        return saved
    if system_locale in LANGUAGES:
        return system_locale
    base = system_locale.split("_")[0]
    if base == "pt":
        return "pt_BR"
    if base in LANGUAGES:
        return base
    return DEFAULT_LANGUAGE


def system_locale() -> str:
    return QLocale.system().name()


def install_translators(app: QApplication, language: str) -> list[QTranslator]:
    """Load the app's translation and Qt's own (standard dialogs, buttons).

    The returned translators must be kept alive as long as they are installed.
    """
    QLocale.setDefault(QLocale(language))
    installed = []
    # English loads too: its file holds the plural forms of the source strings.
    app_translator = QTranslator(app)
    if app_translator.load(str(TRANSLATIONS_DIR / f"rb_library_manager_{language}.qm")):
        app.installTranslator(app_translator)
        installed.append(app_translator)
    if language == DEFAULT_LANGUAGE:
        return installed
    qt_translator = QTranslator(app)
    qt_dir = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if qt_translator.load(f"qtbase_{language}", qt_dir):
        app.installTranslator(qt_translator)
        installed.append(qt_translator)
    return installed
