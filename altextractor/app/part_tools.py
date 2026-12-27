"""Ręczne poprawianie partii: wybór innej linii partytury oraz zmiana klucza i tonacji (z podglądem na żywo)."""
from __future__ import annotations

import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGroupBox, QHBoxLayout,
                               QLabel, QListWidget, QListWidgetItem, QRadioButton, QScrollArea, QVBoxLayout, QWidget)

from ..core.i18n import language, tr
from ..core import edit
from ..core.model import VOICE_NAMES_PL, fifths_to_key, iter_measures, key_fifths, measure_label, parse_key
from .widgets.score_view import ScoreView

MAJOR_PL = dict(zip(range(-7, 8), "Ces Ges Des As Es B F C G D A E H Fis Cis".split()))
MINOR_PL = dict(zip(range(-7, 8), "as es b f c g d a e h fis cis gis dis ais".split()))
MAJOR_EN = dict(zip(range(-7, 8), "C♭ G♭ D♭ A♭ E♭ B♭ F C G D A E B F♯ C♯".split()))
MINOR_EN = dict(zip(range(-7, 8), "A♭ E♭ B♭ F C G D A E B F♯ C♯ G♯ D♯ A♯".split()))


def clefs() -> dict[str, str]:
    return {"treble": tr("wiolinowy (sopran, alt)"), "treble_8": tr("wiolinowy z ósemką (tenor, oktawę niżej)"),
            "bass": tr("basowy (tenor, bas)")}


def key_name(fifths: int) -> str:
    n = abs(fifths)
    signs = tr("bez znaków") if not n else f"{n} {'♯' if fifths > 0 else '♭'}"
    if language() != "pl":
        return f"{MAJOR_EN[fifths]} major / {MINOR_EN[fifths]} minor  ({signs})"
    return f"{MAJOR_PL[fifths]}-dur / {MINOR_PL[fifths]}-moll  ({signs})"


def measure_combo(piece: dict, value: int) -> QComboBox:
    """Lista taktów (numery z nut) – dane = indeks taktu."""
    c = QComboBox()
    for i, m in enumerate(piece["measures"]):
        c.addItem(tr(f"takt {measure_label(m.get('n'))}"), i)
    c.setCurrentIndex(max(0, min(value, c.count() - 1)))
    c.setMaxVisibleItems(20)
    return c


def preview_view() -> tuple[ScoreView, QScrollArea]:
    view = ScoreView()
    view.readonly = True
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setWidget(view)
    sa.setMinimumSize(560, 260)
    return view, sa


def buttons(dlg: QDialog, ok: str) -> QDialogButtonBox:
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.button(QDialogButtonBox.Ok).setText(ok)
    bb.button(QDialogButtonBox.Ok).setObjectName("primary")
    bb.button(QDialogButtonBox.Cancel).setText(tr("Anuluj"))
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    return bb


def slice_piece(piece: dict, a: int, b: int) -> dict:
    """Wycinek utworu (takty a..b) do podglądu; tonacja i metrum przeniesione na pierwszy takt."""
    ctx = list(iter_measures(piece))
    out = {k: piece[k] for k in ("title", "voice", "clef") if k in piece}
    out["form"] = {}
    out["measures"] = copy.deepcopy(piece["measures"][a:b + 1])
    if out["measures"]:
        out["measures"][0].update(key=ctx[a].key, time=ctx[a].time)
    return out


def apply_lines(piece: dict, jobs: list[tuple[int, list[dict], str | None]]) -> int:
    """Podmień takty: jobs = [(indeks pierwszego taktu, takty linii, klucz)]. Klucz utworu zmienia się tylko wtedy,
    gdy podmieniono cały utwór."""
    n = sum(edit.replace_measures(piece, start, ms) for start, ms, _clef in jobs)
    found = {c for _s, _m, c in jobs if c}
    if n >= len(piece["measures"]) and len(found) == 1:
        piece["clef"] = found.pop()
    return n


