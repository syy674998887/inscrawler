"""Show Qt's own button and context-menu texts in the interface language."""

from __future__ import annotations

import inscrawler.ui.qt as ui_qt

_language = None
_translator = None  # Qt keeps only a pointer, so the object must stay referenced.


def set_qt_language(language):
    """Load the translation that ships with Qt; its built-in texts are English."""
    global _language, _translator
    app = ui_qt.QApplication.instance()
    if app is None or language == _language:
        return
    _language = language
    if _translator is None:
        _translator = ui_qt.QTranslator()
    app.removeTranslator(_translator)
    folder = ui_qt.QLibraryInfo.path(ui_qt.QLibraryInfo.LibraryPath.TranslationsPath)
    if _translator.load(ui_qt.QLocale(language), "qtbase", "_", folder):
        app.installTranslator(_translator)
