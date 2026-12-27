"""Wybór głosu czterema przyciskami (zamiast listy rozwijanej)."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QWidget

from ...core.i18n import tr


def voices() -> list[tuple[str, str]]:
    return [("S", tr("Sopran")), ("A", tr("Alt")), ("T", tr("Tenor")), ("B", tr("Bas"))]


class VoicePicker(QWidget):
    changed = Signal(str)

    def __init__(self, value: str = "A", parent=None):
        super().__init__(parent)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        for code, name in voices():
            b = QPushButton(name)
            b.setObjectName("choice")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, c=code: self.changed.emit(c))
            self.group.addButton(b)
            self.buttons[code] = b
            lay.addWidget(b)
        self.setValue(value)

    def value(self) -> str:
        return next((c for c, b in self.buttons.items() if b.isChecked()), "A")

    def setValue(self, code: str) -> None:
        self.buttons.get(code, self.buttons["A"]).setChecked(True)
