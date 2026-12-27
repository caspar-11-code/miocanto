"""Widok i edytor odczytanego głosu (własne rysowanie QPainter – szybkie, bez zewnętrznych narzędzi).

Klawisze (gdy widok ma fokus):
  ←/→ poprzednia/następna nuta     ↑/↓ wysokość o stopień gamy     Ctrl+↑/↓ o oktawę
  # lub + podwyższ o półton        b lub - obniż o półton
  1–6 wartość: cała, półnuta, ćwierćnuta, ósemka, szesnastka, trzydziestodwójka     . kropka
  P/R pauza    N nuta    T łuk do następnej nuty (ta sama wysokość = wiązanie, inna = legato)
  L łuk legato (kolejne naciśnięcia wydłużają)    Shift+L usuń legato    G/D z dwudźwięku zostaw górną/dolną
  Insert wstaw kopię    Delete usuń
  F2 / Enter / podwójne kliknięcie – edycja sylaby    Ctrl+Enter – takt poprawny
  Ctrl+Z cofnij    Ctrl+Y ponów    Ctrl+kółko – powiększenie
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QMenu, QToolTip,
                               QWidget)

from ...core.i18n import tr
from ...core import edit
from ...core.model import (Ev, all_lyric_slots, index_by_number, iter_measures, key_fifths, key_signature_alters, measure_label,
                           pitch_parts, time_to_quarters)
from ...core.validate import validate_piece
from .. import theme

STEPS = "cdefgab"
SHARP_POS = [8, 5, 9, 6, 3, 7, 4]      # F C G D A E B (klucz wiolinowy, pozycje od dolnej linii w półodstępach)
FLAT_POS = [4, 7, 3, 6, 2, 5, 1]       # B E A D G C F
BOTTOM_LINE = {"treble": 30, "treble_8": 23, "bass": 18}   # indeks diatoniczny dolnej linii
MUSIC_FONT = "Segoe UI Symbol"


@dataclass
class ELay:
    ei: int
    x: float
    ev: Ev
    head_y: list[float] = field(default_factory=list)


@dataclass
class MLay:
    mi: int
    x0: float
    x1: float
    events: list[ELay] = field(default_factory=list)
    show_time: str | None = None
    show_key: str | None = None


@dataclass
class Row:
    y: float                 # górna krawędź wiersza
    staff_top: float
    height: float
    header_w: float
    key: str
    measures: list[MLay] = field(default_factory=list)


class SyllableDialog(QDialog):
    def __init__(self, parent, verses: int, get_text, verse: int = 1):
        super().__init__(parent)
        self.setWindowTitle(tr("Sylaba tekstu"))
        self.get_text = get_text
        self.combo = QComboBox()
        for v in range(1, verses + 2):
            self.combo.addItem(tr(f"Zwrotka {v}") + (" (nowa)" if v == verses + 1 else ""), v)
        self.combo.setCurrentIndex(max(0, verse - 1))
        self.edit = QLineEdit(get_text(verse))
        self.edit.setPlaceholderText(tr("np. Ho-  (łącznik = sylaba w środku słowa, _ = przedłużenie)"))
        self.combo.currentIndexChanged.connect(lambda: self.edit.setText(self.get_text(self.combo.currentData())))
        lay = QFormLayout(self)
        lay.addRow(tr("Zwrotka:"), self.combo)
        lay.addRow(tr("Sylaba:"), self.edit)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(tr("Zapisz"))
        bb.button(QDialogButtonBox.Cancel).setText(tr("Anuluj"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addRow(bb)
        self.edit.setFocus()
        self.edit.selectAll()

    def values(self) -> tuple[int, str]:
        return self.combo.currentData(), self.edit.text()


class ScoreView(QWidget):
    selectionChanged = Signal(int, int)      # takt, zdarzenie
    edited = Signal(int)                     # takt po edycji
    message = Signal(str)                    # komunikat dla paska stanu
    linesRequested = Signal(int)             # „Inna linia nut dla tego taktu…”

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.piece: dict | None = None
        self.g = 9.0                     # odstęp linii pięciolinii (px)
        self.rows: list[Row] = []
        self.sel: tuple[int, int] | None = None
        self.cursor: tuple[int, int] | None = None
        self.undo_stack: list[str] = []
        self.redo_stack: list[str] = []
        self.readonly = False
        self._ctx = []
        self._slots: dict[tuple[int, int], int] = {}
        self._verses = 0
        self._slurs: list = []
        self._rep_start: set[int] = set()
        self._rep_end: set[int] = set()
        self._voltas: list = []
        self._signs: dict = {}
        self.setMinimumHeight(200)

    # ------------------------------------------------------------------ dane
    def set_piece(self, piece: dict | None, keep_undo: bool = False) -> None:
        self.piece = piece
        if not keep_undo:
            self.undo_stack.clear()
            self.redo_stack.clear()
        self.sel = None if not piece or not piece["measures"] else self.sel
        self.relayout()

    def clef(self) -> str:
        p = self.piece or {}
        c = p.get("clef")
        if c in BOTTOM_LINE:
            return c
        return {"T": "treble_8", "B": "bass"}.get(p.get("voice", "A"), "treble")

    def relayout(self) -> None:
        self.rows = []
        if not self.piece:
            self.setMinimumHeight(200)
            self.update()
            return
        self._ctx = list(iter_measures(self.piece))
        self._slots = {s: k for k, s in enumerate(all_lyric_slots(self.piece))}
        self._verses = len(self.piece.get("lyrics_extra_verses") or [])
        self._slurs = edit.slurs(self.piece)
        self._rep_start, self._rep_end = edit.repeat_marks(self.piece)
        self._voltas = self._volta_ranges()
        self._signs = self._sign_texts()
        has_lyrics = any(e.syl for mc in self._ctx for e in mc.events) or self._verses
        g = self.g
        lyr_font = self._lyric_font()
        fm = QFontMetricsF(lyr_font)
        width = max(400.0, self.width() - 24)
        n_verse_rows = (1 + self._verses) if has_lyrics else 0
        row_h = g * 4 + g * 9 + n_verse_rows * fm.height() * 1.15 + g * 2
        # szerokości taktów
        widths = []
        prev_time, prev_key = None, None
        for mc in self._ctx:
            w = g * (2.0 + 1.4 * (mc.index in self._rep_start) + 1.4 * (mc.index in self._rep_end))
            show_time = mc.time if mc.time != prev_time else None
            show_key = mc.key if (mc.key != prev_key and prev_key is not None) else None
            if show_time and prev_time is not None:
                w += g * 3
            if show_key:
                w += g * (1.2 * abs(key_fifths(mc.key)) + 2)
            prev_time, prev_key = mc.time, mc.key
            for e in mc.events:
                q = float(e.dur) if e.dur else 1.0
                ew = g * (2.6 + 2.0 * math.sqrt(max(q, 0.125)))
                if e.syl:
                    ew = max(ew, fm.horizontalAdvance(e.syl) + g * 0.8)
                ew += g * 1.0 if (not e.is_rest and self._needs_accidental_guess(e)) else 0
                w += ew
            widths.append((w, show_time, show_key))
        # łamanie wierszy
        y = 10.0
        i = 0
        n = len(self._ctx)
        while i < n:
            key = self._ctx[i].key
            header = g * (4.5 + 1.2 * abs(key_fifths(key))) + (g * 3 if i == 0 else 0)
            avail = width - header - 10
            j, used = i, 0.0
            while j < n and (used + widths[j][0] <= avail or j == i):
                used += widths[j][0]
                j += 1
            scale = (avail / used) if (j < n and used > 0) else 1.0
            scale = min(scale, 1.6)
            row = Row(y, y + g * 5, row_h, header, key)
            x = 10 + header
            for k in range(i, j):
                w = widths[k][0] * scale
                ml = MLay(k, x, x + w, show_time=widths[k][1] if k > i or i == 0 else None,
                          show_key=widths[k][2] if k > i else None)
                self._place_events(ml, row, scale)
                row.measures.append(ml)
                x += w
            self.rows.append(row)
            y += row_h
            i = j
        self.setMinimumHeight(int(y + 20))
        self.update()

    def _volta_ranges(self) -> list[tuple[int, int, str]]:
        idx = index_by_number(self.piece)
        return [(idx[a], idx[b], f"{k + 1}.") for r in edit.repeats(self.piece)
                for k, (a, b) in enumerate(r.get("endings") or []) if a in idx and b in idx]

    def _sign_texts(self) -> dict[int, list[tuple[str, bool]]]:
        """{takt: [(napis, czy przy końcu taktu)]} – Segno, Fine, Coda, D.S./D.C."""
        idx, form, out = index_by_number(self.piece), self.piece.get("form") or {}, {}
        names = {"segno": ("𝄋", False), "coda": ("𝄌", False), "fine": ("Fine", True), "to_coda": ("To Coda", True),
                 **{k: (v, True) for k, v in edit.JUMPS.items()}}
        for key, item in names.items():
            if form.get(key) in idx and form.get(key) is not None:
                out.setdefault(idx[form[key]], []).append(item)
        return out

    def _needs_accidental_guess(self, e: Ev) -> bool:
        return any(pitch_parts(p)[1] != 0 for p in e.pitches)

    def _place_events(self, ml: MLay, row: Row, scale: float) -> None:
        g = self.g
        mc = self._ctx[ml.mi]
        x = ml.x0 + g * (1.2 + 1.4 * (ml.mi in self._rep_start))
        if ml.show_time and ml.mi > 0 and ml.x0 > 10 + row.header_w + 1:
            x += g * 3 * scale
        if ml.show_key:
            x += g * (1.2 * abs(key_fifths(ml.show_key)) + 2) * scale
        total = sum((float(e.dur) for e in mc.events), 0.0) or 1.0
        inner = ml.x1 - x - g * (0.8 + 1.4 * (ml.mi in self._rep_end))
        weights = [2.6 + 2.0 * math.sqrt(max(float(e.dur) if e.dur else 1.0, 0.125)) for e in mc.events]
        wsum = sum(weights) or 1.0
        for k, e in enumerate(mc.events):
            w = inner * weights[k] / wsum
            ex = x + (w * 0.5 if e.kind == "mrest" else g * 0.9)
            if e.kind == "mrest":
                ex = (ml.x0 + ml.x1) / 2
            ml.events.append(ELay(k, ex, e))
            x += w
        _ = total

    # ------------------------------------------------------------------ rysowanie
    def _lyric_font(self) -> QFont:
        f = QFont("Segoe UI")
        f.setPointSizeF(max(7.0, self.g * 0.95))
        return f

    def _pos(self, pitch: str) -> int:
        step, _alt, octv = pitch_parts(pitch)
        return octv * 7 + STEPS.index(step) - BOTTOM_LINE[self.clef()]

    def paintEvent(self, ev):
        c = theme.colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(c["paper"]))
        if not self.piece:
            p.setPen(QColor("#888"))
            p.drawText(self.rect(), Qt.AlignCenter, tr("Brak odczytanych nut"))
            return
        ink = QColor(c["ink"])
        clip = ev.rect()
        for row in self.rows:
            if row.y > clip.bottom() or row.y + row.height < clip.top():
                continue
            self._paint_row(p, row, ink, c)

    def _paint_row(self, p: QPainter, row: Row, ink: QColor, c: dict) -> None:
        g = self.g
        top = row.staff_top
        x_start = 10
        x_end = row.measures[-1].x1 if row.measures else self.width() - 10
        # tło taktów (flagi / zaznaczenie)
        for ml in row.measures:
            meas = self._ctx[ml.mi].meas
            conf = meas.get("confidence")
            col = None
            if conf == "low":
                col = c["flag_low"]
            elif conf == "medium":
                col = c["flag_med"]
            elif meas.get("checked"):
                col = c["flag_edit"]
            if col:
                p.fillRect(QRectF(ml.x0, top - g * 2.5, ml.x1 - ml.x0, g * 9), QColor(col))
            if self.sel and self.sel[0] == ml.mi:
                p.setPen(QPen(QColor(c["sel"]), 1.5, Qt.DashLine))
                p.setBrush(Qt.NoBrush)
                p.drawRect(QRectF(ml.x0 + 1, top - g * 2.5, ml.x1 - ml.x0 - 2, g * 9))
        # pięciolinia
        p.setPen(QPen(ink, 1.0))
        for k in range(5):
            y = top + k * g
            p.drawLine(QPointF(x_start, y), QPointF(x_end, y))
        p.drawLine(QPointF(x_start, top), QPointF(x_start, top + 4 * g))
        # klucz, znaki przykluczowe, metrum
        x = x_start + g * 0.4
        self._draw_clef(p, x, top, ink)
        x += g * 3.2
        x = self._draw_keysig(p, x, top, row.key, ink)
        first = row.measures[0] if row.measures else None
        if first and first.mi == 0:
            self._draw_time(p, x + g * 0.4, top, self._ctx[0].time, ink)
        # takty
        lf = self._lyric_font()
        for ml in row.measures:
            self._paint_measure(p, row, ml, ink, c, lf)
        self._paint_slurs(p, row, ink)
        self._paint_voltas(p, row, ink)
        # numer taktu na początku wiersza
        if row.measures:
            f = QFont("Segoe UI")
            f.setPointSizeF(max(6.5, g * 0.8))
            f.setItalic(True)
            p.setFont(f)
            p.setPen(ink)
            p.drawText(QPointF(x_start, top - g * 2.8), measure_label(self._ctx[row.measures[0].mi].meas.get("n")))

    def _paint_slurs(self, p, row: Row, ink) -> None:
        """Łuki legato nad nutami; łuk przechodzący do następnego wiersza rysowany w dwóch częściach."""
        g = self.g
        first, last = row.measures[0].mi, row.measures[-1].mi
        els = {(ml.mi, el.ei): el for ml in row.measures for el in ml.events}
        for a, b in self._slurs:
            if b[0] < first or a[0] > last:
                continue
            ea, eb = els.get(a), els.get(b)
            x0 = ea.x if ea else row.measures[0].x0 + g * 0.3
            x1 = eb.x if eb else row.measures[-1].x1 + g * 0.6
            under = [el for k, el in els.items() if a <= k <= b and el.head_y and not el.ev.is_rest]
            if not under or x1 <= x0:
                continue
            tops = [self._top_y(el, row) for el in under]
            y0 = (self._top_y(ea, row) if ea else tops[0]) - g * 0.7
            y1 = (self._top_y(eb, row) if eb else tops[-1]) - g * 0.7
            peak = min(min(tops) - g * 0.8, min(y0, y1) - g * 0.9)
            sel = self.sel in (a, b)
            path = QPainterPath(QPointF(x0, y0))
            path.quadTo(QPointF((x0 + x1) / 2, 2 * peak - (y0 + y1) / 2), QPointF(x1, y1))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(theme.colors()["sel"]) if sel else ink, 1.7))
            p.drawPath(path)

    def _top_y(self, el: ELay, row: Row) -> float:
        """Górna krawędź nuty razem z laseczką."""
        g = self.g
        ys = el.head_y or [row.staff_top + 2 * g]
        positions = [self._pos(pt) for pt in el.ev.pitches]
        up = bool(positions) and sum(positions) / len(positions) < 4 and not el.ev.dur_text.startswith(("1", "\\")) \
            or el.ev.dur_text.startswith("16") and bool(positions) and sum(positions) / len(positions) < 4
        return min(ys) - (g * 3.3 if up else g * 0.5)

    def _paint_voltas(self, p, row: Row, ink) -> None:
        g = self.g
        y = row.staff_top - g * 3.6
        f = QFont("Segoe UI")
        f.setPointSizeF(max(6.5, g * 0.8))
        for a, b, label in self._voltas:
            mls = [ml for ml in row.measures if a <= ml.mi <= b]
            if not mls:
                continue
            x0, x1 = mls[0].x0 + g * 0.2, mls[-1].x1 - g * 0.3
            p.setPen(QPen(ink, 1.3))
            p.drawLine(QPointF(x0, y), QPointF(x1, y))
            if mls[0].mi == a:
                p.drawLine(QPointF(x0, y), QPointF(x0, y + g * 1.3))
                p.setFont(f)
                p.drawText(QPointF(x0 + g * 0.4, y + g * 1.15), label)
            if mls[-1].mi == b:
                p.drawLine(QPointF(x1, y), QPointF(x1, y + g * 1.3))

    def _paint_repeat(self, p, x: float, top: float, start: bool, ink) -> None:
        """Kreska z dwiema kropkami: gruba + cienka, kropki po stronie powtarzanego fragmentu."""
        g, d = self.g, 1 if start else -1
        p.setPen(QPen(ink, g * 0.42, Qt.SolidLine, Qt.FlatCap))
        xb = x + d * g * 0.21
        p.drawLine(QPointF(xb, top), QPointF(xb, top + 4 * g))
        p.setPen(QPen(ink, 1.1))
        p.drawLine(QPointF(x + d * g * 0.75, top), QPointF(x + d * g * 0.75, top + 4 * g))
        p.setPen(Qt.NoPen)
        p.setBrush(ink)
        for k in (1.5, 2.5):
            p.drawEllipse(QPointF(x + d * g * 1.2, top + k * g), g * 0.21, g * 0.21)

    def _paint_measure(self, p, row, ml: MLay, ink, c, lf) -> None:
        g = self.g
        top = row.staff_top
        mc = self._ctx[ml.mi]
        meas = mc.meas
        # numer taktu (mały, nad taktem)
        f = QFont("Segoe UI")
        f.setPointSizeF(max(6.0, g * 0.7))
        p.setFont(f)
        p.setPen(QColor("#777"))
        p.drawText(QPointF(ml.x0 + 2, top - g * 1.2), measure_label(meas.get("n")))
        x = ml.x0 + g * 0.6
        if ml.show_key:
            x = self._draw_keysig(p, x, top, ml.show_key, ink) + g * 0.3
        if ml.show_time and ml.mi > 0 and ml is not row.measures[0]:
            self._draw_time(p, x, top, ml.show_time, ink)
        if ml.show_time and ml.mi > 0 and ml is row.measures[0]:
            self._draw_time(p, ml.x0 + g * 0.3, top, ml.show_time, ink)
        # tempo / oznaczenie
        tempo = meas.get("tempo") or {}
        if tempo.get("text") or tempo.get("bpm"):
            ft = QFont("Segoe UI")
            ft.setPointSizeF(max(6.5, g * 0.85))
            ft.setBold(True)
            p.setFont(ft)
            p.setPen(ink)
            t = tempo.get("text") or ""
            if tempo.get("bpm"):
                t = (t + f" ♩={tempo['bpm']:g}").strip()
            p.drawText(QPointF(ml.x0 + g * 1.5, top - g * 2.9), t)
        # nuty
        alters = dict(key_signature_alters(mc.key))
        local: dict[tuple[str, int], int] = {}
        prev_tie_end = None
        for el in ml.events:
            self._paint_event(p, row, ml, el, ink, c, alters, local, lf)
            prev_tie_end = el
        _ = prev_tie_end
        # znaki formy
        for text, at_end in self._signs.get(ml.mi, []):
            fs = QFont(MUSIC_FONT if len(text) <= 2 else "Segoe UI")
            fs.setPointSizeF(g * (1.6 if len(text) <= 2 else 0.95))
            fs.setItalic(len(text) > 2)
            fs.setBold(len(text) > 2)
            p.setFont(fs)
            p.setPen(ink)
            r = QRectF(ml.x0, top - g * 4.6, ml.x1 - ml.x0 - g * 1.4, g * 2.2)
            p.drawText(r, (Qt.AlignRight if at_end else Qt.AlignLeft) | Qt.AlignVCenter, text)
        # kreska taktowa
        if ml.mi in self._rep_start:
            self._paint_repeat(p, ml.x0, top, True, ink)
        if ml.mi in self._rep_end:
            self._paint_repeat(p, ml.x1, top, False, ink)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(ink, 1.0))
        p.drawLine(QPointF(ml.x1, top), QPointF(ml.x1, top + 4 * g))
        if ml.mi == len(self._ctx) - 1 and ml.mi not in self._rep_end:
            p.setPen(QPen(ink, 3.0))
            p.drawLine(QPointF(ml.x1 - 2, top), QPointF(ml.x1 - 2, top + 4 * g))
        # znacznik flag (trójkąt w rogu)
        if meas.get("flags"):
            col = QColor(c["danger"] if meas.get("confidence") == "low" else c["warn"])
            path = QPainterPath()
            path.moveTo(ml.x1 - g * 1.2, top - g * 2.5)
            path.lineTo(ml.x1 - 1, top - g * 2.5)
            path.lineTo(ml.x1 - 1, top - g * 1.3)
            path.closeSubpath()
            p.fillPath(path, col)

    def _paint_event(self, p, row, ml, el: ELay, ink, c, alters, local, lf) -> None:
        g = self.g
        top = row.staff_top
        bottom = top + 4 * g
        e = el.ev
        selected = self.sel == (ml.mi, el.ei)
        playing = self.cursor == (ml.mi, el.ei)
        col = QColor(c["sel"]) if selected else ink
        if selected:
            p.fillRect(QRectF(el.x - g * 0.9, top - g * 2.2, g * 2.6, g * 8.4), QColor(41, 98, 255, 40))
        if playing:
            p.setPen(QPen(QColor(c["accent2"]), 2.5))
            p.drawLine(QPointF(el.x + g * 0.5, top - g * 2.4), QPointF(el.x + g * 0.5, bottom + g * 2.4))
        q = float(e.dur) if e.dur else 1.0
        base = e.dur_text.rstrip(".")
        dots = len(e.dur_text) - len(base)
        if e.is_rest:
            self._draw_rest(p, el.x, top, base if e.kind != "mrest" else "1", col, e.kind == "mrest", e.mul)
            if dots and e.kind != "mrest":
                p.setBrush(col)
                p.setPen(Qt.NoPen)
                p.drawEllipse(QPointF(el.x + g * 1.6, top + g * 1.5), g * 0.17, g * 0.17)
            el.head_y = [top + 2 * g]
        else:
            positions = sorted(self._pos(pt) for pt in e.pitches)
            el.head_y = [bottom - ps * g / 2 for ps in positions]
            filled = q < 2.0 or base in ("4", "8", "16", "32", "64")
            if base in ("2",):
                filled = False
            if base in ("1", "\\breve"):
                filled = False
            hw, hh = g * 0.68, g * 0.48
            # linie dodane
            p.setPen(QPen(ink, 1.0))
            lo, hi = positions[0], positions[-1]
            for ps in range(-2, lo - 1, -2):
                y = bottom - ps * g / 2
                p.drawLine(QPointF(el.x - hw * 1.6, y), QPointF(el.x + hw * 1.6, y))
            for ps in range(10, hi + 1, 2):
                y = bottom - ps * g / 2
                p.drawLine(QPointF(el.x - hw * 1.6, y), QPointF(el.x + hw * 1.6, y))
            # znaki chromatyczne
            fam = QFont(MUSIC_FONT)
            fam.setPointSizeF(g * 1.15)
            for pt, ps in zip(sorted(e.pitches, key=self._pos), positions):
                step, alt, octv = pitch_parts(pt)
                cur = local.get((step, octv), alters.get(step, 0))
                if alt != cur:
                    sym = {1: "♯", -1: "♭", 0: "♮", 2: "𝄪", -2: "𝄫"}.get(alt, "?")
                    p.setFont(fam)
                    p.setPen(col)
                    y = bottom - ps * g / 2
                    p.drawText(QRectF(el.x - hw - g * 1.5, y - g * 1.2, g * 1.4, g * 2.4),
                               Qt.AlignCenter, sym)
                    local[(step, octv)] = alt
            # główki
            p.setPen(QPen(col, 1.3))
            p.setBrush(QBrush(col) if filled else Qt.NoBrush)
            for y in el.head_y:
                p.save()
                p.translate(el.x, y)
                p.rotate(-20)
                p.drawEllipse(QPointF(0, 0), hw, hh)
                p.restore()
            # laseczka i chorągiewki
            if base not in ("1", "\\breve"):
                mid = sum(positions) / len(positions)
                up = mid < 4
                p.setPen(QPen(col, 1.2))
                if up:
                    sx = el.x + hw * 0.92
                    y0, y1 = el.head_y[-1], min(el.head_y) - g * 3.3
                    y_head = max(el.head_y)
                    p.drawLine(QPointF(sx, y_head), QPointF(sx, y1))
                else:
                    sx = el.x - hw * 0.92
                    y_head = min(el.head_y)
                    y1 = max(el.head_y) + g * 3.3
                    p.drawLine(QPointF(sx, y_head), QPointF(sx, y1))
                nflags = {"8": 1, "16": 2, "32": 3, "64": 4}.get(base, 0)
                for k in range(nflags):
                    yy = y1 + (k * g * 0.8 if up else -k * g * 0.8)
                    path = QPainterPath(QPointF(sx, yy))
                    if up:
                        path.cubicTo(QPointF(sx + g * 0.2, yy + g * 0.9), QPointF(sx + g * 1.3, yy + g * 1.1),
                                     QPointF(sx + g * 0.9, yy + g * 2.2))
                    else:
                        path.cubicTo(QPointF(sx + g * 0.2, yy - g * 0.9), QPointF(sx + g * 1.3, yy - g * 1.1),
                                     QPointF(sx + g * 0.9, yy - g * 2.2))
                    p.setBrush(Qt.NoBrush)
                    p.setPen(QPen(col, 1.6))
                    p.drawPath(path)
            # kropki
            if dots:
                p.setPen(Qt.NoPen)
                p.setBrush(col)
                for ps, y in zip(positions, el.head_y):
                    yd = y - (g / 4 if ps % 2 == 0 else 0)
                    for d in range(dots):
                        p.drawEllipse(QPointF(el.x + hw + g * (0.5 + 0.5 * d), yd), g * 0.16, g * 0.16)
            # łuk wiązania
            if e.tie:
                p.setPen(QPen(col, 1.2))
                p.setBrush(Qt.NoBrush)
                y = max(el.head_y) + g * 0.6
                path = QPainterPath(QPointF(el.x + hw, y))
                nx = self._next_x(ml, el)
                path.quadTo(QPointF((el.x + nx) / 2, y + g * 1.0), QPointF(nx - hw, y))
                p.drawPath(path)
        # fermata
        if e.fermata:
            p.setPen(QPen(col, 1.3))
            p.setBrush(Qt.NoBrush)
            y = top - g * 1.4
            p.drawArc(QRectF(el.x - g * 0.9, y - g * 0.4, g * 1.8, g * 1.6), 0, 180 * 16)
            p.setBrush(col)
            p.drawEllipse(QPointF(el.x, y + g * 0.25), g * 0.15, g * 0.15)
        # dynamika
        if e.dyn:
            fd = QFont("Times New Roman")
            fd.setPointSizeF(g * 1.1)
            fd.setBold(True)
            fd.setItalic(True)
            p.setFont(fd)
            p.setPen(ink)
            p.drawText(QPointF(el.x - g * 0.6, bottom + g * 2.6), e.dyn)
        # tekst
        if not e.is_rest:
            p.setFont(lf)
            fm = QFontMetricsF(lf)
            y = bottom + g * 4.4
            verses = [e.syl or ""]
            k = self._slots.get((ml.mi, el.ei))
            for v in (self.piece.get("lyrics_extra_verses") or []):
                syls = v[1:]
                verses.append(syls[k] if k is not None and k < len(syls) else "")
            for vi, s in enumerate(verses):
                if s:
                    p.setPen(col if selected else ink)
                    w = fm.horizontalAdvance(s)
                    p.drawText(QPointF(el.x - min(w / 2, g * 0.9), y + vi * fm.height() * 1.15), s)

    def _next_x(self, ml: MLay, el: ELay) -> float:
        k = ml.events.index(el)
        if k + 1 < len(ml.events):
            return ml.events[k + 1].x
        return ml.x1 + self.g * 1.5

    def _draw_rest(self, p, x, top, base, col, whole_bar=False, mul=None):
        g = self.g
        p.setPen(QPen(col, 1.4))
        p.setBrush(col)
        if base in ("1", "\\breve"):
            p.drawRect(QRectF(x - g * 0.6, top + g, g * 1.2, g * 0.5))
            if mul and mul not in ("1", "1/1"):
                f = QFont("Segoe UI")
                f.setBold(True)
                f.setPointSizeF(g)
                p.setFont(f)
                p.drawText(QPointF(x - g * 0.4, top - g * 0.6), mul)
        elif base == "2":
            p.drawRect(QRectF(x - g * 0.6, top + 1.5 * g, g * 1.2, g * 0.5))
        elif base == "4":
            path = QPainterPath(QPointF(x - g * 0.2, top + g * 0.6))
            path.lineTo(QPointF(x + g * 0.45, top + g * 1.5))
            path.lineTo(QPointF(x - g * 0.25, top + g * 2.3))
            path.lineTo(QPointF(x + g * 0.4, top + g * 3.0))
            path.quadTo(QPointF(x - g * 0.6, top + g * 2.6), QPointF(x + g * 0.0, top + g * 3.5))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(col, g * 0.28))
            p.drawPath(path)
        else:
            n = {"8": 1, "16": 2, "32": 3, "64": 4}.get(base, 1)
            p.setPen(QPen(col, 1.4))
            p.drawLine(QPointF(x + g * 0.5, top + g * 1.0), QPointF(x - g * 0.1, top + g * (3.0 + 0.5 * (n - 1))))
            for k in range(n):
                yy = top + g * (1.0 + 0.9 * k)
                p.setPen(Qt.NoPen)
                p.drawEllipse(QPointF(x - g * 0.15 - k * g * 0.12, yy + g * 0.15), g * 0.26, g * 0.26)
                p.setPen(QPen(col, 1.2))
                p.drawLine(QPointF(x - g * 0.15 - k * g * 0.12, yy + g * 0.3), QPointF(x + g * 0.5 - k * g * 0.12, yy))

    def _draw_clef(self, p, x, top, ink):
        g = self.g
        clef = self.clef()
        f = QFont(MUSIC_FONT)
        p.setPen(ink)
        if clef in ("treble", "treble_8"):
            f.setPointSizeF(g * 3.4)
            p.setFont(f)
            p.drawText(QRectF(x - g * 0.6, top - g * 2.6, g * 4, g * 9), Qt.AlignLeft | Qt.AlignVCenter, "𝄞")
            if clef == "treble_8":
                f2 = QFont("Segoe UI")
                f2.setPointSizeF(g * 0.8)
                p.setFont(f2)
                p.drawText(QPointF(x + g * 0.8, top + g * 6.2), "8")
        else:
            f.setPointSizeF(g * 2.6)
            p.setFont(f)
            p.drawText(QRectF(x - g * 0.3, top - g * 2.7, g * 4, g * 8), Qt.AlignLeft | Qt.AlignVCenter, "𝄢")

    def _draw_keysig(self, p, x, top, key, ink) -> float:
        g = self.g
        n = key_fifths(key)
        if not n:
            return x
        shift = -2 if self.clef() == "bass" else 0
        f = QFont(MUSIC_FONT)
        f.setPointSizeF(g * 1.15)
        p.setFont(f)
        p.setPen(ink)
        bottom = top + 4 * g
        poss = SHARP_POS if n > 0 else FLAT_POS
        sym = "♯" if n > 0 else "♭"
        for k in range(abs(n)):
            ps = poss[k] + shift
            y = bottom - ps * g / 2
            p.drawText(QRectF(x + k * g * 1.1, y - g * 1.25, g * 1.2, g * 2.4), Qt.AlignCenter, sym)
        return x + abs(n) * g * 1.1 + g * 0.6

    def _draw_time(self, p, x, top, time, ink):
        g = self.g
        f = QFont("Times New Roman")
        f.setBold(True)
        f.setPointSizeF(g * 1.55)
        p.setFont(f)
        p.setPen(ink)
        if time in ("4/4", "C"):
            pass
        a, _, b = time.partition("/")
        p.drawText(QRectF(x, top - g * 0.15, g * 2.2, g * 2.2), Qt.AlignCenter, a)
        p.drawText(QRectF(x, top + g * 1.95, g * 2.2, g * 2.2), Qt.AlignCenter, b)

    # ------------------------------------------------------------------ zaznaczenie
    def _find(self, mi: int) -> tuple[Row, MLay] | None:
        for r in self.rows:
            for ml in r.measures:
                if ml.mi == mi:
                    return r, ml
        return None

    def select(self, mi: int, ei: int | None = 0, emit: bool = True) -> None:
        if not self.piece or not (0 <= mi < len(self.piece["measures"])):
            return
        n = len(self.piece["measures"][mi].get("events", []))
        ei = 0 if ei is None else max(0, min(ei, n - 1))
        self.sel = (mi, ei)
        self.update()
        self.ensure_visible(mi)
        if emit:
            self.selectionChanged.emit(mi, ei)

    def ensure_visible(self, mi: int) -> None:
        f = self._find(mi)
        if not f:
            return
        r, ml = f
        sa = self.parent()
        while sa is not None and not hasattr(sa, "ensureVisible"):
            sa = sa.parent()
        if sa is not None:
            sa.ensureVisible(int((ml.x0 + ml.x1) / 2), int(r.y + r.height / 2), 50, int(r.height / 2 + 20))

    def set_cursor(self, mi: int | None, ei: int | None = None) -> None:
        new = None if mi is None else (mi, ei if ei is not None else 0)
        if new != self.cursor:
            self.cursor = new
            if new:
                self.ensure_visible(new[0])
            self.update()

    def hit(self, pos) -> tuple[int, int, str] | None:
        """(takt, zdarzenie, strefa: 'note'|'lyric'|'measure')."""
        g = self.g
        for r in self.rows:
            if r.y <= pos.y() < r.y + r.height:
                for ml in r.measures:
                    if ml.x0 <= pos.x() <= ml.x1:
                        if not ml.events:
                            return ml.mi, 0, "measure"
                        best = min(ml.events, key=lambda el: abs(el.x - pos.x()))
                        zone = "lyric" if pos.y() > r.staff_top + 4 * g + g * 3 else "note"
                        return ml.mi, best.ei, zone
        return None

    # ------------------------------------------------------------------ mysz
    def mousePressEvent(self, e):
        self.setFocus()
        h = self.hit(e.position())
        if h:
            self.select(h[0], h[1])
        if e.button() == Qt.RightButton and h:
            self._context_menu(e.globalPosition().toPoint())

    def mouseDoubleClickEvent(self, e):
        h = self.hit(e.position())
        if h:
            self.select(h[0], h[1])
            self.edit_syllable()

    def mouseMoveEvent(self, e):
        h = self.hit(e.position())
        if h and self.piece:
            meas = self.piece["measures"][h[0]]
            if meas.get("flags"):
                QToolTip.showText(e.globalPosition().toPoint(),
                                  tr(f"Takt {measure_label(meas.get('n'))}:\n• ") + "\n• ".join(map(tr, meas["flags"])), self)
                return
        QToolTip.hideText()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.set_zoom(self.g + (1 if e.angleDelta().y() > 0 else -1))
            e.accept()
        else:
            super().wheelEvent(e)

    def set_zoom(self, g: float) -> None:
        self.g = max(6.0, min(18.0, g))
        self.relayout()
        if self.sel:
            self.ensure_visible(self.sel[0])

    def resizeEvent(self, e):
        if abs(e.size().width() - e.oldSize().width()) > 2:
            self.relayout()
        super().resizeEvent(e)

    def _context_menu(self, gpos) -> None:
        if not self.sel or self.readonly:
            return
        mi, ei = self.sel
        ev = edit.get_ev(self.piece, mi, ei)
        m = QMenu(self)
        a_ok = m.addAction(tr("✔  Ten takt jest dobry\tCtrl+Enter"))
        m.addSeparator()
        a_syl = m.addAction(tr("Słowa pod nutą…\tF2"))
        a_rest = m.addAction(tr("Zamień na pauzę\tP")) if not ev.is_rest else m.addAction(tr("Zamień na nutę\tN"))
        a_tie = m.addAction(tr("Łuk do następnej nuty\tT"))
        a_tie.setEnabled(not ev.is_rest)
        a_slur = m.addAction(tr("Łuk nad kilkoma nutami (jeszcze raz: dłuższy)\tL"))
        a_slur.setEnabled(not ev.is_rest)
        a_noslur = m.addAction(tr("Usuń łuk nad nutami\tShift+L"))
        a_noslur.setEnabled(any(a <= (mi, ei) <= b for a, b in self._slurs))
        a_top = a_low = None
        if ev.kind == "chord":
            a_top = m.addAction(tr("Dwa dźwięki naraz: zostaw górny\tG"))
            a_low = m.addAction(tr("Dwa dźwięki naraz: zostaw dolny\tD"))
        a_ins = m.addAction(tr("Dodaj nutę\tInsert"))
        a_del = m.addAction(tr("Usuń nutę\tDelete"))
        m.addSeparator()
        a_up = m.addAction(tr("Oktawa wyżej\tCtrl+↑"))
        a_dn = m.addAction(tr("Oktawa niżej\tCtrl+↓"))
        form_acts = self._form_menu(m.addMenu(tr("Powtórki, volty, D.C. i D.S.")), mi)
        extra = m.addAction(tr("Inna linia nut dla tego taktu…"))
        meas = self.piece["measures"][mi]
        if meas.get("flags"):
            m.addSeparator()
            for f in meas["flags"]:
                a = m.addAction("⚑ " + tr(f))
                a.setEnabled(False)
        act = m.exec(gpos)
        if act == a_ok:
            self.approve()
        elif act == a_syl:
            self.edit_syllable()
        elif act == a_rest:
            self._apply(edit.to_note if ev.is_rest else edit.to_rest)
        elif act == a_tie:
            self._apply(edit.toggle_arc)
        elif act == a_slur:
            self._apply(edit.slur_extend)
        elif act == a_noslur:
            self._apply(edit.slur_remove)
        elif act is not None and act in (a_top, a_low):
            self._apply(edit.pick_chord_note, "upper" if act == a_top else "lower")
        elif act == extra:
            self.linesRequested.emit(mi)
        elif act in form_acts:
            fn, args = form_acts[act]
            self.apply_piece(fn, mi, *args)
        elif act == a_ins:
            self._apply(edit.insert_after, move=1)
        elif act == a_del:
            self._apply(edit.delete_event, move=-1)
        elif act == a_up:
            self._apply(edit.pitch_octave, 1)
        elif act == a_dn:
            self._apply(edit.pitch_octave, -1)

    def _form_menu(self, m: QMenu, mi: int) -> dict:
        """Ręczne poprawianie formy: {akcja: (funkcja, argumenty)}."""
        n = self.piece["measures"][mi].get("n")
        form = self.piece.get("form") or {}
        acts = {}

        def add(text, fn, *args, on=None):
            a = m.addAction(text)
            if on is not None:
                a.setCheckable(True)
                a.setChecked(on)
            acts[a] = (fn, args)

        add(tr("Początek powtórki  𝄆  przed tym taktem"), edit.toggle_repeat_start, on=mi in self._rep_start)
        add(tr("Koniec powtórki  𝄇  za tym taktem"), edit.toggle_repeat_end, on=mi in self._rep_end)
        m.addSeparator()
        add(tr("1. volta zaczyna się w tym takcie"), edit.set_first_volta)
        add(tr("2. volta kończy się w tym takcie"), edit.set_second_volta_end)
        add(tr("Usuń volty z tego miejsca"), edit.remove_voltas)
        m.addSeparator()
        for key, name in {**edit.SIGNS, **edit.JUMPS}.items():
            add(name, edit.toggle_sign, key, on=form.get(key) is not None and form.get(key) == n)
        return acts

    # ------------------------------------------------------------------ klawiatura
    def keyPressEvent(self, e):
        if not self.piece or not self.sel:
            if self.piece and e.key() in (Qt.Key_Right, Qt.Key_Left):
                self.select(0, 0)
            return super().keyPressEvent(e)
        k, t, mod = e.key(), e.text(), e.modifiers()
        ctrl = bool(mod & Qt.ControlModifier)
        if ctrl and k == Qt.Key_Z:
            self.undo()
        elif ctrl and k == Qt.Key_Y:
            self.redo()
        elif ctrl and k in (Qt.Key_Return, Qt.Key_Enter):
            self.approve()
        elif k == Qt.Key_Right:
            self.move(1)
        elif k == Qt.Key_Left:
            self.move(-1)
        elif self.readonly:
            return super().keyPressEvent(e)
        elif k == Qt.Key_Up:
            self._apply(edit.pitch_octave, 1) if ctrl else self._apply(edit.pitch_step, 1)
        elif k == Qt.Key_Down:
            self._apply(edit.pitch_octave, -1) if ctrl else self._apply(edit.pitch_step, -1)
        elif t in ("#", "+"):
            self._apply(edit.pitch_alter, 1)
        elif t in ("b", "-"):
            self._apply(edit.pitch_alter, -1)
        elif t in ("1", "2", "3", "4", "5", "6"):
            self._apply(edit.set_duration, t)
        elif t in (".", ","):
            self._apply(edit.toggle_dot)
        elif t.lower() in ("p", "r") or k == Qt.Key_0:
            self._apply(edit.to_rest)
        elif t.lower() == "n":
            self._apply(edit.to_note)
        elif t.lower() == "t" or t == "~":
            self._apply(edit.toggle_arc)
        elif k == Qt.Key_L:
            self._apply(edit.slur_remove if mod & Qt.ShiftModifier else edit.slur_extend)
        elif t.lower() in ("g", "d"):
            self._apply(edit.pick_chord_note, "upper" if t.lower() == "g" else "lower")
        elif k == Qt.Key_Insert:
            self._apply(edit.insert_after, move=1)
        elif k == Qt.Key_Delete:
            self._apply(edit.delete_event, move=-1)
        elif k in (Qt.Key_F2, Qt.Key_Return, Qt.Key_Enter):
            self.edit_syllable()
        else:
            return super().keyPressEvent(e)
        e.accept()

    def move(self, d: int) -> None:
        mi, ei = self.sel
        n = len(self.piece["measures"][mi]["events"])
        ei += d
        if ei >= n:
            if mi + 1 < len(self.piece["measures"]):
                mi, ei = mi + 1, 0
            else:
                ei = n - 1
        elif ei < 0:
            if mi > 0:
                mi -= 1
                ei = len(self.piece["measures"][mi]["events"]) - 1
            else:
                ei = 0
        self.select(mi, ei)

    # ------------------------------------------------------------------ edycja
    def _snapshot(self) -> None:
        self.undo_stack.append(json.dumps(self.piece, ensure_ascii=False))
        if len(self.undo_stack) > 200:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def _restore(self, data: str) -> None:
        new = json.loads(data)
        self.piece.clear()
        self.piece.update(new)
        self.relayout()
        if self.sel:
            mi = min(self.sel[0], len(self.piece["measures"]) - 1)
            self.select(mi, self.sel[1], emit=False)
            self.edited.emit(mi)

    def undo(self) -> None:
        if not self.undo_stack:
            self.message.emit(tr("Nie ma czego cofnąć."))
            return
        self.redo_stack.append(json.dumps(self.piece, ensure_ascii=False))
        self._restore(self.undo_stack.pop())
        self.message.emit(tr("Cofnięto."))

    def redo(self) -> None:
        if not self.redo_stack:
            return
        self.undo_stack.append(json.dumps(self.piece, ensure_ascii=False))
        self._restore(self.redo_stack.pop())

    def _apply(self, fn, *args, move: int = 0) -> None:
        if self.readonly or not self.sel:
            return
        mi, ei = self.sel
        before = json.dumps(self.piece, ensure_ascii=False)
        try:
            res = fn(self.piece, mi, ei, *args)
        except edit.EditError as exc:
            self.message.emit(tr(str(exc)))
            return
        except Exception as exc:  # noqa: BLE001
            self.message.emit(tr(f"Nie udało się: {exc}"))
            return
        after = json.dumps(self.piece, ensure_ascii=False)
        if after == before:
            return
        self.undo_stack.append(before)
        self.redo_stack.clear()
        edit.after_edit(self.piece, mi)
        self.relayout()
        if move > 0 and isinstance(res, int):
            ei = res
        elif move < 0:
            ei = max(0, ei - 1)
        self.select(mi, ei, emit=False)
        self.edited.emit(mi)
        meas = self.piece["measures"][mi]
        hard = [f for f in meas.get("flags", [])]
        if hard:
            self.message.emit(tr(f"Takt {measure_label(meas.get('n'))}: ") + "; ".join(map(tr, hard)))

    def apply_piece(self, fn, *args) -> bool:
        """Zmiana obejmująca więcej niż jeden takt (klucz, tonacja, forma, inna linia) – z cofaniem."""
        if self.readonly or not self.piece:
            return False
        before = json.dumps(self.piece, ensure_ascii=False)
        try:
            fn(self.piece, *args)
        except edit.EditError as exc:
            self.message.emit(tr(str(exc)))
            self.piece.clear()
            self.piece.update(json.loads(before))
            return False
        if json.dumps(self.piece, ensure_ascii=False) == before:
            return False
        self.undo_stack.append(before)
        self.redo_stack.clear()
        validate_piece(self.piece, self.piece.get("voice"), reset=True)
        self.relayout()
        mi, ei = self.sel or (0, 0)
        self.select(mi, ei, emit=False)
        self.edited.emit(self.sel[0])
        return True

    def approve(self) -> None:
        if self.readonly or not self.sel:
            return
        mi = self.sel[0]
        self._snapshot()
        edit.approve_measure(self.piece, mi)
        self.relayout()
        self.edited.emit(mi)
        meas = self.piece["measures"][mi]
        if meas.get("flags"):
            self.message.emit(tr("Takt sprawdzony, ale rytm nadal się nie zgadza: ") + "; ".join(map(tr, meas["flags"])))
        else:
            self.message.emit(tr(f"Takt {measure_label(meas.get('n'))}: sprawdzony."))

    def edit_syllable(self) -> None:
        if self.readonly or not self.sel:
            return
        mi, ei = self.sel
        ev = edit.get_ev(self.piece, mi, ei)
        if ev.is_rest:
            self.message.emit(tr("Pauza nie ma sylaby – wybierz nutę."))
            return
        dlg = SyllableDialog(self, len(self.piece.get("lyrics_extra_verses") or []),
                             lambda v: edit.get_syllable(self.piece, mi, ei, v))
        if dlg.exec():
            verse, text = dlg.values()
            self._snapshot()
            try:
                edit.set_syllable(self.piece, mi, ei, text, verse)
            except edit.EditError as exc:
                self.undo_stack.pop()
                self.message.emit(tr(str(exc)))
                return
            self.relayout()
            self.edited.emit(mi)
            self.move(1)

    # ------------------------------------------------------------------ nawigacja po flagach
    def flagged(self) -> list[int]:
        if not self.piece:
            return []
        return [i for i, m in enumerate(self.piece["measures"]) if m.get("confidence") in ("low", "medium")]

    def next_flag(self, d: int = 1) -> bool:
        fl = self.flagged()
        if not fl:
            return False
        cur = self.sel[0] if self.sel else -1
        cand = [i for i in fl if (i > cur if d > 0 else i < cur)]
        target = (cand[0] if d > 0 else cand[-1]) if cand else (fl[0] if d > 0 else fl[-1])
        self.select(target, 0)
        return True