class LinesDialog(QDialog):
    """„Która linia to mój głos?” – wszystkie linie partytury z podglądem i zakresem taktów."""

    def __init__(self, piece: dict, lines: list[dict], parent=None, measure: int | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr("Wskaż linię nut swojego głosu"))
        self.resize(1080, 620)
        self.piece, self.lines = piece, lines
        n = len(piece["measures"])
        voice = tr(VOICE_NAMES_PL.get(piece.get("voice", "A"), "")).lower()
        info = QLabel(tr(f"Program gra i drukuje jako <b>{voice}</b> linię oznaczoną „obecna”. Jeśli w Twoich nutach ten głos "
                      "jest gdzie indziej (osobne solo, dwugłos, organy), kliknij właściwą linię i sprawdź podgląd."))
        info.setWordWrap(True)
        self.list = QListWidget()
        self.list.setMinimumWidth(400)
        self.list.setWordWrap(True)
        pages = sorted({x.get("page", 1) for x in lines})
        for k, x in enumerate(lines):
            text = (tr(f"Strona {x.get('page', 1)}: ") if len(pages) > 1 else "") + tr(x["name"])
            tags = [t for t in (tr(x.get("role") or ""), tr("obecna") if x.get("default") else "") if t]
            it = QListWidgetItem(text + (f"\n      {' · '.join(tags)}" if tags else ""))
            it.setData(Qt.UserRole, k)
            self.list.addItem(it)
        self.view, sa = preview_view()
        self.a, self.b = measure_combo(piece, 0), measure_combo(piece, n - 1)
        self.all_pages = QCheckBox(tr("Ta sama linia na wszystkich stronach"))
        self.all_pages.setVisible(len(pages) > 1)
        rng = QHBoxLayout()
        for w in (QLabel(tr("Zamień takty od:")), self.a, QLabel(tr("do:")), self.b, self.all_pages):
            rng.addWidget(w)
        rng.addStretch(1)
        self.warn = QLabel("")
        self.warn.setProperty("muted", True)
        self.warn.setWordWrap(True)
        mid = QHBoxLayout()
        mid.addWidget(self.list, 2)
        right = QVBoxLayout()
        right.addWidget(sa, 1)
        right.addLayout(rng)
        right.addWidget(self.warn)
        mid.addLayout(right, 3)
        self.bb = buttons(self, tr("Użyj tej linii"))
        lay = QVBoxLayout(self)
        lay.addWidget(info)
        lay.addLayout(mid, 1)
        lay.addWidget(self.bb)
        self.measure = measure
        self.list.currentRowChanged.connect(self._picked)
        self.all_pages.toggled.connect(lambda on: (self.a.setEnabled(not on), self.b.setEnabled(not on), self._update()))
        for c in (self.a, self.b):
            c.currentIndexChanged.connect(self._update)
        here = [k for k, x in enumerate(lines) if measure is None or x["start"] <= measure < x["start"] + len(x["measures"])]
        cur = next((k for k in here if lines[k].get("default")), here[0] if here else 0)
        self.list.setCurrentRow(cur)

    def line(self) -> dict | None:
        k = self.list.currentRow()
        return self.lines[k] if 0 <= k < len(self.lines) else None

    def _picked(self, _row: int) -> None:
        x = self.line()
        if not x:
            return
        last = min(x["start"] + len(x["measures"]), len(self.piece["measures"])) - 1
        a, b = (self.measure, self.measure) if self.measure is not None and x["start"] <= self.measure <= last \
            else (x["start"], last)
        for c, v in ((self.a, a), (self.b, b)):
            c.blockSignals(True)
            c.setCurrentIndex(v)
            c.blockSignals(False)
        self._update()

    def jobs(self) -> list[tuple[int, list[dict], str | None]]:
        x = self.line()
        if not x:
            return []
        if self.all_pages.isChecked():
            same = [y for y in self.lines if (y["staff"], y["position"]) == (x["staff"], x["position"])]
            return [(y["start"], y["measures"], y.get("clef")) for y in same]
        a, b = max(self.a.currentIndex(), x["start"]), self.b.currentIndex()
        ms = x["measures"][a - x["start"]:b - x["start"] + 1] if b >= a else []
        return [(a, ms, x.get("clef"))] if ms else []

    def _update(self, *_a) -> None:
        x, jobs = self.line(), self.jobs()
        self.bb.button(QDialogButtonBox.Ok).setEnabled(bool(jobs))
        if not jobs:
            self.warn.setText(tr("Ta linia nie obejmuje wybranych taktów."))
            self.view.set_piece(None)
            return
        a = min(s for s, _m, _c in jobs)
        b = min(max(s + len(m) for s, m, _c in jobs), len(self.piece["measures"])) - 1
        tmp = copy.deepcopy(self.piece)
        apply_lines(tmp, jobs)
        show = slice_piece(tmp, a, b)
        show["clef"] = x.get("clef") or show.get("clef")
        self.view.set_piece(show)
        edited = sum(1 for s, m, _c in jobs for q in self.piece["measures"][s:s + len(m)] if q.get("edited"))
        miss = ""
        if self.all_pages.isChecked():
            have, want = {y.get("page", 1) for y in self.lines if (y["staff"], y["position"]) == (x["staff"], x["position"])}, \
                {y.get("page", 1) for y in self.lines}
            if want - have:
                miss = (tr(" Na stronach ") + ", ".join(map(str, sorted(want - have))) +
                        tr(" nie ma takiej linii – zostaną bez zmian."))
        self.warn.setText(tr(f"Takty, które się zmienią: {sum(len(m) for _s, m, _c in jobs)}.") +
                          (tr(f" W {edited} z nich masz już własne poprawki – zostaną zastąpione.") if edited else "") + miss +
                          tr(" Zmianę można cofnąć (Ctrl+Z)."))


