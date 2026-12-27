"""Okna programu po angielsku: zbiera wszystkie widoczne napisy i wypisuje te, w których został polski.
Osobny proces (napisy modułów okna powstają przy imporcie). Użycie: python tests/_gui_en.py <folder roboczy>"""
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT)]
work = Path(sys.argv[1]).resolve()
work.mkdir(parents=True, exist_ok=True)
os.environ.update(ALTEXTRACTOR_LANG="en", ALTEXTRACTOR_USERDIR=str(work / "user"), QT_QPA_PLATFORM="offscreen")
if Path(r"C:\Windows\Fonts").is_dir():
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from PySide6.QtGui import QAction  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QGroupBox, QLabel, QLineEdit,  # noqa: E402
                               QListWidget, QMessageBox, QPlainTextEdit, QTableWidget, QTabWidget, QWidget)

WORDS = r"\b(nuty|nut|takt\w*|głos\w*|plik\w*|strona|stron|oraz|jest|się|brak|bez|dla|czeka|nowy|gotow\w*|sopran|alt|bas|od|przy|klucz\w*|zapisz|anuluj|otwórz|tak|pauza)\b"
seen: dict[str, str] = {}
dialogs: list[str] = []


def polish(t: str) -> bool:
    t = re.sub(r"<[^>]+>|[A-Z]:\\\S+", " ", t)
    return bool(re.search(r"[ąćęłńśźżĄĆĘŁŃŚŹŻ„]", t) or re.search(WORDS, t, re.I))


def texts(w: QWidget):
    yield w.windowTitle()
    yield w.toolTip()
    if isinstance(w, (QLabel, QAbstractButton)):
        yield w.text()
    if isinstance(w, QLineEdit):
        yield w.placeholderText()
    if isinstance(w, QPlainTextEdit):
        yield w.placeholderText()
        yield w.toPlainText()
    if isinstance(w, QGroupBox):
        yield w.title()
    if isinstance(w, QComboBox):
        yield from (w.itemText(i) for i in range(w.count()))
    if isinstance(w, QTabWidget):
        yield from (w.tabText(i) for i in range(w.count()))
    if isinstance(w, QListWidget):
        yield from (w.item(i).text() for i in range(w.count()))
    if isinstance(w, QTableWidget):
        yield from (w.horizontalHeaderItem(c).text() for c in range(w.columnCount()) if w.horizontalHeaderItem(c))
        yield from (w.item(r, c).text() for r in range(w.rowCount()) for c in range(w.columnCount()) if w.item(r, c))


def scan(root: QWidget, where: str) -> None:
    for w in [root, *root.findChildren(QWidget)]:
        for t in texts(w):
            if t:
                seen.setdefault(t, where)
    for a in root.findChildren(QAction):
        for t in (a.text(), a.toolTip()):
            seen.setdefault(t, where)


app = QApplication([])
from altextractor.__main__ import first_run_check, install_qt_translation, missing_tools  # noqa: E402
from altextractor.app import theme  # noqa: E402
from altextractor.app.hybrid_dialog import HybridDialog, claude_settings_tab  # noqa: E402
from altextractor.app.main_window import LyricsDialog, MainWindow  # noqa: E402
from altextractor.app.part_tools import ClefKeyDialog, LinesDialog  # noqa: E402
from altextractor.app.settings_dialog import SettingsDialog  # noqa: E402
from altextractor.core.paths import load_settings  # noqa: E402
from altextractor.core.project import create_project  # noqa: E402
from tests._dane import SONG  # noqa: E402
from tests.test_v2_edit import SA, TB, score, staff  # noqa: E402

install_qt_translation(app)
theme.apply_theme(app, "dark")


def box_exec(self):
    scan(self, "okienko")
    dialogs.append(self.text())
    seen.setdefault(self.informativeText(), "okienko")
    return 0


QMessageBox.exec = box_exec
for name in ("warning", "information", "critical", "question"):
    def put(_parent, title, text, *_a, **_k):
        dialogs.append(text)
        seen.setdefault(title, "okienko")
        seen.setdefault(text, "okienko")
        return QMessageBox.Yes
    setattr(QMessageBox, name, staticmethod(put))


def wait(win) -> None:
    t0 = time.time()
    while win.runner.busy() and time.time() - t0 < 120:
        app.processEvents()
        for t in (getattr(win, "busy_label", None) or win.status).text(),:
            seen.setdefault(t, "postęp")
        time.sleep(0.01)
    for _ in range(20):
        app.processEvents()


