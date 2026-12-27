"""Pasek z symbolami nut pod zapisem: poprawianie zaznaczonej nuty myszą, bez znajomości skrótów klawiszowych."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QToolButton, QVBoxLayout, QWidget

from ...core import edit
from ...core.i18n import tr
from .. import theme

FLAGS = {"8": 1, "16": 2}


def draw_symbol(p: QPainter, r: QRectF, kind: str, col: QColor) -> None:
    """Nuta o wartości `kind` (1, 2, 4, 8, 16), kropka (dot), pauza (rest) albo łuk (tie) w prostokącie r."""
    g = r.height() / 5.4
    cx, cy = r.center().x(), r.center().y()
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(col, 1.5))
    if kind == "dot":
        p.setBrush(col)
        p.drawEllipse(QPointF(cx, cy), g * 0.42, g * 0.42)
    elif kind == "tie":
        for dx in (-1.6, 1.6):               # dwie nuty z laseczkami w dół i łuk nad nimi
            p.setBrush(col)
            p.drawEllipse(QPointF(cx + dx * g, cy - g * 0.3), g * 0.62, g * 0.46)
            p.drawLine(QPointF(cx + (dx - 0.58) * g, cy - g * 0.2), QPointF(cx + (dx - 0.58) * g, cy + g * 2.3))
        p.setBrush(Qt.NoBrush)
        path = QPainterPath(QPointF(cx - 1.7 * g, cy - g * 1.3))
        path.quadTo(QPointF(cx, cy - g * 2.9), QPointF(cx + 1.7 * g, cy - g * 1.3))
        p.drawPath(path)
    elif kind == "rest":
        top = cy - 2 * g
        path = QPainterPath(QPointF(cx - g * 0.3, top + g * 0.4))
        path.lineTo(QPointF(cx + g * 0.45, top + g * 1.4))
        path.lineTo(QPointF(cx - g * 0.35, top + g * 2.2))
        path.lineTo(QPointF(cx + g * 0.4, top + g * 3.0))
        path.quadTo(QPointF(cx - g * 0.7, top + g * 2.6), QPointF(cx, top + g * 3.7))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(col, g * 0.34))
        p.drawPath(path)
    else:
        n = FLAGS.get(kind, 0)
        x = cx - (g * 0.4 if n else 0)
        y = cy if kind == "1" else cy + g * 1.6
        p.setBrush(col if kind in ("4", "8", "16") else Qt.NoBrush)
        p.save()
        p.translate(x, y)
        p.rotate(-20)
        p.drawEllipse(QPointF(0, 0), g * 0.8, g * 0.55)
        p.restore()
        if kind != "1":
            sx, y1 = x + g * 0.74, y - g * 3.5
            p.drawLine(QPointF(sx, y - g * 0.2), QPointF(sx, y1))
            p.setBrush(Qt.NoBrush)
            for k in range(n):
                yy = y1 + k * g * 0.9
                path = QPainterPath(QPointF(sx, yy))
                path.cubicTo(QPointF(sx + g * 0.2, yy + g * 0.9), QPointF(sx + g * 1.4, yy + g * 1.1),
                             QPointF(sx + g * 0.9, yy + g * 2.2))
                p.drawPath(path)


class SymbolButton(QToolButton):
    """Przycisk z narysowanym symbolem (kolor zawsze z bieżącego motywu)."""

    def __init__(self, kind: str):
        super().__init__()
        self.kind = kind

    def paintEvent(self, e):
        super().paintEvent(e)
        c = theme.colors()
        col = QColor(c["accent_text"] if self.isChecked() else c["text"] if self.isEnabled() else c["muted"])
        p = QPainter(self)
        draw_symbol(p, QRectF(self.rect()).adjusted(4, 4, -4, -4), self.kind, col)
        p.end()


class NoteToolbar(QWidget):
    keysRequested = Signal()

    def __init__(self, score, parent=None):
        super().__init__(parent)
        self.score = score
        self.values: dict[str, QToolButton] = {}
        self.buttons: list[QToolButton] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(4)
        self._add(row, "▲", tr("Wyżej o jeden dźwięk"), edit.pitch_step, 1)
        self._add(row, "▼", tr("Niżej o jeden dźwięk"), edit.pitch_step, -1)
        self._add(row, "♯", tr("Wyżej o półton"), edit.pitch_alter, 1)
        self._add(row, "♭", tr("Niżej o półton"), edit.pitch_alter, -1)
        row.addSpacing(10)
        for code, base, tip in (("1", "1", tr("Cała nuta")), ("2", "2", tr("Półnuta")), ("3", "4", tr("Ćwierćnuta")),
                                ("4", "8", tr("Ósemka")), ("5", "16", tr("Szesnastka"))):
            self.values[base] = self._add(row, SymbolButton(base), tip, edit.set_duration, code, check=True)
        self.dot = self._add(row, SymbolButton("dot"), tr("Kropka przy nucie"), edit.toggle_dot, check=True)
        row.addSpacing(10)
        self.rest = self._add(row, SymbolButton("rest"), tr("Pauza zamiast nuty (jeszcze raz: nuta)"), None, check=True)
        self.rest.clicked.connect(self._toggle_rest)
        self._add(row, SymbolButton("tie"), tr("Łuk do następnej nuty (jeszcze raz: usuń)"), edit.toggle_arc)
        row.addStretch(1)
        lay.addLayout(row)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.syl = self._add(row, tr("Słowa pod nutą…"), tr("Zmień sylabę pod zaznaczoną nutą"), None, wide=True)
        self.syl.clicked.connect(lambda: self.score.edit_syllable())
        self._add(row, tr("Dodaj nutę"), tr("Wstaw nutę za zaznaczoną"), edit.insert_after, move=1, wide=True)
        self._add(row, tr("Usuń nutę"), tr("Usuń zaznaczoną nutę"), edit.delete_event, move=-1, wide=True)
        row.addStretch(1)
        keys = QPushButton(tr("Skróty klawiszowe"))
        keys.setObjectName("link")
        keys.setFocusPolicy(Qt.NoFocus)
        keys.clicked.connect(self.keysRequested)
        row.addWidget(keys)
        lay.addLayout(row)
        score.selectionChanged.connect(lambda *_: self.sync())
        score.edited.connect(lambda *_: self.sync())
        self.sync()

    def _add(self, row, face, tip: str, fn, *args, move: int = 0, check: bool = False, wide: bool = False) -> QToolButton:
        b = face
        if isinstance(face, str):
            b = QToolButton()
            b.setText(face)
        b.setObjectName("wide" if wide else "note")
        if not wide:
            b.setFixedSize(38, 36)
        b.setToolTip(tip)
        b.setAccessibleName(tip)
        b.setCheckable(check)
        b.setFocusPolicy(Qt.NoFocus)          # fokus zostaje na nutach, więc klawisze dalej działają
        if fn:
            b.clicked.connect(lambda _=False: self._do(fn, *args, move=move))
        row.addWidget(b)
        self.buttons.append(b)
        return b

    def _do(self, fn, *args, move: int = 0) -> None:
        self.score._apply(fn, *args, move=move)
        self.score.setFocus()
        self.sync()

    def _event(self):
        s = self.score
        if not s.piece or not s.sel:
            return None
        try:
            return edit.get_ev(s.piece, *s.sel)
        except (IndexError, KeyError, edit.EditError):
            return None

    def _toggle_rest(self) -> None:
        ev = self._event()
        if ev:
            self._do(edit.to_note if ev.is_rest else edit.to_rest)

    def sync(self) -> None:
        """Podświetl wartość zaznaczonej nuty; bez zaznaczenia przyciski są nieaktywne."""
        ev = self._event()
        for b in self.buttons:
            b.setEnabled(bool(ev))
        base = ev.dur_text.rstrip(".") if ev else ""
        for k, b in self.values.items():
            b.setChecked(k == base)
        self.dot.setChecked(bool(ev) and ev.dur_text.endswith("."))
        self.rest.setChecked(bool(ev) and ev.is_rest)
        self.syl.setEnabled(bool(ev) and not ev.is_rest)