class ClefKeyDialog(QDialog):
    """Ręczna zmiana klucza i tonacji: poprawienie złego odczytu, sam zapis albo transpozycja."""

    def __init__(self, piece: dict, clef: str, parent=None, measure: int = 0):
        super().__init__(parent)
        self.setWindowTitle(tr("Klucz i tonacja"))
        self.resize(900, 720)
        self.piece, self.clef0 = piece, clef
        self.keys = [mc.key for mc in iter_measures(piece)]
        n = len(piece["measures"])

        g1 = QGroupBox(tr("Klucz"))
        self.clef = QComboBox()
        for k, v in clefs().items():
            self.clef.addItem(v, k)
        self.clef.setCurrentIndex(self.clef.findData(clef))
        self.clef_fix = QRadioButton(tr("Program źle odczytał klucz: nuty zostają na swoich liniach, zmieniają się dźwięki"))
        self.clef_note = QRadioButton(tr("Zmień tylko zapis w całym utworze: dźwięki zostają te same"))
        self.clef_fix.setChecked(True)
        grp = QButtonGroup(self)
        grp.addButton(self.clef_fix)
        grp.addButton(self.clef_note)
        v1 = QVBoxLayout(g1)
        for w in (self.clef, self.clef_fix, self.clef_note):
            v1.addWidget(w)

        g2 = QGroupBox(tr("Tonacja"))
        self.key = QComboBox()
        for f in range(-7, 8):
            self.key.addItem(key_name(f), f)
        self.key.setCurrentIndex(self.key.findData(key_fifths(self.keys[min(measure, n - 1)])))
        self.key.setMaxVisibleItems(15)
        self.key_fix = QRadioButton(tr("Program źle odczytał znaki przy kluczu: nuty bez własnego znaku przejmą nowe znaki"))
        self.key_note = QRadioButton(tr("Zmień tylko zapis: dźwięki zostają te same"))
        self.key_trans = QRadioButton(tr("Przenieś cały utwór do tej tonacji (transpozycja):"))
        self.dir = QComboBox()
        for k, v in (("nearest", tr("w najbliższą stronę")), ("up", tr("w górę")), ("down", tr("w dół"))):
            self.dir.addItem(v, k)
        self.key_fix.setChecked(True)
        grp2 = QButtonGroup(self)
        for b in (self.key_fix, self.key_note, self.key_trans):
            grp2.addButton(b)
        row = QHBoxLayout()
        row.addWidget(self.key_trans)
        row.addWidget(self.dir)
        row.addStretch(1)
        v2 = QVBoxLayout(g2)
        for w in (self.key, self.key_fix, self.key_note):
            v2.addWidget(w)
        v2.addLayout(row)

        self.a, self.b = measure_combo(piece, 0), measure_combo(piece, n - 1)
        self.rng = QWidget()
        rl = QHBoxLayout(self.rng)
        rl.setContentsMargins(0, 0, 0, 0)
        for w in (QLabel(tr("Dotyczy taktów od:")), self.a, QLabel(tr("do:")), self.b):
            rl.addWidget(w)
        rl.addStretch(1)
        self.view, sa = preview_view()
        self.info = QLabel("")
        self.info.setProperty("muted", True)
        self.info.setWordWrap(True)
        self.bb = buttons(self, tr("Zastosuj"))
        lay = QVBoxLayout(self)
        for w in (g1, g2, self.rng):
            lay.addWidget(w)
        lay.addWidget(QLabel(tr("Podgląd po zmianie:")))
        lay.addWidget(sa, 1)
        lay.addWidget(self.info)
        lay.addWidget(self.bb)
        for c in (self.clef, self.key, self.dir, self.a, self.b):
            c.currentIndexChanged.connect(self._update)
        for r in (self.clef_fix, self.key_fix, self.key_note, self.key_trans):
            r.toggled.connect(self._update)
        self._update()

    def _changes(self) -> tuple[bool, bool]:
        a, b = self.a.currentIndex(), self.b.currentIndex()
        new = self.key.currentData()
        if self.key_trans.isChecked():
            return self.clef.currentData() != self.clef0, key_fifths(self.keys[0]) != new
        return self.clef.currentData() != self.clef0, any(key_fifths(k) != new for k in self.keys[a:b + 1])

    def apply_to(self, piece: dict) -> None:
        """Funkcja dla ScoreView.apply_piece."""
        a, b = self.a.currentIndex(), self.b.currentIndex()
        if b < a:
            raise edit.EditError(tr("Zakres taktów jest odwrócony."))
        do_clef, do_key = self._changes()
        if do_clef:
            edit.change_clef(piece, self.clef.currentData(), a, b, self.clef0, self.clef_fix.isChecked())
        if do_key:
            mode = parse_key(self.keys[0 if self.key_trans.isChecked() else a])[1]
            key = fifths_to_key(self.key.currentData(), mode)
            if self.key_trans.isChecked():
                edit.transpose(piece, key, self.dir.currentData())
            else:
                edit.change_key(piece, key, a, b, self.key_fix.isChecked())

    def _update(self, *_a) -> None:
        self.dir.setEnabled(self.key_trans.isChecked())
        do_clef, do_key = self._changes()
        tmp = copy.deepcopy(self.piece)
        ok, msg = do_clef or do_key, tr("Wybierz inny klucz albo inną tonację.")
        try:
            self.apply_to(tmp)
            if ok:
                msg = tr("Zmianę można cofnąć (Ctrl+Z).")
        except edit.EditError as exc:
            ok, msg = False, tr(str(exc))
        a, b = self.a.currentIndex(), self.b.currentIndex()
        if (do_key and self.key_trans.isChecked()) or (do_clef and self.clef_note.isChecked()):
            a, b = 0, len(self.piece["measures"]) - 1
        show = slice_piece(tmp, a, max(a, b))
        if do_clef:
            show["clef"] = self.clef.currentData()
        self.view.set_piece(show)
        self.info.setText(msg)
        self.bb.button(QDialogButtonBox.Ok).setEnabled(ok)