def shot(w, name: str) -> None:
    app.processEvents()
    w.grab().save(str(work / f"en_{name}.png"))


src = work / "satb.musicxml"
score(staff(*SA), staff(*TB)).write("musicxml", fp=str(src))
win = MainWindow()
win.statusBar().messageChanged.connect(lambda m: seen.setdefault(m, "pasek stanu"))
win.resize(1400, 900)
win.show()
shot(win, "1_add_empty")
win.drop.add_files([str(src)])
win.title_edit.setText("Test piece")
shot(win, "1_add")
win.add_to_queue() if hasattr(win, "add_to_queue") else None
scan(win, "dodawanie")
win.drop.add_files([str(src)])
win.title_edit.setText("Test piece")
win.start_import()
wait(win)
m = win.piece["measures"]
m[1]["flags"] = ["skok większy niż oktawa", "suma wartości w takcie 5/4 zamiast 4/4", "Odczyt: dwa głosy o różnym rytmie na tej pięciolinii – pokazano jeden, sprawdź"]
m[1]["confidence"] = "low"
win.score.set_piece(win.piece)
win.score.select(1, 0)
win._selected(1, 0)
win._update_summary()
shot(win, "2_review")
scan(win, "sprawdzanie")
win._fill_part_menu()
scan(win, "menu partii")
for level in ("słaba", "średnia", "dobra"):
    win.project.kind = "images"
    win.project.quality = {"level": level, "reasons": ["3 z 20 taktów do sprawdzenia", "BRAKUJE NUT ze stron(y) 2 (nieodczytane: 1 z 3)"]}
    win._update_summary()
    scan(win, f"banner {level}")
win.project.kind = "musicxml"
for dlg, name in ((LinesDialog(win.piece, win.project.load_lines(), win), "lines"), (ClefKeyDialog(win.piece, win.score.clef(), win), "clef"),
                  (LyricsDialog(win, 2), "lyrics"),
                  (SettingsDialog(load_settings(), win, [claude_settings_tab(load_settings())]), "settings")):
    dlg.show()
    if name == "clef":
        dlg.key.setCurrentIndex(dlg.key.findData(2))
    for tabs in dlg.findChildren(QTabWidget):
        for i in range(tabs.count()):
            tabs.setCurrentIndex(i)
            app.processEvents()
            shot(dlg, f"{name}_{i}")
    shot(dlg, name)
    scan(dlg, name)
    dlg.close()
win.go(2)
app.processEvents()
win.start_generate()
wait(win)
shot(win, "3_generate")
scan(win, "generowanie")
for page in (3, 4):
    win.go(page)
    shot(win, f"4_page{page}")
    scan(win, f"strona {page}")
win.show_help()
photo = SONG / "page1.jpg"
prompt = ""
if photo.exists():
    st = load_settings()
    dlg = HybridDialog(create_project("Test photo", "A", [photo], st, work / "Test photo"), None, st, win)
    dlg.show()
    wait(dlg)
    ref = json.loads((SONG / "reference.json").read_text(encoding="utf-8"))
    ref["measures"][2]["events"] = ref["measures"][2]["events"][:-1]
    dlg.paste.setPlainText(json.dumps(ref))
    dlg._check_pasted()
    prompt = dlg.prompt + "\n" + dlg._fix_prompt()
    shot(dlg, "claude")
    scan(dlg, "claude")
    dlg.close()
files = sorted(p.name for p in win.project.dir.iterdir() if p.is_file())
win.player.shutdown()
win.close()
import altextractor.__main__ as entry  # noqa: E402
for label in missing_tools():
    seen.setdefault(label, "narzędzia")
entry.missing_tools = lambda: ["x"]
first_run_check(None)
BOTH = {"Język / Language:", "Język programu / Program language", "Polski"}          # celowo w obu językach
bad = {t: w for t, w in seen.items() if polish(t) and t not in BOTH}
bad_prompt = [x for x in prompt.splitlines() if re.search(r"[ąćęłńśźż„]", x)]
(work / "wynik.json").write_text(json.dumps({"bad": bad, "bad_prompt": bad_prompt, "files": files, "count": len(seen),
                                             "dialogs": dialogs}, ensure_ascii=False, indent=1), encoding="utf-8")
os._exit(0)
