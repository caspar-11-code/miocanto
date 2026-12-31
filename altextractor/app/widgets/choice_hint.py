"""Lista wyboru z jednym zdaniem pod spodem: do czego najlepiej nadaje się wybrana pozycja. Zdanie zmienia się z wyborem."""
from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QComboBox, QLabel, QVBoxLayout, QWidget


class _Hint(QLabel):
    """Zwykły QLabel z zawijaniem rezerwuje wysokość jak dla wąskiej kolumny; ten bierze tyle, ile naprawdę trzeba."""

    def sizeHint(self) -> QSize:
        w = self.width() if self.isVisible() else 480
        return QSize(w, self.heightForWidth(w))

    def minimumSizeHint(self) -> QSize:
        return QSize(120, self.sizeHint().height())

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        if ev.oldSize().width() != ev.size().width():
            self.updateGeometry()


def with_hint(combo: QComboBox, texts: dict[str, str]) -> QWidget:
    """`texts`: wartość pozycji → opis (już przetłumaczony). Pozycja bez opisu = sama lista."""
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(4)
    box.hint = _Hint()
    box.hint.setProperty("muted", True)
    box.hint.setWordWrap(True)
    lay.addWidget(combo)
    lay.addWidget(box.hint)

    def show(*_a) -> None:
        text = texts.get(combo.currentData(), "")
        box.hint.setText(text)
        box.hint.setVisible(bool(text))
        combo.setAccessibleDescription(text)        # czytnik ekranu powie to samo, co widać

    combo.currentIndexChanged.connect(show)
    show()
    return box
