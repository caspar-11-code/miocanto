"""Okno główne: 3 kroki (Wrzuć → Sprawdź → Generuj) + historia, kolejka, ustawienia."""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QMimeData, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
                               QScrollArea, QSpinBox, QSplitter, QStackedWidget, QTableWidget, QTableWidgetItem,
                               QToolButton, QVBoxLayout, QWidget)

from ..appinfo import APP_NAME, VERSION
from ..core.edit import paste_lyrics
from ..core.i18n import LANGUAGES, language, set_language, system_language, tr
from ..core.importer import classify, guess_title, import_project
from ..core.model import VOICE_NAMES_PL, load_piece, measure_label
from ..core.paths import CONFIG_DIR, load_settings, logs_dir, save_settings, state_dir, user_dir
from ..core.project import (Project, create_project, history_forget, history_load, load_project,
                            project_folder_for)
from ..core.validate import summary, validate_piece
from ..core.verified import keep_verified
from . import theme
from .engine_dialog import offer_engine
from .qt_language import install_qt_translation
from .session import Session
from .sounds import set_sound, sound_combo
from .widgets.compare_view import ComparePanel
from .widgets.dropzone import DropZone, InputFile, dropped_paths
from .widgets.note_toolbar import NoteToolbar
from .widgets.player import PlayerBar
from .widgets.score_view import ScoreView
from .widgets.voice_picker import VoicePicker, voices
from .worker import Runner, Task

log = logging.getLogger("altextractor")


def key_help() -> list[tuple[str, str]]:
    """Skróty klawiszowe w nutach: (klawisze, działanie)."""
    return [("← →", tr("poprzednia, następna nuta")), ("↑ ↓", tr("wyżej, niżej o jeden dźwięk (z Ctrl: o oktawę)")),
            ("#  b", tr("wyżej, niżej o półton")), ("1 2 3 4 5 6", tr("cała nuta, półnuta, ćwierćnuta, ósemka, szesnastka, trzydziestodwójka")),
            (".", tr("kropka przy nucie")), ("P  N", tr("pauza, nuta")), ("T", tr("łuk do następnej nuty")),
            ("L", tr("łuk nad kilkoma nutami: każde L wydłuża go o nutę (Shift+L usuwa)")),
            ("G  D", tr("z dwóch dźwięków zostaw górny, dolny")), ("Insert  Delete", tr("dodaj nutę, usuń nutę")),
            ("F2", tr("słowa pod nutą")), ("Ctrl+Enter", tr("ten takt jest dobry")), ("F3", tr("następny takt do sprawdzenia")),
            (tr("Spacja"), tr("posłuchaj, zatrzymaj")), ("Ctrl+Z  Ctrl+Y", tr("cofnij, ponów"))]


def open_path(p: str | Path) -> None:
    os.startfile(str(p))  # noqa: S606 – otwarcie pliku/folderu użytkownika w Eksploratorze


def reveal(p: str | Path) -> None:
    p = Path(p)
    if p.is_file():
        subprocess.Popen(["explorer", "/select,", str(p)])
    else:
        open_path(p)


def style(w: QWidget, name: str) -> None:
    """Zmień wygląd elementu (nazwa z arkusza stylów) w trakcie działania."""
    w.setObjectName(name)
    w.style().unpolish(w)
    w.style().polish(w)


def card() -> QFrame:
    f = QFrame()
    f.setObjectName("card")
    return f


