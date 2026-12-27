"""Przyciski samego Qt (Tak/Nie/Anuluj) w języku programu; ponowne wywołanie zamienia poprzednie tłumaczenie."""
from __future__ import annotations

from ..core.i18n import language

_translator = None


def install_qt_translation(app) -> None:
    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
    global _translator
    if _translator is not None:
        app.removeTranslator(_translator)
    QLocale.setDefault(QLocale(language()))          # przecinek albo kropka w liczbach
    _translator = QTranslator(app)
    if _translator.load(f"qtbase_{language()}", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(_translator)
