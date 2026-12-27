"""Test dymny GUI: wrzuć → odczytaj → popraw nutę → generuj (bez myszy, przez API okna i klawisze).
Zrzuty ekranu w tests/_out/gui_*.png."""
import os
import time
from pathlib import Path

import pytest

from tests._dane import SONG

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "_out"


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    os.environ["ALTEXTRACTOR_USERDIR"] = str(tmp_path_factory.mktemp("userdir"))
    from PySide6.QtWidgets import QApplication, QMessageBox
    from altextractor.app import theme
    a = QApplication.instance() or QApplication([])
    theme.apply_theme(a, "dark")
    # okna modalne zablokowałyby test – zapisujemy ich treść zamiast je pokazywać
    a.dialogs = []
    QMessageBox.exec = lambda self: a.dialogs.append(self.text()) or 0
    for name in ("warning", "information", "critical"):
        setattr(QMessageBox, name, staticmethod(lambda parent, title, text, *x, **k: a.dialogs.append(text) or 0))
    QMessageBox.question = staticmethod(lambda *x, **k: QMessageBox.Yes)
    return a


def wait_idle(app, win, timeout=240):
    t0 = time.time()
    while win.runner.busy() and time.time() - t0 < timeout:
        app.processEvents()
        time.sleep(0.02)
    for _ in range(20):
        app.processEvents()
    assert not win.runner.busy(), "zadanie nie zakończyło się w czasie"


def shot(win, name):
    OUT.mkdir(parents=True, exist_ok=True)
    win.grab().save(str(OUT / f"gui_{name}.png"))