def h1(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("h1")
    return lab


def muted(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setProperty("muted", True)
    lab.setWordWrap(True)
    return lab


def _forget(item: dict) -> None:
    """Obrócone i przycięte kopie zdjęć, zrobione tylko na potrzeby listy utworów. Oryginały zostają, gdzie były."""
    tmp = Path(item.get("tmp") or "")
    if item.get("tmp") and tmp.parent == state_dir() / "lista":
        shutil.rmtree(tmp, ignore_errors=True)


def _interrupted(item: dict) -> Project | None:
    """Utwór z listy, przy którym program został nagle wyłączony: dokończ go, zamiast zakładać drugi folder."""
    try:
        proj = load_project(item["folder"])
        return proj if proj.status in ("nowy", "odczytany") else None
    except (KeyError, OSError, ValueError):
        return None


class LyricsDialog(QDialog):
    def __init__(self, parent, verses: int):
        super().__init__(parent)
        self.setWindowTitle(tr("Wklej tekst"))
        self.resize(560, 360)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText(tr("Ho-di-e Chri-stus na-tus est, …\n\nSylaby rozdziel łącznikiem (-), słowa spacją, "
                                     "przedłużenie sylaby na kolejną nutę: _"))
        self.verse = QComboBox()
        for v in range(1, verses + 3):
            self.verse.addItem(tr(f"Zwrotka {v}"), v)
        self.from_sel = QComboBox()
        self.from_sel.addItem(tr("od początku utworu"), False)
        self.from_sel.addItem(tr("od zaznaczonej nuty"), True)
        f = QFormLayout()
        f.addRow(tr("Zwrotka:"), self.verse)
        f.addRow(tr("Przypisz:"), self.from_sel)
        lay = QVBoxLayout(self)
        lay.addWidget(muted(tr("Tekst zostanie rozdzielony na sylaby i przypisany kolejnym nutom (pauzy i nuty "
                            "przedłużone łukiem są pomijane).")))
        lay.addWidget(self.text, 1)
        lay.addLayout(f)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(tr("Przypisz"))
        bb.button(QDialogButtonBox.Cancel).setText(tr("Anuluj"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


class MainWindow(QMainWindow):
    def __init__(self, files: list[str] | None = None):
        super().__init__()
        self.settings = load_settings()
        self.project: Project | None = None
        self.piece: dict | None = None
        self.queue: list[dict] = []
        self._report: dict | None = None          # ostatnio zapisane pliki (krok 3)
        self.runner = Runner(self)
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(600)
        self._save_timer.timeout.connect(self._autosave)
        self.session: Session | None = None        # pamięć na wypadek nagłego wyłączenia (start_session)
        self._doing = ""                           # "odczyt" albo "lista": co wznowić, gdy praca zostanie przerwana
        self._ending = False                       # Windows właśnie się zamyka
        self._state_timer = QTimer(self)
        self._state_timer.setSingleShot(True)
        self._state_timer.setInterval(400)
        self._state_timer.timeout.connect(self._save_state)
        self.setWindowTitle(f"{APP_NAME} – " + tr("Twoja partia, Twoje tempo"))
        self.setWindowIcon(theme.app_icon())
        self.setAcceptDrops(True)
        self.resize(1400, 900)
        self._build()
        self.go(0)
        if files:
            QTimer.singleShot(100, lambda: self.open_files(files))

    # ================================================================== budowa
    def _build(self) -> None:
        root = QWidget()
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self._sidebar())
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(18, 14, 18, 10)
        self.stack = QStackedWidget()
        self.page_drop = self._page_drop()
        self.page_check = self._page_check()
        self.page_gen = self._page_gen()
        self.page_hist = self._page_history()
        self.page_queue = self._page_queue()
        for p in (self.page_drop, self.page_check, self.page_gen, self.page_hist, self.page_queue):
            p.setObjectName("page")
            self.stack.addWidget(p)
        rl.addWidget(self.stack, 1)
        rl.addWidget(self._busy_bar())
        lay.addWidget(right, 1)
        self.setCentralWidget(root)
        self.statusBar().showMessage(tr("Gotowy"))
        QShortcut(QKeySequence("F3"), self, activated=lambda: self.next_flag(1))
        QShortcut(QKeySequence("Shift+F3"), self, activated=lambda: self.next_flag(-1))
        QShortcut(QKeySequence("Ctrl+O"), self, activated=lambda: (self.go(0), self.drop.choose()))
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self._autosave)

    def _sidebar(self) -> QWidget:
        sb = QWidget()
        sb.setObjectName("sidebar")
        sb.setFixedWidth(230)
        v = QVBoxLayout(sb)
        v.setContentsMargins(12, 16, 12, 12)
        logo = QLabel()
        logo.setPixmap(theme.app_icon().pixmap(44, 44))
        title = QLabel(APP_NAME)
        title.setObjectName("brand")
        hl = QHBoxLayout()
        hl.setSpacing(10)
        hl.addWidget(logo)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(title)
        ver = QLabel(VERSION.replace("-", " "))
        ver.setObjectName("version")
        names.addWidget(ver)
        hl.addLayout(names, 1)
        v.addLayout(hl)
        v.addSpacing(18)
        self.step_group = QButtonGroup(self)
        self.step_btns = []
        for k, text in enumerate([tr("①  Dodaj nuty"), tr("②  Sprawdź"), tr("③  Nagrania i nuty"), tr("♫  Moje utwory"), tr("☰  Kilka utworów naraz")]):
            b = QPushButton(text)
            b.setObjectName("step")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=k: self.go(k))
            self.step_group.addButton(b, k)
            self.step_btns.append(b)
            v.addWidget(b)
            if k == 2:
                line = QFrame()
                line.setFrameShape(QFrame.HLine)
                line.setStyleSheet("color: #444")
                v.addSpacing(6)
                v.addWidget(line)
                v.addSpacing(6)
        v.addStretch(1)
        for text, fn in ((tr("⚙  Ustawienia"), self.open_settings), (tr("?  Pomoc"), self.show_help),
                         (tr("⚑  Zgłoś problem"), self.report_problem)):
            b = QPushButton(text)
            b.setObjectName("step")
            b.clicked.connect(fn)
            v.addWidget(b)
        row = QHBoxLayout()
        row.setSpacing(0)
        self.lang_btns = {}
        for code, name in LANGUAGES.items():
            b = QPushButton(name)
            b.setObjectName("lang")
            b.setCheckable(True)
            b.setChecked(code == language())
            b.setToolTip("Język programu / Program language")
            b.clicked.connect(lambda _=False, c=code: self.switch_language(c))
            self.lang_btns[code] = b
            row.addWidget(b)
        v.addSpacing(8)
        v.addLayout(row)
        return sb

    def _busy_bar(self) -> QWidget:
        w = QFrame()
        w.setObjectName("card")
        h = QHBoxLayout(w)
        h.setContentsMargins(12, 8, 12, 8)
        self.busy_label = QLabel("")
        self.busy_progress = QProgressBar()
        self.busy_progress.setRange(0, 100)
        self.busy_cancel = QPushButton(tr("Anuluj"))
        self.busy_cancel.clicked.connect(self.cancel_task)
        h.addWidget(self.busy_label, 2)
        h.addWidget(self.busy_progress, 3)
        h.addWidget(self.busy_cancel)
        w.hide()
        self.busy_frame = w
        return w

    # ------------------------------------------------------------------ krok 1
    def _page_drop(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.addWidget(h1(tr("Dodaj nuty")))
        v.addWidget(muted(tr("Zrób telefonem zdjęcie każdej strony albo wybierz plik PDF. Strony jednego utworu dodaj razem, po kolei.")))
        self.drop = DropZone()
        self.drop.filesChanged.connect(self._files_changed)
        self.drop.exampleRequested.connect(self.add_example)
        v.addWidget(self.drop, 1)
        self.form = card()
        fl = QVBoxLayout(self.form)
        fl.setContentsMargins(16, 12, 16, 12)
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText(tr("np. Hodie Christus natus est"))
        self.title_edit.textChanged.connect(self._update_folder_label)
        self.voice_pick = VoicePicker(self.settings.get("voice", "A"))
        self.title_edit.textChanged.connect(self._remember)
        self.voice_pick.changed.connect(self._remember)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Tytuł:")))
        row.addWidget(self.title_edit, 1)
        row.addSpacing(16)
        row.addWidget(QLabel(tr("Twój głos:")))
        row.addWidget(self.voice_pick)
        fl.addLayout(row)

        self.opts_btn = QPushButton(tr("Więcej opcji"))
        self.opts_btn.setObjectName("link")
        self.opts_btn.setCheckable(True)
        fl.addWidget(self.opts_btn, 0, Qt.AlignLeft)
        self.opts = QWidget()
        g = QGridLayout(self.opts)
        g.setContentsMargins(0, 0, 0, 0)
        self.folder_label = muted("")
        self.folder_btn = QPushButton(tr("Zmień…"))
        self.folder_btn.clicked.connect(self._pick_folder)
        self.custom_folder: str | None = None
        self.queue_add_btn = QPushButton(tr("Dodaj do listy"))
        self.queue_add_btn.clicked.connect(self.queue_add_current)
        g.addWidget(QLabel(tr("Folder:")), 2, 0)
        g.addWidget(self.folder_label, 2, 1)
        g.addWidget(self.folder_btn, 2, 2)
        g.addWidget(QLabel(tr("Kilka utworów:")), 3, 0)
        g.addWidget(muted(tr("Odłóż ten utwór na listę i dodaj następny. Program przygotuje potem wszystkie po kolei.")), 3, 1)
        g.addWidget(self.queue_add_btn, 3, 2)
        g.setColumnStretch(1, 1)
        self.opts.hide()
        self.opts_btn.toggled.connect(self.opts.setVisible)
        fl.addWidget(self.opts)
        v.addWidget(self.form)
        bar = QHBoxLayout()
        self.read_btn = QPushButton(tr("Odczytaj nuty  →"))
        self.read_btn.setObjectName("primary")
        self.read_btn.clicked.connect(self.start_import)
        bar.addStretch(1)
        bar.addWidget(self.read_btn)
        v.addLayout(bar)
        self._files_changed()
        return page

    def add_example(self) -> None:
        """Kolęda dołączona do programu: pierwszy utwór bez szukania nut."""
        name = {"pl": "Cicha noc", "en": "Silent Night"}[language()]
        self.drop.clear()
        self.drop.add_files([str(CONFIG_DIR / "przyklad" / f"{name}.jpg")])
        self.title_edit.setText(name)

    def _files_changed(self) -> None:
        has = bool(self.drop.files)
        self.form.setVisible(has)
        self.read_btn.setVisible(has)
        self.read_btn.setEnabled(has)
        if has and not self.title_edit.text().strip():
            self.title_edit.setText(guess_title(self.drop.paths()))
        self._update_folder_label()
        self._remember()

    def _update_folder_label(self) -> None:
        if self.custom_folder:
            self.folder_label.setText(self.custom_folder)
            return
        t = self.title_edit.text().strip() or tr("Tytuł")
        self.folder_label.setText(str(project_folder_for(t, self.settings)))

    def _pick_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, tr("Folder na pliki utworu"), str(user_dir()))
        if d:
            self.custom_folder = d
            self._update_folder_label()
            self._remember()

    # ------------------------------------------------------------------ krok 2
    def _page_check(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        top = QHBoxLayout()
        self.check_title = h1(tr("Sprawdź"))
        top.addWidget(self.check_title, 1)
        self.undo_btn = QPushButton(tr("↶ Cofnij"))
        self.undo_btn.clicked.connect(lambda: self.score.undo())
        self.more_btn = QToolButton()
        self.more_btn.setText(tr("Więcej ▾"))
        self.more_btn.setPopupMode(QToolButton.InstantPopup)
        self.more_menu = QMenu(self)
        self.more_menu.aboutToShow.connect(self._fill_more_menu)
        self.more_btn.setMenu(self.more_menu)
        self.part_btn = QToolButton()
        self.part_btn.setText(tr("Głos, klucz i słowa ▾"))
        self.part_btn.setToolTip(tr("Program wziął nie ten głos? Zły klucz albo tonacja? Tutaj to poprawisz."))
        self.part_btn.setPopupMode(QToolButton.InstantPopup)
        self.part_menu = QMenu(self)
        self.part_menu.aboutToShow.connect(self._fill_part_menu)
        self.part_btn.setMenu(self.part_menu)
        for b in (self.undo_btn, self.part_btn):
            top.addWidget(b)
        top.addWidget(self.more_btn)
        v.addLayout(top)
        self.check_summary = muted("")
        v.addWidget(self.check_summary)
        self.banner_box = QFrame()
        self.banner_box.setObjectName("banner")
        bl = QHBoxLayout(self.banner_box)
        bl.setContentsMargins(14, 8, 10, 8)
        self.banner = QLabel("")
        self.banner.setWordWrap(True)
        self.banner.setTextFormat(Qt.RichText)
        self.banner.linkActivated.connect(self._banner_link)
        bl.addWidget(self.banner, 1)
        self.prev_flag_btn = QPushButton("◀")
        self.prev_flag_btn.setToolTip(tr("Poprzedni takt do sprawdzenia (Shift+F3)"))
        self.prev_flag_btn.clicked.connect(lambda: self.next_flag(-1))
        self.next_flag_btn = QPushButton(tr("Następny takt ▶"))
        self.next_flag_btn.setToolTip(tr("Następny takt do sprawdzenia (F3)"))
        self.next_flag_btn.clicked.connect(lambda: self.next_flag(1))
        self.ok_btn = QPushButton(tr("✔ Ten takt jest dobry"))
        self.ok_btn.setToolTip(tr("Zaznaczony takt zgadza się z nutami (Ctrl+Enter)"))
        self.ok_btn.clicked.connect(self.approve_and_next)
        for b in (self.prev_flag_btn, self.next_flag_btn, self.ok_btn):
            bl.addWidget(b)
        v.addWidget(self.banner_box)
        self.learn_bar = QFrame()                       # czego program nauczył się z poprawek
        self.learn_bar.setObjectName("banner")
        ll = QHBoxLayout(self.learn_bar)
        ll.setContentsMargins(14, 8, 10, 8)
        self.learn_text = QLabel("")
        self.learn_text.setWordWrap(True)
        ll.addWidget(self.learn_text, 1)
        self.learn_yes = QPushButton(tr("Popraw tak samo"))
        self.learn_yes.clicked.connect(self._fix_same)
        self.learn_no = QPushButton("")
        self.learn_no.clicked.connect(self.learn_bar.hide)
        ll.addWidget(self.learn_yes)
        ll.addWidget(self.learn_no)
        self.learn_bar.hide()
        self._just_edited: int | None = None
        self._same: tuple[int, list[int]] | None = None
        v.addWidget(self.learn_bar)
        split = QSplitter(Qt.Horizontal)
        self.compare = ComparePanel()
        self.compare.measureClicked.connect(lambda mi: self.score.select(mi, 0))
        split.addWidget(self.compare)
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(10, 0, 0, 0)
        self.measure_info = muted(tr("Kliknij nutę, którą chcesz poprawić."))
        rv.addWidget(self.measure_info)
        self.score = ScoreView()
        self.score.selectionChanged.connect(self._selected)
        self.score.edited.connect(self._edited)
        self.score.message.connect(lambda m: self.statusBar().showMessage(m, 8000))
        self.score.linesRequested.connect(lambda mi: self.choose_line(mi))
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setWidget(self.score)
        rv.addWidget(sa, 1)
        self.notes = NoteToolbar(self.score)
        self.notes.keysRequested.connect(self.show_keys)
        rv.addWidget(self.notes)
        split.addWidget(right)
        split.setStretchFactor(0, 2)
        split.setStretchFactor(1, 3)
        split.setSizes([520, 820])
        v.addWidget(split, 1)
        self.player = PlayerBar()
        self.player.cursorMoved.connect(lambda mi, ei: self.score.set_cursor(None if mi < 0 else mi, ei))
        self.player.message.connect(lambda m: self.statusBar().showMessage(m, 8000))
        self.player.soundChanged.connect(self._set_sound)
        QShortcut(QKeySequence("Space"), page, activated=self.player.toggle)
        bottom = QHBoxLayout()
        bottom.addWidget(self.player, 1)
        self.to_gen_btn = QPushButton(tr("Dalej: nagrania i nuty  →"))
        self.to_gen_btn.setObjectName("primary")
        self.to_gen_btn.clicked.connect(lambda: self.go(2))
        bottom.addWidget(self.to_gen_btn)
        v.addLayout(bottom)
        return page

    # ------------------------------------------------------------------ krok 3
    def _page_gen(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.addWidget(h1(tr("Nagrania i nuty")))
        self.gen_info = muted("")
        v.addWidget(self.gen_info)
        self.gen_warn = QLabel("")
        self.gen_warn.setObjectName("banner")
        self.gen_warn.setWordWrap(True)
        v.addWidget(self.gen_warn)
        form = card()
        g = QGridLayout(form)
        g.setContentsMargins(16, 14, 16, 14)
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(10)
        self.gen_sound = sound_combo(self.settings.get("voice_sound"))
        self.gen_sound.currentIndexChanged.connect(lambda _i: self._set_sound(self.gen_sound.currentData()))
        self.gen_tempo = QSpinBox()
        self.gen_tempo.setRange(20, 260)
        self.gen_tempo.setKeyboardTracking(False)
        self.gen_tempo.valueChanged.connect(self._tempo_changed)
        self._tempo_quarters = 1.0
        self.gen_tempo_hint = muted(tr("Program nie znalazł tempa w nutach. Jeśli jest na kartce, wpisz je tutaj."))
        self.gen_slow = QSpinBox()
        self.gen_slow.setRange(30, 95)
        self.gen_slow.setSuffix(tr(" % tempa"))
        self.gen_slow.setKeyboardTracking(False)
        self.gen_slow.valueChanged.connect(self._slow_changed)
        for r, (name, w) in enumerate(((tr("Zagraj mój głos jako:"), self.gen_sound), (tr("Tempo:"), self.gen_tempo),
                                       (tr("Wolne nagranie:"), self.gen_slow))):
            w.setMinimumWidth(150)
            g.addWidget(QLabel(name), r, 0)
            g.addWidget(w, r, 1)
        g.addWidget(self.gen_tempo_hint, 1, 2)
        g.setColumnStretch(2, 1)
        v.addWidget(form)
        row = QHBoxLayout()
        self.gen_btn = QPushButton(tr("Przygotuj nagrania i nuty"))
        self.gen_btn.setObjectName("primary")
        self.gen_btn.clicked.connect(self.start_generate)
        row.addWidget(self.gen_btn)
        row.addStretch(1)
        v.addLayout(row)
        self.gen_results = card()
        self.gen_results_lay = QVBoxLayout(self.gen_results)
        self.gen_results.hide()
        v.addWidget(self.gen_results)
        v.addStretch(1)
        nb = QHBoxLayout()
        self.new_btn = QPushButton(tr("Następny utwór"))
        self.new_btn.clicked.connect(self.new_piece)
        back = QPushButton(tr("← Wróć do sprawdzania"))
        back.clicked.connect(lambda: self.go(1))
        nb.addWidget(back)
        nb.addStretch(1)
        nb.addWidget(self.new_btn)
        v.addLayout(nb)
        return page

    # ------------------------------------------------------------------ historia
    def _page_history(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.addWidget(h1(tr("Moje utwory")))
        v.addWidget(muted(tr("Kliknij utwór dwa razy, żeby do niego wrócić. Wszystkie poprawki są zapisane.")))
        self.hist = QTableWidget(0, 4)
        self.hist.setHorizontalHeaderLabels([tr("Tytuł"), tr("Głos"), tr("Stan"), tr("Ostatnia zmiana")])
        self.hist.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for c in (1, 2, 3):
            self.hist.setColumnWidth(c, 160)
        self.hist.setSelectionBehavior(QTableWidget.SelectRows)
        self.hist.setEditTriggers(QTableWidget.NoEditTriggers)
        self.hist.verticalHeader().hide()
        self.hist.doubleClicked.connect(self._hist_open)
        v.addWidget(self.hist, 1)
        row = QHBoxLayout()
        for text, fn in ((tr("Otwórz"), self._hist_open), (tr("Pokaż pliki"), self._hist_folder),
                         (tr("Usuń z listy (pliki zostają)"), self._hist_forget), (tr("Otwórz z innego folderu…"), self._open_project_dir)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        return page

    def _refresh_history(self) -> None:
        items = history_load()
        self.hist.setRowCount(len(items))
        status_pl = {"nowy": tr("nowy"), "odczytany": tr("do sprawdzenia"), "wygenerowany": tr("gotowy")}
        for r, it in enumerate(items):
            vals = [it.get("title", ""), tr(VOICE_NAMES_PL.get(it.get("voice", "A"), "")),
                    status_pl.get(it.get("status", ""), it.get("status", "")),
                    (it.get("modified") or "").replace("T", " ")[:16]]
            for c, val in enumerate(vals):
                cell = QTableWidgetItem(val)
                cell.setData(Qt.UserRole, it.get("folder"))
                cell.setToolTip(it.get("folder", ""))
                self.hist.setItem(r, c, cell)

    def _hist_folder_sel(self) -> str | None:
        r = self.hist.currentRow()
        if r < 0:
            return None
        return self.hist.item(r, 0).data(Qt.UserRole)

    def _hist_open(self, *a) -> None:
        f = self._hist_folder_sel()
        if f:
            self.open_project(f)

    def _hist_folder(self) -> None:
        f = self._hist_folder_sel()
        if f and Path(f).exists():
            open_path(f)

    def _hist_forget(self) -> None:
        f = self._hist_folder_sel()
        if f:
            history_forget(f)
            self._refresh_history()

    def _open_project_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, tr("Folder utworu"), str(user_dir()))
        if d:
            self.open_project(d)

    # ------------------------------------------------------------------ kolejka
    def _page_queue(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.addWidget(h1(tr("Kilka utworów naraz")))
        v.addWidget(muted(tr("Masz dużo nut? W kroku „Dodaj nuty” otwórz „Więcej opcji” i kliknij „Dodaj do listy”. Gdy lista "
                          "jest gotowa, program odczyta wszystkie utwory po kolei i przygotuje nagrania. Potem otwórz każdy "
                          "i sprawdź takty z wątpliwościami.")))
        self.qtable = QTableWidget(0, 4)
        self.qtable.setHorizontalHeaderLabels([tr("Tytuł"), tr("Głos"), tr("Pliki"), tr("Stan")])
        self.qtable.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.qtable.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.qtable.setSelectionBehavior(QTableWidget.SelectRows)
        self.qtable.setEditTriggers(QTableWidget.NoEditTriggers)
        self.qtable.verticalHeader().hide()
        self.qtable.doubleClicked.connect(self._queue_open)
        v.addWidget(self.qtable, 1)
        row = QHBoxLayout()
        self.queue_run_btn = QPushButton(tr("Przygotuj wszystkie"))
        self.queue_run_btn.setObjectName("primary")
        self.queue_run_btn.clicked.connect(self.queue_run)
        for text, fn in ((tr("Otwórz"), self._queue_open), (tr("Usuń z listy"), self._queue_remove)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(self.queue_run_btn)
        v.addLayout(row)
        return page

    def _refresh_queue(self) -> None:
        self.qtable.setRowCount(len(self.queue))
        for r, it in enumerate(self.queue):
            vals = [it["title"], tr(VOICE_NAMES_PL.get(it["voice"], "")), f"{len(it['files'])}",
                    tr(it.get("status", "czeka"))]
            for c, val in enumerate(vals):
                self.qtable.setItem(r, c, QTableWidgetItem(val))
        self._remember()

    def queue_add_current(self) -> None:
        if not self.drop.files:
            return
        title = self.title_edit.text().strip() or guess_title(self.drop.paths()) or tr(f"Utwór {len(self.queue) + 1}")
        lists = state_dir() / "lista"            # nie w plikach tymczasowych: Windows sprząta je przy włączaniu
        lists.mkdir(exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix="utwor_", dir=lists))
        self.queue.append({"title": title, "voice": self.voice_pick.value(),
                           "files": self.drop.export_for_project(tmp), "status": "czeka", "tmp": str(tmp)})
        self.drop.clear()
        self.title_edit.clear()
        self._refresh_queue()
        self.statusBar().showMessage(tr(f"Na liście: {title} (razem utworów: {len(self.queue)})"), 6000)

    def _queue_remove(self) -> None:
        r = self.qtable.currentRow()
        if 0 <= r < len(self.queue) and not (self.runner.busy() and self.queue[r].get("status") == "w toku"):
            _forget(self.queue.pop(r))
            self._refresh_queue()

    def _queue_open(self, *a) -> None:
        r = self.qtable.currentRow()
        if 0 <= r < len(self.queue) and self.queue[r].get("folder"):
            self.open_project(self.queue[r]["folder"])

    def queue_run(self) -> None:
        pending = [it for it in self.queue if it.get("status") in ("czeka", None) or it["status"].startswith("błąd")]
        if not pending:
            QMessageBox.information(self, tr("Kilka utworów naraz"), tr("Lista jest pusta. Dodaj utwory w kroku „Dodaj nuty”."))
            return
        settings = dict(self.settings)
        queue = self.queue

        def work(progress=None, cancelled=None):
            from ..render.generate import generate_outputs
            for k, it in enumerate(queue):
                if it.get("status") not in ("czeka", None) and not it["status"].startswith("błąd"):
                    continue
                if cancelled():
                    break
                it["status"] = "w toku"
                progress(int(100 * k / len(queue)), tr(f"Utwór {k + 1} z {len(queue)}: {it['title']}"))
                try:
                    proj = _interrupted(it)
                    if proj is None:
                        proj = create_project(it["title"], it["voice"], it["files"], settings)
                        it["folder"] = str(proj.dir)
                    if proj.has_piece() and not proj.unfinished():
                        piece, quality = proj.load_piece(), proj.quality
                    else:
                        res = import_project(proj, settings, cancelled=cancelled, resume=proj.unfinished())
                        piece, quality = res.piece, res.quality
                    rep = generate_outputs(piece, proj.dir, proj.settings_for(settings), cancelled=cancelled)
                    proj.outputs = [Path(p).name for p in rep["files"].values() if p]
                    proj.status = "wygenerowany"
                    if settings.get("learn", True):
                        keep_verified(proj)
                    proj.save()
                    s = summary(piece)
                    todo = s["low"] + s["medium"]
                    it["status"] = "gotowe" + (f" – {todo} taktów do sprawdzenia" if todo else "") + (
                        " – trudny zapis, spróbuj odczytu przez asystenta AI" if quality.get("suggest_hybrid") else "")
                except Exception as exc:  # noqa: BLE001
                    log.exception("kolejka")
                    it["status"] = f"błąd: {exc}"
            return True

        if self._run(Task(work), tr("Kilka utworów naraz"), lambda _r: (self._refresh_queue(), self.statusBar().showMessage(
                tr("Wszystkie utwory z listy są gotowe."), 8000)), on_progress_extra=lambda *_: self._refresh_queue()):
            self._now_doing("lista")

    # ================================================================== nawigacja
    def go(self, k: int) -> None:
        if k in (1, 2) and not self.piece:
            if k == 1 or not self.piece:
                self.statusBar().showMessage(tr("Najpierw dodaj nuty i kliknij „Odczytaj nuty”."), 5000)
                k = 0
        self.stack.setCurrentIndex(k)
        self.step_btns[k].setChecked(True)
        if k == 2:
            self._prepare_gen()
        elif k == 3:
            self._refresh_history()
        elif k == 4:
            self._refresh_queue()
        if k != 1:
            self.player.stop()
        self._remember()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.open_files(dropped_paths(self, e.mimeData()))

    def open_files(self, files: list[str]) -> None:
        """Pliki z wiersza poleceń / upuszczone na okno lub ikonę."""
        files = [f for f in files if f]
        if len(files) == 1 and Path(files[0]).is_dir() and (Path(files[0]) / "projekt" / "projekt.json").exists():
            self.open_project(files[0])
            return
        if not files:
            return
        self.go(0)
        self.drop.add_files(files)              # o plikach nie do otwarcia mówi strefa upuszczania

    # ================================================================== zadania
    def _run(self, task: Task, label: str, on_done, on_fail=None, on_progress_extra=None) -> bool:
        if self.runner.busy():
            QMessageBox.information(self, tr("Chwileczkę"), tr("Program jeszcze pracuje. Poczekaj chwilę albo kliknij „Anuluj”."))
            return False
        self.busy_label.setText(label + "…")
        self.busy_progress.setValue(0)
        self.busy_frame.show()
        self.read_btn.setEnabled(False)
        self.gen_btn.setEnabled(False)
        QApplication.setOverrideCursor(Qt.BusyCursor)

        def prog(p, t):
            self.busy_progress.setValue(max(0, min(100, p)))
            if t:
                self.busy_label.setText(tr(t))
            if on_progress_extra:
                on_progress_extra(p, t)

        def done(res):
            self._end_busy()
            on_done(res)

        def fail(msg, detail):
            self._end_busy()
            if on_fail:
                on_fail(msg, detail)
            elif msg != "Anulowano.":
                QMessageBox.warning(self, label, tr(msg))
            else:
                self.statusBar().showMessage(tr("Anulowano."), 5000)

        self.runner.start(task, done, fail, prog)
        return True

    def _end_busy(self) -> None:
        self._now_doing("")
        self.busy_frame.hide()
        QApplication.restoreOverrideCursor()
        self.read_btn.setEnabled(bool(self.drop.files))
        self.gen_btn.setEnabled(True)

    def cancel_task(self) -> None:
        self.runner.cancel()
        self.busy_label.setText(tr("Anulowanie…"))

    # ------------------------------------------------------------------ import
    def start_import(self) -> None:
        if not self.drop.files:
            return
        try:
            classify(self.drop.paths())
        except ValueError as exc:
            QMessageBox.warning(self, tr("Pliki"), tr(str(exc)))
            return
        if classify(self.drop.paths()) == "images" and not offer_engine(self):
            QMessageBox.information(self, tr("Czytanie zdjęć"), tr(
                "Bez tego dodatku program nie odczyta zdjęć ani PDF. Możesz go pobrać później: Ustawienia → Czytanie zdjęć. "
                "Pliki MusicXML i MIDI otworzysz bez niego."))
            return
        title = self.title_edit.text().strip() or guess_title(self.drop.paths()) or tr("Utwór")
        self.title_edit.setText(title)
        tmp = Path(tempfile.mkdtemp(prefix="altx_in_"))
        try:
            paths = self.drop.export_for_project(tmp)
            folder = None
            if self.custom_folder:
                folder = Path(self.custom_folder)
                if folder.exists() and any(folder.iterdir()) and not (folder / "projekt").exists():
                    folder = folder / title
            proj = create_project(title, self.voice_pick.value(), paths, self.settings, folder)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, tr("Utwór"), tr(f"Nie udało się utworzyć folderu na ten utwór: {exc}"))
            return
        if self.settings.get("voice") != proj.voice:          # śpiewa się zwykle ten sam głos
            self.settings["voice"] = proj.voice
            save_settings(self.settings)
        self._import(proj)

    def _import(self, proj: Project, engine: str | None = None, reuse: bool = False, on_fail=None) -> bool:
        """Odczyt utworu. Pierwszy odczyt, przerwany w połowie, korzysta z gotowych stron."""
        if self.runner.busy():
            QMessageBox.information(self, tr("Chwileczkę"), tr("Program jeszcze pracuje. Poczekaj chwilę albo kliknij „Anuluj”."))
            return False
        self._switch_project(proj)
        task = Task(import_project, proj, dict(self.settings), engine=engine, reuse=reuse, resume=proj.unfinished())

        def fail(msg, detail):
            if on_fail:
                on_fail()
            self._import_failed(msg, detail)

        started = self._run(task, tr("Odczyt nut"), self._imported, fail)
        if started:
            self._now_doing("odczyt")
        return started

    def _switch_project(self, proj: Project | None) -> None:
        """Zmiana bieżącego projektu. Nuty należą do projektu, z którego pochodzą: poprzednie są zapisywane
        w STARYM folderze i znikają z okna – inaczej autozapis wpisałby je do nowego projektu."""
        same = bool(proj and self.project and Path(proj.dir) == Path(self.project.dir))
        self._save_timer.stop()
        self._autosave()
        self._keep_verified()
        self.project = proj
        if not same:
            self.piece = None
            self._report = None
            self.gen_results.hide()
            self.player.stop()
            self.score.set_piece(None)
            self.compare.set_pages([], {})
        self._remember()

    def _imported(self, res) -> None:
        self.piece = res.piece
        self._show_piece()
        self.go(1)
        known = next((w for w in res.warnings if w.startswith("Ten utwór był już poprawiany")), "")
        if known:
            self._learn_message(tr(known), False)
        q = res.quality
        if q.get("suggest_hybrid"):
            self.statusBar().showMessage(tr("Te nuty są trudne do odczytania. Sprawdź je uważnie."), 15000)

    def _import_failed(self, msg: str, detail: str) -> None:
        if msg == "Anulowano.":
            self.statusBar().showMessage(tr("Anulowano odczyt."), 5000)
            if not self.piece:
                self.go(0)
            return
        if not self.piece and self.stack.currentIndex() in (1, 2):
            self.go(0)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle(tr("Nie udało się odczytać nut"))
        box.setText(tr(f"Program nie poradził sobie z tymi nutami.\n\n{msg}"))
        is_img = self.project and self.project.kind == "images"
        if is_img:
            box.setInformativeText(tr("Tak bywa przy rękopisach i słabych zdjęciach. Zrób nowe zdjęcie: kartka płasko, "
                                   "równe światło, cała strona w kadrze. Możesz też użyć „Odczytu przez asystenta AI”."))
            b_claude = box.addButton(tr("Odczyt przez asystenta AI…"), QMessageBox.AcceptRole)
        box.addButton(tr("Zamknij"), QMessageBox.RejectRole)
        box.exec()
        if is_img and box.clickedButton() == b_claude:
            self.open_hybrid()

    # ------------------------------------------------------------------ widok utworu
    def _show_piece(self) -> None:
        p, proj = self.piece, self.project
        self.check_title.setText(p.get("title") or tr("Sprawdź"))
        self.learn_bar.hide()
        self._just_edited = self._same = None
        self.score.set_piece(p)
        self.player.set_piece(p, proj.settings_for(self.settings) if proj else self.settings)
        pages = []
        if proj and proj.pages:
            for pg in proj.pages:
                if pg.get("measures"):
                    pages.append({"image": proj.work / pg["image"], "range": tuple(pg["measure_range"])})
        self.compare.set_pages(pages, self._flag_map())
        self._update_summary()
        if p["measures"]:
            fl = self.score.flagged()
            self.score.select(fl[0] if fl else 0, 0)

    def _flag_map(self) -> dict[int, str]:
        if not self.piece:
            return {}
        return {i: m.get("confidence") for i, m in enumerate(self.piece["measures"])
                if m.get("confidence") in ("low", "medium")}

    def _update_summary(self) -> None:
        if not self.piece:
            return
        s = summary(self.piece)
        proj = self.project
        self.check_summary.setText(" · ".join([tr(f"głos: {VOICE_NAMES_PL.get(self.piece.get('voice', 'A'))}"),
                                               tr(f"{s['measures']} taktów")]))
        todo = s["low"] + s["medium"]
        q = proj.quality if proj else {}
        level = q.get("level")
        reasons = [r[:1].upper() + r[1:] for r in map(tr, q.get("reasons") or []) if r]
        colors_ = tr("Czerwony kolor: duża wątpliwość, żółty: mniejsza.")
        if proj and proj.kind == "images" and level == "słaba":
            style(self.banner_box, "bannerBad")
            txt = (tr("<b>Te nuty są trudne do odczytania, więc błędów może być dużo.</b> ") + ("; ".join(reasons) + ". " if reasons else "") +
                   tr("Pomaga lepsze zdjęcie albo <a href='claude'>odczyt przez asystenta AI</a>, dokładniejszy przy rękopisach."))
        elif todo:
            style(self.banner_box, "banner")
            txt = "<b>" + tr(f"Do sprawdzenia: {todo} taktów.") + "</b> " + tr("Porównaj je ze zdjęciem i popraw nuty, które się nie zgadzają.") \
                + " " + colors_
        else:
            style(self.banner_box, "bannerOk")
            txt = tr("Program nie ma wątpliwości, ale też może się pomylić. Posłuchaj całości i porównaj z nutami.")
        for b in (self.prev_flag_btn, self.next_flag_btn, self.ok_btn):
            b.setVisible(todo > 0)
        self.banner.setText(txt)
        self.compare.set_flags(self._flag_map())

    def _banner_link(self, link: str) -> None:
        if link == "claude":
            self.open_hybrid()

    def _learn_message(self, text: str, ask: bool) -> None:
        self.learn_text.setText(text)
        self.learn_yes.setVisible(ask)
        self.learn_no.setText(tr("Nie, zostaw") if ask else tr("Dobrze"))
        self.learn_bar.show()

    def _look_for_same(self, mi: int) -> None:
        """Poprawiony takt został opuszczony: czy program odczytał gdzieś jeszcze to samo?"""
        proj = self.project
        if not (self.piece and proj and proj.kind == "images" and self.settings.get("learn", True)):
            return
        from ..core.learning import mark_similar, similar
        try:
            ks = similar(load_piece(proj.omr_piece_path), self.piece, mi)
        except (OSError, ValueError, KeyError, IndexError):
            return
        if not ks:
            return
        mark_similar(self.piece, mi, ks)
        self.score.update()
        self._update_summary()
        self._save_timer.start()
        self._same = (mi, ks)
        label = lambda k: str(measure_label(self.piece["measures"][k].get("n")))
        self._learn_message(tr("W innych miejscach program odczytał to samo (takty: {0}). Poprawić je tak jak takt {1}?").format(
            ", ".join(map(label, ks)), label(mi)), True)

    def _fix_same(self) -> None:
        from ..core.learning import fix_like
        self.learn_bar.hide()
        if self._same and self.piece and self.project:
            mi, ks = self._same
            self._same = None
            if self.score.apply_piece(fix_like, load_piece(self.project.omr_piece_path), mi, ks):
                self._just_edited = None
                self.statusBar().showMessage(tr("Poprawiono. Porównaj te takty ze zdjęciem – Ctrl+Z cofa zmianę."), 10000)

    def _selected(self, mi: int, ei: int) -> None:
        if self._just_edited not in (None, mi):
            left, self._just_edited = self._just_edited, None
            QTimer.singleShot(0, lambda: self._look_for_same(left))
        self.compare.show_measure(mi)
        self.player.set_selected_measure(mi)
        meas = self.piece["measures"][mi]
        txt = tr(f"<b>Takt {measure_label(meas.get('n'))}</b>")
        if meas.get("page"):
            txt += tr(f" · strona {meas['page']}")
        if meas.get("flags"):
            txt += " · " + "; ".join(map(tr, meas["flags"]))
        elif meas.get("checked"):
            txt += tr(" · sprawdzony ✔")
        self.measure_info.setText(txt)
        self._remember()

    def _edited(self, mi: int) -> None:
        self.player.piece_changed()
        self._update_summary()
        self._just_edited = mi
        self._selected(mi, 0)
        self._save_timer.start()

    def _autosave(self) -> None:
        if self.project and self.piece:
            try:
                self.project.save_piece(self.piece)
                self.project.save()
            except OSError as exc:
                self.statusBar().showMessage(tr(f"Nie udało się zapisać poprawek: {exc}"), 8000)

    def _keep_verified(self) -> None:
        """Sprawdzone strony odkładają się same (core/verified.py): po nagraniu i przy odejściu od utworu."""
        if self.project and self.piece and self.settings.get("learn", True):
            keep_verified(self.project)

    def approve_and_next(self) -> None:
        """„Ten takt jest dobry” i od razu następny z wątpliwościami."""
        self.score.approve()
        if self.score.flagged():
            self.next_flag(1)

    def next_flag(self, d: int) -> None:
        if self.stack.currentIndex() != 1:
            return
        if not self.score.next_flag(d):
            self.statusBar().showMessage(tr("Nie ma już taktów do sprawdzenia."), 5000)
        self.score.setFocus()

    # ------------------------------------------------------------------ partia, klucz, brzmienie
    def _set_sound(self, key: str) -> None:
        """Wybór brzmienia w odtwarzaczu albo w kroku „Generuj” – wspólny i zapamiętany."""
        if key == self.settings.get("voice_sound"):
            return
        self.settings["voice_sound"] = key
        save_settings(self.settings)
        set_sound(self.gen_sound, key)
        if self.player.settings.get("voice_sound") != key:
            self.player.set_sound(key)

    def _fill_part_menu(self) -> None:
        from ..core.edit import chord_positions, pick_all_chords
        m, on = self.part_menu, bool(self.piece)
        m.clear()
        a = m.addAction(tr("To nie mój głos: wskaż właściwą linię…"), lambda: self.choose_line())
        a.setEnabled(on)
        a = m.addAction(tr("Klucz i tonacja…"), self.edit_clef_key)
        a.setEnabled(on)
        a = m.addAction(tr("Wpisz słowa całej zwrotki…"), self.paste_lyrics)
        a.setEnabled(on)
        m.addSeparator()
        n = len(chord_positions(self.piece)) if on else 0
        for which, name in (("upper", tr("górny")), ("lower", tr("dolny"))):
            a = m.addAction(tr(f"Dwa dźwięki naraz: zostaw wszędzie {name}") + (f" ({n})" if n else ""),
                            lambda w=which: self.score.apply_piece(pick_all_chords, w))
            a.setEnabled(n > 0)
        m.addSeparator()
        if on and self.score.sel:
            mi = self.score.sel[0]
            sub = m.addMenu(tr(f"Powtórki (volty) – takt {measure_label(self.piece['measures'][mi].get('n'))}"))
            for act, (fn, args) in self.score._form_menu(sub, mi).items():
                act.triggered.connect(lambda _=False, f=fn, x=args: self.score.apply_piece(f, mi, *x))

    def choose_line(self, measure: int | None = None) -> None:
        """Ręczne wskazanie linii partytury (cały utwór albo jeden takt)."""
        if not self.piece or not self.project:
            return
        lines = self.project.load_lines()
        if lines:
            self._lines_dialog(lines, measure)
            return
        if self.project.kind == "json":
            QMessageBox.information(self, tr("Linie nut"), tr("Ten utwór wczytano z gotowych nut jednego głosu – nie ma w nim "
                                    "innych linii partytury."))
            return
        from ..core.importer import read_lines
        proj = self.project

        def done(found):
            if self.project is not proj:
                return
            if found:
                self._lines_dialog(found, measure)
            else:
                QMessageBox.information(self, tr("Linie nut"), tr("Nie udało się znaleźć innych linii w tych nutach."))

        self._run(Task(read_lines, proj, dict(self.settings)), tr("Szukam wszystkich linii nut"), done)

    def _lines_dialog(self, lines: list[dict], measure: int | None) -> None:
        from .part_tools import LinesDialog, apply_lines
        n = len(self.piece["measures"])
        lines = [x for x in lines if x["start"] < n]
        if not lines:
            return
        dlg = LinesDialog(self.piece, lines, self, measure)
        if dlg.exec() and dlg.jobs():
            jobs = dlg.jobs()
            if self.score.apply_piece(apply_lines, jobs):
                self.statusBar().showMessage(tr("Zamieniono linię nut. Sprawdź takty – Ctrl+Z cofa zmianę."), 10000)

    def edit_clef_key(self) -> None:
        if not self.piece:
            return
        from .part_tools import ClefKeyDialog
        dlg = ClefKeyDialog(self.piece, self.score.clef(), self, self.score.sel[0] if self.score.sel else 0)
        if dlg.exec() and self.score.apply_piece(dlg.apply_to):
            self.statusBar().showMessage(tr("Zmieniono klucz lub tonację – Ctrl+Z cofa zmianę."), 10000)

    def _fill_more_menu(self) -> None:
        m = self.more_menu
        m.clear()
        vm = m.addMenu(tr("Zmień głos"))
        for code, name in voices():
            a = vm.addAction(name)
            a.setEnabled(bool(self.piece) and code != self.piece.get("voice"))
            a.triggered.connect(lambda _=False, c=code: self.change_voice(c))
        if self.project and self.project.kind == "images":
            m.addAction(tr("Rękopis albo słabe zdjęcie: odczyt przez asystenta AI…"), self.open_hybrid)
            from ..omr.base import ENGINES
            other = [(k, e) for k, e in ENGINES.items() if e.available()]
            if len(other) > 1:
                sub = m.addMenu(tr("Odczytaj zdjęcie inną metodą"))
                for k, e in other:
                    sub.addAction(tr(e.label)).triggered.connect(lambda _=False, k=k: self._import(self.project, engine=k))
        m.addSeparator()
        from ..core.extract_voice import find_musescore
        if find_musescore(self.settings):
            m.addAction(tr("Popraw w MuseScore…"), self.open_musescore)
        m.addAction(tr("Zacznij poprawki od nowa…"), self.restore_original)
        m.addAction(tr("Uwagi programu do tych nut"), self.show_warnings)
        m.addAction(tr("Pokaż pliki utworu"), lambda: self.project and open_path(self.project.dir))
        m.addSeparator()
        m.addAction(tr("Powiększ nuty (Ctrl+kółko)"), lambda: self.score.set_zoom(self.score.g + 1))
        m.addAction(tr("Pomniejsz nuty"), lambda: self.score.set_zoom(self.score.g - 1))

    def change_voice(self, code: str) -> None:
        if not self.project:
            return
        if self.project.edited_measures() and QMessageBox.question(
                self, tr("Zmiana głosu"), tr("Poprawki w obecnym głosie znikną, bo program odczyta nuty od nowa. Kontynuować?")) != QMessageBox.Yes:
            return
        proj, old = self.project, self.project.voice
        proj.voice = code

        def back():
            proj.voice = old

        if not self._import(proj, reuse=True, on_fail=back):
            back()

    def restore_original(self) -> None:
        if not self.project or not self.project.omr_piece_path.exists():
            return
        if QMessageBox.question(self, tr("Poprawki od nowa"), tr("Wszystkie Twoje poprawki w tym utworze znikną. Kontynuować?")) \
                != QMessageBox.Yes:
            return
        from ..core.model import load_piece
        self.piece = load_piece(self.project.omr_piece_path)
        self.project.save_piece(self.piece)
        self._show_piece()

    def show_warnings(self) -> None:
        w = (self.project.warnings if self.project else []) or [tr("Program nie ma uwag do tych nut.")]
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("Uwagi programu do tych nut"))
        dlg.resize(700, 420)
        t = QPlainTextEdit("\n".join("• " + tr(x) for x in w))
        t.setReadOnly(True)
        lay = QVBoxLayout(dlg)
        lay.addWidget(t)
        dlg.exec()

    def paste_lyrics(self) -> None:
        if not self.piece:
            return
        dlg = LyricsDialog(self, len(self.piece.get("lyrics_extra_verses") or []))
        if dlg.exec() and dlg.text.toPlainText().strip():
            start = self.score.sel if dlg.from_sel.currentData() else None
            self.score._snapshot()
            n = paste_lyrics(self.piece, dlg.text.toPlainText(), dlg.verse.currentData(), start)
            self.score.relayout()
            self._edited(self.score.sel[0] if self.score.sel else 0)
            self.statusBar().showMessage(tr(f"Przypisano {n} sylab."), 6000)

    def open_musescore(self) -> None:
        from ..core.extract_voice import find_musescore
        from ..core.musicxml_io import piece_to_musicxml
        exe = find_musescore(self.settings)
        if not exe or not self.project or not self.piece:
            return
        mx = self.project.work / "edycja_musescore.musicxml"
        piece_to_musicxml(self.piece, mx)
        subprocess.Popen([str(exe), str(mx)])
        if QMessageBox.question(self, "MuseScore", tr("Popraw nuty w MuseScore i zapisz plik (Ctrl+S, format MusicXML).\n\n"
                                "Kliknij „Tak”, aby wczytać zmiany z powrotem.")) == QMessageBox.Yes:
            try:
                from ..core.musicxml_io import musicxml_to_piece
                new = musicxml_to_piece(mx, self.piece.get("voice", "A"))
                new = new[0] if isinstance(new, tuple) else new
                new["title"] = self.piece.get("title")
                for m in new["measures"]:
                    m["checked"] = True
                validate_piece(new, new.get("voice"))
                self.score._snapshot()
                self.piece.clear()
                self.piece.update(new)
                self.project.save_piece(self.piece)
                self._show_piece()
            except Exception as exc:  # noqa: BLE001
                QMessageBox.warning(self, "MuseScore", tr(f"Nie udało się wczytać zmian: {exc}"))

    # ------------------------------------------------------------------ generowanie
    def _prepare_gen(self) -> None:
        if not self.piece or not self.project:
            return
        s = summary(self.piece)
        st = self.project.settings_for(self.settings)
        set_sound(self.gen_sound, self.settings.get("voice_sound"))
        from ..core.performance import start_tempo, tempo_unit
        sign, self._tempo_quarters = tempo_unit(self.piece)
        bpm, found = start_tempo(self.piece, st)
        own = st.get("tempo_override_bpm")
        for w, value in ((self.gen_tempo, (own or bpm) / self._tempo_quarters), (self.gen_slow, float(st.get("slow_factor", 0.7)) * 100)):
            w.blockSignals(True)
            w.setValue(round(value))
            w.blockSignals(False)
        self.gen_tempo.setPrefix(f"{sign} = ")
        self.gen_tempo_hint.setVisible(not found and not own)
        self.gen_info.setText(tr(f"<b>{self.piece.get('title')}</b> · głos: {VOICE_NAMES_PL.get(self.piece.get('voice'))}"))
        todo = s["low"] + s["medium"]
        if todo:
            self.gen_warn.setText(tr(f"Zostały takty do sprawdzenia: {todo}. Możesz iść dalej, ale w nagraniu mogą być błędy."))
            self.gen_warn.show()
        else:
            self.gen_warn.hide()
        self._gen_button(self._report is not None)

    def _tempo_changed(self, v: int) -> None:
        """Tempo wpisane w kroku 3 należy do utworu i obowiązuje też w odsłuchu."""
        if not self.project:
            return
        self.project.tempo_bpm = v * self._tempo_quarters
        self.project.save()
        self.gen_tempo_hint.hide()
        self.player.set_piece(self.piece, self.project.settings_for(self.settings))

    def _slow_changed(self, v: int) -> None:
        if self.project:
            self.project.slow_factor = v / 100.0
            self.project.save()

    def _gen_button(self, done: bool) -> None:
        self.gen_btn.setText(tr("Przygotuj jeszcze raz") if done else tr("Przygotuj nagrania i nuty"))
        style(self.gen_btn, "" if done else "primary")

    def start_generate(self) -> None:
        if not self.piece or not self.project:
            return
        self._autosave()
        from ..render.generate import generate_outputs
        st = self.project.settings_for(self.settings)
        task = Task(generate_outputs, self.piece, self.project.dir, st,
                    musicxml=bool(self.settings.get("export_musicxml", True)))
        self._run(task, tr("Przygotowuję nagrania i nuty"), self._generated)

    def _generated(self, rep: dict) -> None:
        proj = self.project
        proj.outputs = [Path(p).name for p in rep["files"].values() if p]
        proj.status = "wygenerowany"
        proj.save()
        self._keep_verified()
        self._show_results(rep)
        self.statusBar().showMessage(tr("Nagrania i nuty są gotowe."), 8000)

    def _show_results(self, rep: dict) -> None:
        self._report = rep
        lay = self.gen_results_lay
        self._clear_layout(lay)
        head = QLabel(tr("✔ Gotowe") if rep.get("ok") else tr("⚠ Gotowe, ale coś wymaga uwagi"))
        head.setObjectName("h2")
        lay.addWidget(head)
        files = rep["files"]
        for key, name, action in (("tempo", tr("Nagranie w tempie"), tr("▶  Posłuchaj")), ("wolno", tr("Wolne nagranie"), tr("▶  Posłuchaj")),
                                  ("pdf", tr("Nuty Twojego głosu, do druku"), tr("Otwórz nuty")),
                                  ("film", tr("Na telefon: nuty i nagranie w jednym pliku"), tr("▶  Obejrzyj")),
                                  ("film_wolno", tr("Na telefon, wolno"), tr("▶  Obejrzyj"))):
            p = files.get(key)
            if not p:
                continue
            row = QHBoxLayout()
            if key == "film":
                lay.addSpacing(8)
            b = QPushButton(action)
            b.setMinimumWidth(140)
            b.setToolTip(Path(p).name)
            b.clicked.connect(lambda _=False, p=p: open_path(p))
            row.addWidget(b)
            row.addSpacing(8)
            row.addWidget(QLabel(name), 1)
            if key.startswith("film"):
                c = QPushButton(tr("Kopiuj do wysłania"))
                c.setToolTip(tr("Potem w oknie rozmowy naciśnij Ctrl+V"))
                c.clicked.connect(lambda _=False, p=p: self._copy_file(p))
                row.addWidget(c)
            lay.addLayout(row)
        if files.get("film"):
            lay.addWidget(muted(tr("Plik na telefon wyślij sobie w Telegramie, WhatsAppie albo innym komunikatorze. Odtworzysz go "
                                   "od razu w rozmowie: nuty przesuwają się same, a śpiewana nuta jest podświetlona.")))
            lay.addSpacing(8)
        row = QHBoxLayout()
        fb = QPushButton(tr("Pokaż pliki"))
        fb.setMinimumWidth(140)
        fb.clicked.connect(lambda: reveal(files.get("film") or files.get("tempo") or files.get("pdf") or self.project.dir))
        row.addWidget(fb)
        row.addSpacing(8)
        row.addWidget(muted(tr("Są tam też pliki dla programów muzycznych (MIDI, MusicXML).") if files.get("mid") else ""), 1)
        lay.addLayout(row)
        bad = [c for c in rep.get("checks", []) if not c[1]]
        lines = [f"✖ {tr(c[0])}: {tr(c[2])}" for c in bad] + ["• " + tr(w) for w in rep.get("warnings", [])
                                                                  if not w.startswith("W nutach nie ma tempa")]          # mówi o tym podpowiedź przy tempie
        if len(lines) > 4:
            t = QPlainTextEdit("\n".join(lines))
            t.setReadOnly(True)
            t.setMaximumHeight(140)
            lay.addWidget(t)
        elif lines:
            lay.addWidget(muted("\n".join(lines)))
        self.gen_results.show()
        self._gen_button(True)

    def _copy_file(self, p: str | Path) -> None:
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(str(p))])
        QApplication.clipboard().setMimeData(md)
        self.statusBar().showMessage(tr("Plik skopiowany. W oknie rozmowy na komputerze naciśnij Ctrl+V."), 8000)

    def _clear_layout(self, layout) -> None:
        while layout.count():
            it = layout.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
            elif it.layout():
                self._clear_layout(it.layout())

    def new_piece(self) -> None:
        self._switch_project(None)
        self.piece = None
        self.drop.clear()
        self.title_edit.clear()
        self.custom_folder = None
        self.score.set_piece(None)
        self.go(0)

    # ------------------------------------------------------------------ projekty
    def open_project(self, folder: str | Path) -> None:
        try:
            proj, piece = self._load(folder)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, tr("Utwór"), tr(str(exc)))
            return
        self._show_project(proj, piece)
        if piece is None and QMessageBox.question(self, tr("Utwór"), tr(
                "Te nuty nie są jeszcze odczytane. Odczytać teraz?")) == QMessageBox.Yes:
            self._import(proj)

    def _load(self, folder: str | Path) -> tuple[Project, dict | None]:
        proj = load_project(folder)
        foreign = proj.quarantine_foreign_piece()
        if foreign:
            log.warning("Projekt %s zawierał nuty innego utworu – odłożono do %s", proj.dir, foreign.name)
        return proj, proj.load_piece() if proj.has_piece() and not proj.unfinished() else None

    def _show_project(self, proj: Project, piece: dict | None) -> None:
        self._switch_project(proj)
        if piece is not None:
            self.piece = piece
            self._show_piece()
            self.go(1)

    # ------------------------------------------------------------------ powrót po nagłym wyłączeniu
    def start_session(self, come_back: bool = True) -> None:
        """Od tej chwili program pamięta, co jest otwarte. Jeśli poprzednio nie został zamknięty zwykłą drogą, wraca do pracy."""
        self.session = Session()
        before = self.session.previous if come_back else None
        if before:
            log.info("Poprzednia praca została przerwana: %s, krok %s, w toku: %s", before.get("folder"), before.get("step"),
                     before.get("doing") or "nic")
            try:
                self._come_back(before)
            except Exception:  # noqa: BLE001 – powrót jest wygodą; utwory i tak są na liście „Moje utwory”
                log.warning("Nie udało się wrócić do przerwanej pracy", exc_info=True)
        self._save_state()
        QTimer.singleShot(60_000, self._settled)

    def _settled(self) -> None:
        if self.runner.busy():                   # to może być praca, przy której program się wyłącza
            QTimer.singleShot(60_000, self._settled)
        elif self.session:
            self.session.settled()
            self._save_state()

    def _now_doing(self, what: str) -> None:
        self._doing = what
        self._save_state()

    def _remember(self, *_a) -> None:
        if self.session:
            self._state_timer.start()

    def _save_state(self) -> None:
        if not self.session:
            return
        self._state_timer.stop()
        self.session.save({
            "folder": str(self.project.dir) if self.project else None, "step": self.stack.currentIndex(),
            "selected": list(self.score.sel) if self.piece and self.score.sel else None, "doing": self._doing,
            "files": [asdict(f) for f in self.drop.files], "title": self.title_edit.text(), "voice": self.voice_pick.value(),
            "custom_folder": self.custom_folder, "queue": [dict(it) for it in self.queue]})

    def _come_back(self, old: dict) -> None:
        sudden = tr("Program poprzednio wyłączył się nagle.") + " "
        files = [f for f in old.get("files") or [] if Path(f["path"]).exists()]
        self.drop.files = [InputFile(**{**f, "crop": tuple(f["crop"]) if f.get("crop") else None}) for f in files]
        self.drop._rebuild()
        self.title_edit.setText(old.get("title") or "")
        self.voice_pick.setValue(old.get("voice") or self.voice_pick.value())
        self.custom_folder = old.get("custom_folder")
        self._files_changed()
        self.queue = old.get("queue") or []
        for it in self.queue:
            if it.get("status") == "w toku":
                it["status"] = "czeka"
        if files:
            self.statusBar().showMessage(sudden + tr("Dodane strony czekają na odczyt."), 20000)
        proj = piece = None
        if old.get("folder"):
            try:
                proj, piece = self._load(old["folder"])
            except (OSError, ValueError):        # folder został w tym czasie usunięty albo przeniesiony
                log.warning("Nie da się otworzyć %s", old["folder"], exc_info=True)
        if proj:
            self._show_project(proj, piece)
        if piece is not None:
            mi, ei = old.get("selected") or (0, 0)
            if 0 <= mi < len(piece["measures"]) and 0 <= ei < max(1, len(piece["measures"][mi]["events"])):
                self.score.select(mi, ei)
            self.go(2 if old.get("step") == 2 else 1)
            self.statusBar().showMessage(sudden + tr("Wszystko jest na swoim miejscu."), 20000)
            self._learn_message(sudden + tr("Wracasz do tego samego utworu. Poprawki są zapisane."), False)
        if old.get("doing") == "lista" and self.queue:
            self.go(4)
            self.queue_run()
            self.statusBar().showMessage(sudden + tr("Przygotowuję dalej utwory z listy."), 20000)
        elif old.get("doing") == "odczyt" and proj and piece is None:
            self._import(proj)
            self.statusBar().showMessage(sudden + tr("Czytam dalej od strony, na której przerwał."), 20000)
        elif old.get("step") in (3, 4):
            self.go(old["step"])

    # ------------------------------------------------------------------ hybryda (E5)
    def open_hybrid(self) -> None:
        if not self.project:
            QMessageBox.information(self, tr("Odczyt przez asystenta AI"), tr("Najpierw dodaj zdjęcia nut i kliknij „Odczytaj nuty” "
                                    "(albo otwórz utwór z listy „Moje utwory”)."))
            return
        try:
            from .hybrid_dialog import HybridDialog
        except ImportError as exc:
            QMessageBox.warning(self, tr("Odczyt przez asystenta AI"), tr(f"Moduł niedostępny: {exc}"))
            return
        dlg = HybridDialog(self.project, self.piece, self.settings, self)
        if dlg.exec() and dlg.result_piece:
            new = dlg.result_piece
            new["title"] = self.project.title
            new["voice"] = self.project.voice
            self.piece = new
            self.project.engine = "asystent AI"
            self.project.quality = {"level": "dobra", "reasons": []}
            self.project.status = "odczytany"
            self.project.save_piece(new, original=True)
            self.project.save()
            self._show_piece()
            self.go(1)

    # ------------------------------------------------------------------ ustawienia / pomoc / zgłoszenie
    def open_settings(self) -> None:
        from .settings_dialog import SettingsDialog
        extra = []
        try:
            from .hybrid_dialog import claude_settings_tab
            extra.append(claude_settings_tab(self.settings))
        except ImportError:
            pass
        dlg = SettingsDialog(self.settings, self, extra)
        r = dlg.exec()
        if r == 2:
            self.settings = dlg.s
            return self.open_settings()
        if r:
            self.settings = dlg.values()
            save_settings(self.settings)
            theme.apply_theme(QApplication.instance(), self.settings.get("theme", "dark"))
            self.score.update()
            self._update_folder_label()
            if self.piece:
                self.player.set_piece(self.piece, self.project.settings_for(self.settings) if self.project
                                      else self.settings)
            want = self.settings["language"]
            new = want if want in LANGUAGES else system_language()
            if new != language():
                self._reopen(new)

    def switch_language(self, code: str) -> MainWindow:
        """Przełącznik na pasku bocznym: ta sama praca, napisy w drugim języku, bez ponownego uruchamiania."""
        for c, b in self.lang_btns.items():
            b.setChecked(c == language())
        if code == language():
            return self
        if self.runner.busy():
            self.statusBar().showMessage(tr("Poczekaj, aż program skończy pracę, i wtedy zmień język."), 6000)
            return self
        self.settings["language"] = code
        save_settings(self.settings)
        return self._reopen(code)

    def _reopen(self, code: str) -> MainWindow:
        """Napisy powstają razem z oknem, więc nowy język to nowe okno, które przejmuje całą pracę."""
        self._save_timer.stop()
        self._autosave()
        set_language(code)
        app = QApplication.instance()
        install_qt_translation(app)
        new = MainWindow()
        app.main_window = new                    # Qt nie trzyma okna przy życiu
        new._take_over(self)
        new.session, self.session = self.session, None
        new._save_state()
        self.project = self.piece = None
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.close()
        return new

    def _take_over(self, old: MainWindow) -> None:
        self.queue = old.queue
        self.drop.files = old.drop.files
        self.drop._rebuild()
        self.custom_folder = old.custom_folder
        self.title_edit.setText(old.title_edit.text())
        self.voice_pick.setValue(old.voice_pick.value())
        self.opts_btn.setChecked(old.opts_btn.isChecked())
        self._files_changed()
        self.project, self.piece = old.project, old.piece
        if self.piece:
            sel = old.score.sel
            self._show_piece()
            self.score.undo_stack, self.score.redo_stack = old.score.undo_stack, old.score.redo_stack
            if sel:
                self.score.select(*sel)
            if old._report:
                self._show_results(old._report)
        self.restoreGeometry(old.saveGeometry())
        self.go(old.stack.currentIndex())
        if old.isVisible():
            self.show()

    def show_keys(self) -> None:
        rows = "".join(f"<tr><td style='padding:3px 18px 3px 0'><b>{k}</b></td><td style='padding:3px 0'>{d}</td></tr>" for k, d in key_help())
        box = QMessageBox(self)
        box.setWindowTitle(tr("Skróty klawiszowe"))
        box.setTextFormat(Qt.RichText)
        box.setText(tr("Kliknij nutę, a potem naciśnij klawisz:") + f"<table>{rows}</table>")
        box.addButton(tr("Zamknij"), QMessageBox.RejectRole)
        box.exec()

    def show_help(self) -> None:
        guide = None
        from ..core.paths import app_root
        name = f"user_guide_{language()}.md"
        for cand in (app_root() / "docs" / name, app_root() / name):
            if cand.exists():
                guide = cand
        txt = tr("<h3>Trzy kroki</h3><ol><li><b>Dodaj nuty.</b> Zdjęcia stron albo PDF. Wybierz swój głos.</li>"
                 "<li><b>Sprawdź.</b> Po lewej zdjęcie, po prawej Twój głos. Kliknij nutę, która się nie zgadza, i popraw ją "
                 "przyciskami pod nutami.</li><li><b>Nagrania i nuty.</b> Dostajesz nagranie w tempie, wolne nagranie i nuty "
                 "swojego głosu do druku.</li></ol><p>Program wziął nie ten głos? W kroku 2 kliknij „Głos, klucz i słowa”.</p>")
        box = QMessageBox(self)
        box.setWindowTitle(tr("Pomoc"))
        box.setTextFormat(Qt.RichText)
        box.setText(txt)
        if guide:
            b = box.addButton(tr("Otwórz instrukcję"), QMessageBox.ActionRole)
            b.clicked.connect(lambda: open_path(guide))
        b = box.addButton(tr("Skróty klawiszowe"), QMessageBox.ActionRole)
        b.clicked.connect(self.show_keys)
        box.addButton(tr("Zamknij"), QMessageBox.RejectRole)
        box.exec()

    def report_problem(self) -> None:
        """Paczka do zgłoszenia: obrazy wejściowe + log + JSON (nic nie jest wysyłane automatycznie)."""
        d = user_dir() / "zgloszenia"
        d.mkdir(parents=True, exist_ok=True)
        out = d / f"zgloszenie_{datetime.now():%Y%m%d_%H%M%S}.zip"
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            lg = logs_dir() / "altextractor.log"
            if lg.exists():
                z.write(lg, "altextractor.log")
            if self.project:
                self._autosave()
                w = self.project.work
                for p in [*(w / "wejscie").glob("*"), w / "projekt.json", w / "piece.json", w / "piece_odczyt.json"]:
                    if p.exists() and p.is_file():
                        z.write(p, f"projekt/{p.relative_to(w)}")
            z.writestr("opis.txt", tr("Opisz tutaj problem: co się stało, a co miało się stać.\n"))
        QMessageBox.information(self, tr("Zgłoś problem"), tr(f"Zgłoszenie zapisane w pliku:\n{out}\n\n"
                                "Są w nim zdjęcia nut, odczyt i dziennik programu. Nic nie zostało wysłane. "
                                "Plik możesz przekazać osobie, która pomaga przy programie."))
        reveal(out)

    def windows_ending(self, *_a) -> None:
        """Windows się zamyka (także sam, po aktualizacji). Bez pytań, a po ponownym włączeniu wróć w to samo miejsce."""
        self._autosave()
        self._save_state()
        self._ending = True
        QTimer.singleShot(60_000, self._not_ending)          # wyłączanie mogło zostać odwołane

    def _not_ending(self) -> None:
        self._ending = False

    def closeEvent(self, e):
        if self.runner.busy() and self._ending:
            self.runner.cancel()
        elif self.runner.busy():
            if QMessageBox.question(self, tr("Zamykanie"), tr("Program jeszcze pracuje. Przerwać i zamknąć?")) != QMessageBox.Yes:
                e.ignore()
                return
            self.runner.cancel()
        self._autosave()
        self._keep_verified()
        if self.session:
            self._state_timer.stop()
            self.session.close(keep=self._ending)
            self.session = None
            if not self._ending:
                for it in self.queue:
                    _forget(it)
        self.player.shutdown()
        self.runner.shutdown()
        super().closeEvent(e)
