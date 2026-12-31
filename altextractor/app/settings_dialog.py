"""Ustawienia programu (zapisywane w folderze użytkownika jako settings.json – tylko różnice od domyślnych).

Zwykłe rzeczy są w pierwszych zakładkach, techniczne (metoda odczytu, karta graficzna, bank brzmień) w „Zaawansowane”."""
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSpinBox, QTabWidget,
                               QVBoxLayout, QWidget)

from ..core.i18n import LANGUAGES, tr
from ..core.paths import default_settings, tools_dir, user_dir
from ..omr.engine_setup import can_install
from .engine_dialog import engine_missing, offer_engine
from .sounds import sound_combo
from .widgets.choice_hint import with_hint


def _combo(items: dict, value) -> QComboBox:
    c = QComboBox()
    for k, v in items.items():
        c.addItem(v, k)
    i = c.findData(value)
    c.setCurrentIndex(max(0, i))
    return c


def _spin(lo: int, hi: int, value: int, prefix: str = "", suffix: str = "") -> QSpinBox:
    s = QSpinBox()
    s.setRange(lo, hi)
    s.setPrefix(prefix)
    s.setSuffix(suffix)
    s.setValue(value)
    return s


def _note(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setProperty("muted", True)
    lab.setWordWrap(True)
    return lab


# tego zdania (dosłownie, w oknie programu) wymaga autor homr: LICENSE_EXCEPTION.md
HOMR_CREDIT = "Uses homr (https://github.com/liebharc/homr), licensed under AGPL-3.0"


class SettingsDialog(QDialog):
    def __init__(self, settings: dict, parent=None, extra_tabs: list | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr("Ustawienia"))
        self.setMinimumWidth(640)
        self.s = dict(settings)
        tabs = QTabWidget()

        def page(title: str) -> QFormLayout:
            w = QWidget()
            tabs.addTab(w, title)
            f = QFormLayout(w)
            f.setContentsMargins(16, 16, 16, 16)
            f.setVerticalSpacing(12)
            return f

        # --- ogólne
        f = page(tr("Ogólne"))
        self.lang = _combo({"auto": tr("jak w systemie Windows"), **LANGUAGES}, self.s.get("language", "auto"))
        self.theme = _combo({"dark": tr("ciemny"), "light": tr("jasny")}, self.s.get("theme", "dark"))
        self.root = QLineEdit(self.s.get("output_root", ""))
        self.root.setPlaceholderText(str(user_dir()))
        b = QPushButton(tr("Zmień…"))
        b.clicked.connect(self._pick_root)
        row = QHBoxLayout()
        row.addWidget(self.root)
        row.addWidget(b)
        self.mxl = QCheckBox(tr("Zapisuj też plik dla programów do nut, np. MuseScore (MusicXML)"))
        self.mxl.setChecked(bool(self.s.get("export_musicxml", True)))
        self.film = QCheckBox(tr("Rób też filmy na telefon (nuty i nagranie w jednym pliku)"))
        self.film.setChecked(bool(self.s.get("phone_film", True)))
        f.addRow("Język / Language:", self.lang)
        f.addRow(tr("Wygląd:"), self.theme)
        f.addRow(tr("Folder na utwory:"), row)
        f.addRow("", self.film)
        f.addRow("", self.mxl)

        # --- nagrania i nuty
        f = page(tr("Nagrania i nuty"))
        self.sound = sound_combo(self.s.get("voice_sound"))
        self.slow = _spin(30, 95, int(round(float(self.s.get("slow_factor", 0.7)) * 100)), suffix=tr(" % tempa"))
        self.bpm = _spin(30, 220, int(self.s.get("default_bpm", 90)), prefix="♩ = ")
        self.count_in = QCheckBox(tr("Na początku nagrania odlicz jeden takt"))
        self.count_in.setChecked(bool(self.s.get("count_in", True)))
        self.cues = QCheckBox(tr("W pauzach zagraj cicho inne głosy, żeby było wiadomo, kiedy wejść"))
        self.cues.setChecked(bool(self.s.get("cues", True)))
        self.fermata = QDoubleSpinBox()
        self.fermata.setRange(1.0, 4.0)
        self.fermata.setSingleStep(0.1)
        self.fermata.setSuffix(tr(" × dłużej"))
        self.fermata.setValue(float(self.s.get("fermata_factor", 1.8)))
        self.reverb = _spin(0, 100, int(round(float(self.s.get("reverb_level", 0.35)) * 100)), suffix=" %")
        self.divisi = _combo({"low": tr("dolny dźwięk"), "high": tr("górny dźwięk"), "both": tr("oba dźwięki")},
                             self.s.get("divisi_audio", "low"))
        self.bars = _combo({"every": tr("przy każdym takcie"), "system": tr("na początku linijki"), "5": tr("co 5 taktów")},
                           str(self.s.get("bar_numbers", "every")))
        f.addRow(tr("Zagraj mój głos jako:"), self.sound)
        f.addRow(tr("Wolne nagranie:"), self.slow)
        f.addRow(tr("Tempo, gdy nie ma go w nutach:"), self.bpm)
        f.addRow("", self.count_in)
        f.addRow("", self.cues)
        f.addRow(tr("Nuta z fermatą:"), self.fermata)
        f.addRow(tr("Pogłos:"), self.reverb)
        f.addRow(tr("Gdy głos się dzieli (divisi), zagraj:"), self.divisi)
        f.addRow(tr("Numery taktów na wydruku:"), self.bars)

        # --- czytanie zdjęć
        f = page(tr("Czytanie zdjęć"))
        self.double = QCheckBox(tr("Czytaj każde zdjęcie dwa razy i zaznacz różnice (trwa dwa razy dłużej)"))
        self.double.setChecked(bool(self.s.get("omr_double_check", False)))
        if engine_missing():
            f.addRow(_note(tr("Program nie czyta jeszcze zdjęć ani PDF. Trzeba raz pobrać dodatek z internetu.")))
            if can_install():
                get = QPushButton(tr("Pobierz dodatek do czytania zdjęć…"))
                get.clicked.connect(lambda: get.setEnabled(not offer_engine(self)))
                f.addRow(get)
        else:
            f.addRow(_note(tr("Czytanie zdjęć jest gotowe do pracy. Zdjęcia nie opuszczają Twojego komputera.")))
            f.addRow(_note(HOMR_CREDIT))
        f.addRow(self.double)
        self.learn = QCheckBox(tr("Ucz się na moich poprawkach"))
        self.learn.setChecked(bool(self.s.get("learn", True)))
        f.addRow(self.learn)
        from ..core.learning import learned_summary
        from ..core.verified import verified_pages
        n, k = learned_summary()
        f.addRow(_note(tr("Gdy drugi raz dodasz ten sam utwór, wrócą w nim poprawione takty. Gdy poprawisz takt, program poszuka "
                          "takiej samej pomyłki w innych miejscach.") + "\n"
                       + tr("Sprawdzone takty, z których program korzysta: {0} (utwory: {1}). Wszystko zostaje na tym komputerze.").format(n, k)
                       + "\n" + tr("Sprawdzone strony zostają też w folderach utworów jako wzór, na którym można wypróbować następną "
                                   "wersję programu. Takie strony: {0}.").format(verified_pages())))

        self.extra = []
        for title, widget, apply_fn in (extra_tabs or []):
            tabs.addTab(widget, title)
            self.extra.append(apply_fn)

        # --- zaawansowane
        f = page(tr("Zaawansowane"))
        from ..omr.base import ENGINES
        eng = {"auto": tr("automatycznie (zalecane)")}
        ready = {k: e.available() for k, e in ENGINES.items()}
        for k, e in ENGINES.items():
            eng[k] = tr(e.label) + ("" if ready[k] else tr(" (nie ma na tym komputerze)"))
        want = self.s.get("omr_engine", "auto")
        self.engine = _combo(eng, want if ready.get(want) else "auto")      # bez dodatku i tak czyta metoda domyślna
        for k, ok in ready.items():
            self.engine.model().item(self.engine.findData(k)).setEnabled(ok)
        engine_row = with_hint(self.engine, {
            "auto": tr("Najlepszy wybór dla każdej kartki. Program sam bierze metodę, która w naszych próbach czytała nuty na chór "
                       "najdokładniej."),
            **{k: tr(e.hint) for k, e in ENGINES.items()}})
        self.device = _combo({"auto": tr("automatycznie"), "gpu": tr("karta graficzna (CUDA)"), "cpu": tr("procesor (wolniej)")},
                             self.s.get("device", "auto"))
        self.gpu_lbl = _note("…")
        sfs = {p.name: p.name for p in sorted((tools_dir() / "soundfonts").glob("*.sf*"))} or {
            self.s.get("soundfont", ""): self.s.get("soundfont", "")}
        self.sf = _combo(sfs, self.s.get("soundfont"))
        self.cue_db = _spin(-40, 0, int(self.s.get("cue_volume_db", -15)), suffix=" dB")
        self.musescore = QLineEdit(self.s.get("musescore_path", ""))
        self.musescore.setPlaceholderText(tr("wykrywany automatycznie"))
        f.addRow(_note(tr("Tych ustawień zwykle nie trzeba ruszać.")))
        f.addRow(tr("Metoda czytania zdjęć:"), engine_row)
        f.addRow(tr("Obliczenia:"), self.device)
        f.addRow(tr("Wykryto:"), self.gpu_lbl)
        f.addRow(tr("Bank brzmień (SoundFont):"), self.sf)
        f.addRow(tr("Głośność innych głosów w pauzach:"), self.cue_db)
        f.addRow(tr("Program MuseScore:"), self.musescore)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.RestoreDefaults)
        bb.button(QDialogButtonBox.Ok).setText(tr("Zapisz"))
        bb.button(QDialogButtonBox.Cancel).setText(tr("Anuluj"))
        bb.button(QDialogButtonBox.RestoreDefaults).setText(tr("Przywróć domyślne"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        bb.button(QDialogButtonBox.RestoreDefaults).clicked.connect(self._defaults)
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addWidget(bb)
        QTimer.singleShot(50, self._detect_gpu)

    def _detect_gpu(self):
        try:
            from ..omr.base import gpu_info
            self.gpu_lbl.setText(tr(gpu_info()))
        except Exception:  # noqa: BLE001
            self.gpu_lbl.setText(tr("nie udało się sprawdzić"))

    def _pick_root(self):
        d = QFileDialog.getExistingDirectory(self, tr("Folder na utwory"), self.root.text() or "")
        if d:
            self.root.setText(d)

    def _defaults(self):
        keep = {k: self.s[k] for k in ("hybrid_mode", "voice", "language") if k in self.s}
        self.s = {**default_settings(), **keep}
        self.done(2)   # okno główne otworzy dialog ponownie z wartościami domyślnymi

    def values(self) -> dict:
        s = dict(self.s)
        s.update({
            "language": self.lang.currentData(), "theme": self.theme.currentData(),
            "output_root": self.root.text().strip(), "export_musicxml": self.mxl.isChecked(),
            "phone_film": self.film.isChecked(),
            "musescore_path": self.musescore.text().strip(),
            "omr_engine": self.engine.currentData(), "device": self.device.currentData(),
            "omr_double_check": self.double.isChecked(), "learn": self.learn.isChecked(),
            "voice_sound": self.sound.currentData(), "soundfont": self.sf.currentData(),
            "slow_factor": self.slow.value() / 100.0, "default_bpm": self.bpm.value(),
            "count_in": self.count_in.isChecked(), "cues": self.cues.isChecked(),
            "cue_volume_db": self.cue_db.value(), "fermata_factor": round(self.fermata.value(), 2),
            "reverb_level": self.reverb.value() / 100.0, "divisi_audio": self.divisi.currentData(),
            "bar_numbers": self.bars.currentData(),
        })
        for fn in self.extra:
            fn(s)
        return s