@pytest.mark.slow
def test_full_flow(app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from altextractor.app.main_window import MainWindow
    win = MainWindow()
    win.resize(1400, 900)
    win.show()
    app.processEvents()
    shot(win, "1_wrzuc_pusty")
    src = SONG / "reference.json"
    win.drop.add_files([str(src)])
    win.title_edit.setText("Bracia patrzcie jeno")
    app.processEvents()
    shot(win, "1_wrzuc")
    win.start_import()
    wait_idle(app, win)
    assert win.stack.currentIndex() == 1, "po odczycie powinien być krok Sprawdź"
    assert win.piece and len(win.piece["measures"]) > 10
    app.processEvents()
    shot(win, "2_sprawdz")
    # edycja: zaznacz pierwszą nutę w takcie 3 i podnieś o stopień
    mi = next(i for i, m in enumerate(win.piece["measures"]) if not m["events"][0]["lily"].startswith(("r", "R")))
    win.score.select(mi, 0)
    before = win.piece["measures"][mi]["events"][0]["lily"]
    QTest.keyClick(win.score, Qt.Key_Up)
    after = win.piece["measures"][mi]["events"][0]["lily"]
    assert before != after
    assert win.piece["measures"][mi].get("checked")
    QTest.keyClick(win.score, Qt.Key_Z, Qt.ControlModifier)
    assert win.piece["measures"][mi]["events"][0]["lily"] == before
    QTest.keyClick(win.score, Qt.Key_Up)
    win._autosave()
    saved = win.project.load_piece()
    assert saved["measures"][mi]["events"][0]["lily"] == after
    # generowanie
    win.go(2)
    app.processEvents()
    win.start_generate()
    wait_idle(app, win)
    app.processEvents()
    shot(win, "3_generuj")
    outs = {p.suffix for p in win.project.dir.iterdir() if p.is_file()}
    assert {".pdf", ".mp3", ".mid"} <= outs
    assert win.project.status == "wygenerowany"
    # historia
    win.go(3)
    app.processEvents()
    assert win.hist.rowCount() >= 1
    shot(win, "4_historia")
    win.player.shutdown()
    win.close()


def test_part_tools(app, tmp_path):
    """Partytura SA + TB z pliku: wybór innej linii, klucz i tonacja, powtórki, brzmienie – z cofaniem."""
    import json
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from altextractor.app.main_window import MainWindow
    from altextractor.app.part_tools import ClefKeyDialog, LinesDialog, apply_lines
    from altextractor.core import edit
    from altextractor.core.paths import load_settings
    from tests.test_v2_edit import SA, TB, L, score, staff
    src = tmp_path / "satb.musicxml"
    score(staff(*SA), staff(*TB)).write("musicxml", fp=str(src))
    win = MainWindow()
    win.resize(1400, 900)
    win.show()
    win.drop.add_files([str(src)])
    win.title_edit.setText("Partia testowa")
    win.start_import()
    wait_idle(app, win)
    assert L(win.piece, 0) == "e'1"
    before = json.dumps(win.piece)
    lines = win.project.load_lines()
    dlg = LinesDialog(win.piece, lines, win)
    assert lines[dlg.list.currentRow()]["default"]
    dlg.show()
    dlg.list.setCurrentRow(next(k for k, x in enumerate(lines) if (x["staff"], x["position"]) == (1, "upper")))
    app.processEvents()
    shot(dlg, "6_linie")
    assert win.score.apply_piece(apply_lines, dlg.jobs())
    assert L(win.piece, 0) == "c'1" and win.piece["clef"] == "bass"
    dlg.close()
    win.score.undo()
    assert json.dumps(win.piece) == before
    # jeden takt
    dlg = LinesDialog(win.piece, lines, win, measure=2)
    dlg.list.setCurrentRow(0)
    assert win.score.apply_piece(apply_lines, dlg.jobs())
    assert L(win.piece) == "e'1 | e'1 | a'1 | e'1" and win.piece["clef"] == "treble"
    win.score.undo()
    # klucz i tonacja
    dlg = ClefKeyDialog(win.piece, win.score.clef(), win)
    dlg.show()
    dlg.key.setCurrentIndex(dlg.key.findData(2))
    dlg.key_trans.setChecked(True)
    app.processEvents()
    shot(dlg, "7_klucz")
    assert win.score.apply_piece(dlg.apply_to) and L(win.piece, 0) == "fis'1"
    dlg.close()
    win.score.undo()
    # powtórki i volty
    for fn, mi in ((edit.toggle_repeat_start, 0), (edit.toggle_repeat_end, 2), (edit.set_first_volta, 2)):
        assert win.score.apply_piece(fn, mi)
    win.score.select(0, 0)
    QTest.keyClick(win.score, Qt.Key_L)
    app.processEvents()
    shot(win, "8_powtorki")
    # brzmienie: wybór w odtwarzaczu zapamiętany i widoczny w kroku Generuj
    assert win.player.sound.currentData() == "upright"
    win.player.sound.setCurrentIndex(win.player.sound.findData("violin"))
    assert win.gen_sound.currentData() == "violin" and load_settings()["voice_sound"] == "violin"
    win.gen_sound.setCurrentIndex(win.gen_sound.findData("upright"))
    assert win.player.settings["voice_sound"] == "upright"
    win._fill_part_menu()
    win.player.shutdown()
    win.close()


def test_hybrid_chat_flow(app, tmp_path):
    """Okno „Odczyt przez asystenta AI” (czat): obrazy → wklejenie odpowiedzi z błędem → prompt poprawkowy →
    wklejenie poprawki → wczytanie. Bez internetu."""
    import json
    from altextractor.app.hybrid_dialog import HybridDialog
    from altextractor.core.paths import load_settings
    from altextractor.core.project import create_project
    st = load_settings()
    proj = create_project("Bracia (Claude)", "A", [SONG / "page1.jpg"], st,
                          tmp_path / "Bracia (Claude)")
    dlg = HybridDialog(proj, None, st)
    dlg.show()
    t0 = time.time()
    while (dlg.runner.busy() or not dlg.images) and time.time() - t0 < 120:
        app.processEvents()
        time.sleep(0.02)
    assert dlg.images and all(im.path.exists() for im in dlg.images)
    assert dlg.images[0].first_measure == 1, "na wyraźnym druku numery taktów powinny być dorysowane"
    assert "głos ALT" in dlg.prompt and "obraz 1:" in dlg.prompt
    assert "USD" in dlg.cost_lbl.text()
    ref = json.loads((SONG / "reference.json").read_text(encoding="utf-8"))
    good3 = json.loads(json.dumps(ref["measures"][2]))
    ref["measures"][2]["events"] = ref["measures"][2]["events"][:-1]          # takt 3 za krótki
    dlg.paste.setPlainText("Proszę:\n```json\n" + json.dumps(ref, ensure_ascii=False) + "\n```")
    dlg._check_pasted()
    assert dlg.problems and dlg.problems[0].n == ref["measures"][2]["n"]
    assert dlg.copy_fix_btn.isEnabled() and "TYLKO" in dlg._fix_prompt()
    dlg.paste.setPlainText(json.dumps({"measures": [good3]}, ensure_ascii=False))
    dlg._check_pasted()
    assert not dlg.problems
    shot(dlg, "5_claude")
    dlg._accept()
    assert dlg.result_piece and len(dlg.result_piece["measures"]) == len(ref["measures"])
    assert dlg.result_piece["title"] == "Bracia (Claude)"
    assert list((proj.work / "claude").glob("odpowiedz_czat_*.txt"))


@pytest.mark.slow
def test_photo_flow(app):
    """Zdjęcie → homr → krok Sprawdź z widokiem porównawczym (ramki taktów zsynchronizowane z nutami)."""
    from altextractor.app.main_window import MainWindow
    from altextractor.omr.base import ENGINES
    if not ENGINES["homr"].available():
        pytest.skip("homr niezainstalowany")
    win = MainWindow()
    win.resize(1400, 900)
    win.show()
    win.drop.add_files([str(SONG / "page1.jpg")])
    win.title_edit.setText("Bracia (zdjęcie)")
    win.start_import()
    wait_idle(app, win, 400)
    assert not app.dialogs, app.dialogs
    assert win.stack.currentIndex() == 1
    assert win.compare.pages, "brak strony w widoku porównawczym"
    assert win.compare.items, "brak ramek taktów na zdjęciu"
    win.score.select(5, 0)
    app.processEvents()
    assert win.compare.current == 5
    shot(win, "2_sprawdz_zdjecie")
    win.player.shutdown()
    win.close()
