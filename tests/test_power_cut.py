"""Nagłe wyłączenie: pliki zostają całe, a program wraca do przerwanej pracy."""
import json
import os
import subprocess
import sys
import time
from contextlib import suppress
from pathlib import Path

import pytest

from altextractor.core import edit, i18n, safe_file
from altextractor.core.model import iter_measures, load_piece
from altextractor.core.project import create_project, history_load, history_path, history_touch, load_project
from tests.test_gui import app, wait_idle  # noqa: F401  (app to fixture)
from tests.test_v2_edit import SA, TB, score, staff

ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------- pliki
def test_damaged_file_is_replaced_by_its_copy(tmp_path):
    p = tmp_path / "piece.json"
    safe_file.write_json(p, {"v": 1}, keep=True)
    safe_file.write_json(p, {"v": 2}, keep=True)
    p.write_bytes(b"\0" * 40)                                   # tak wygląda plik po zaniku prądu
    assert safe_file.read_json(p) == {"v": 1}
    safe_file.write_json(p, {"v": 3}, keep=True)
    assert safe_file.read_json(safe_file.backup_of(p)) == {"v": 1}, "uszkodzony plik nie zastępuje dobrej kopii"
    p.unlink()
    assert safe_file.exists(p) and safe_file.read_json(p) == {"v": 1}


def test_break_while_saving_keeps_the_old_version(tmp_path, monkeypatch):
    p = tmp_path / "piece.json"
    safe_file.write_json(p, {"v": 1})

    def cut(*_a):
        raise KeyboardInterrupt
    monkeypatch.setattr(safe_file.os, "replace", cut)
    with pytest.raises(KeyboardInterrupt):
        safe_file.write_json(p, {"v": 2})
    assert json.loads(p.read_text(encoding="utf-8")) == {"v": 1}


def test_busy_file_is_still_saved(tmp_path, monkeypatch):
    p = tmp_path / "piece.json"
    safe_file.write_json(p, {"v": 1})

    def busy(*_a):
        raise PermissionError
    monkeypatch.setattr(safe_file.os, "replace", busy)
    monkeypatch.setattr(safe_file.time, "sleep", lambda _s: None)
    safe_file.write_json(p, {"v": 2})
    assert safe_file.read_json(p) == {"v": 2} and [x.name for x in tmp_path.iterdir()] == ["piece.json"]


def test_piece_and_list_survive_damage(tmp_path):
    src = tmp_path / "satb.musicxml"
    score(staff(*SA), staff(*TB)).write("musicxml", fp=str(src))
    proj = create_project("Zanik", "A", [src], folder=tmp_path / "Zanik")
    history_touch(proj)
    proj.save()
    history_touch(proj)
    proj.save_piece({"voice": "A", "measures": []}, original=True)
    proj.save_piece({"voice": "A", "measures": [], "v": 2})
    for p in (proj.piece_path, proj.work / "projekt.json", history_path()):
        p.write_bytes(b"")
    again = load_project(proj.dir)
    assert again.title == "Zanik" and again.has_piece() and again.load_piece()["measures"] == []
    assert any(h["title"] == "Zanik" for h in history_load())


# ---------------------------------------------------------------- okno
@pytest.fixture
def world(app, tmp_path, monkeypatch):  # noqa: F811
    """Osobny folder programu i nuty, a `cut` to nagłe wyłączenie: nic się już nie zapisze."""
    from altextractor.app.main_window import MainWindow
    monkeypatch.setenv("ALTEXTRACTOR_USERDIR", str(tmp_path / "dane"))
    i18n.set_language("pl")
    src = tmp_path / "satb.musicxml"
    score(staff(*SA), staff(*TB)).write("musicxml", fp=str(src))
    opened = []

    class World:
        source, state = src, tmp_path / "dane" / "przerwana_praca.json"

        def open(self, **kw):
            w = MainWindow()
            w.resize(1400, 900)
            w.show()
            w.start_session(**kw)
            opened.append(w)
            return w

        def read(self, w, title="Próba"):
            w.drop.add_files([str(src)])
            w.title_edit.setText(title)
            w.start_import()
            wait_idle(app, w)

        def cut(self, w):
            w._save_state()                      # stan sprzed najwyżej 0,4 s
            w.session._lock.unlock()             # blokada wygasa razem z programem
            w.session = None
            w._save_timer.stop()
            w.runner.shutdown()

    yield World()
    for w in opened:
        with suppress(RuntimeError):             # okno zastąpione po zmianie języka już nie istnieje
            w.player.shutdown()
            w.close()
    i18n.set_language(None)


def test_normal_close_starts_clean(world):
    w = world.open()
    world.read(w)
    assert world.state.exists()
    w.close()
    assert not world.state.exists()
    w = world.open()
    assert w.project is None and w.stack.currentIndex() == 0 and not w.learn_bar.isVisible()


def test_comes_back_to_the_same_measure(app, world):  # noqa: F811
    w = world.open()
    world.read(w)
    mi = 1
    w.score.select(mi, 0)
    edit.pitch_step(w.piece, mi, 0, 1)
    w._edited(mi)
    w._autosave()
    before = json.dumps(w.piece, sort_keys=True)
    world.cut(w)
    w2 = world.open()
    app.processEvents()
    assert w2.project and w2.project.title == "Próba" and w2.stack.currentIndex() == 1
    assert tuple(w2.score.sel) == (mi, 0)
    assert json.dumps(w2.piece, sort_keys=True) == before
    assert w2.learn_bar.isVisible() and "wyłączył się nagle" in w2.learn_text.text()


def test_waiting_pages_come_back(world):
    w = world.open()
    w.drop.add_files([str(world.source)])
    w.drop.files[0].rotation, w.drop.files[0].crop = 90, (0.1, 0.1, 0.9, 0.9)
    w.title_edit.setText("Mój tytuł")
    w.voice_pick.buttons["T"].click()
    world.cut(w)
    w = world.open()
    f = w.drop.files[0]
    assert (f.path, f.rotation, f.crop) == (str(world.source), 90, (0.1, 0.1, 0.9, 0.9))
    assert w.title_edit.text() == "Mój tytuł" and w.voice_pick.value() == "T" and w.form.isVisible()


def test_interrupted_reading_goes_on(app, world, monkeypatch):  # noqa: F811
    w = world.open()
    from altextractor.app import main_window as mw
    from altextractor.core.importer import import_project as real

    def slow(*_a, cancelled=None, **_k):
        while not cancelled():
            time.sleep(0.02)
        raise RuntimeError("Anulowano.")
    monkeypatch.setattr(mw, "import_project", slow)
    w.drop.add_files([str(world.source)])
    w.title_edit.setText("Przerwany")
    w.start_import()
    for _ in range(10):
        app.processEvents()
    assert json.loads(world.state.read_text(encoding="utf-8"))["doing"] == "odczyt"
    world.cut(w)
    monkeypatch.setattr(w, "session", None)
    seen = {}

    def spy(proj, settings, **k):
        seen.update(k)
        return real(proj, settings, **k)
    monkeypatch.setattr(mw, "import_project", spy)
    w = world.open()
    wait_idle(app, w)
    assert seen["resume"] is True and w.piece and w.project.title == "Przerwany"
    assert len(history_load()) == 1, "ten sam utwór, bez drugiego folderu"


def test_deleted_piece_does_not_stop_the_program(world, tmp_path):
    import shutil
    w = world.open()
    world.read(w)
    folder = w.project.dir
    world.cut(w)
    shutil.rmtree(folder)
    w = world.open()
    assert w.project is None and w.stack.currentIndex() in (0, 1)


def test_gives_up_when_the_work_itself_breaks_the_program(world):
    w = world.open()
    world.read(w)
    for back in (True, True, False):
        world.cut(w)
        w = world.open()
        assert (w.project is not None) is back
    world.read(w)
    world.cut(w)
    assert world.open().project is not None, "później znowu wraca"


def test_damaged_state_means_a_normal_start(world):
    for text in ("", "[1, 2]", '{"files": 7, "folder": 3, "queue": "x"}'):
        world.state.parent.mkdir(exist_ok=True)
        world.state.write_text(text, encoding="utf-8")
        w = world.open()
        assert w.project is None and w.isVisible()
        w.close()


def test_second_window_leaves_the_first_alone(world):
    first = world.open()
    world.read(first)
    second = world.open()
    assert not second.session.owner and second.project is None
    second._save_state()
    second.close()
    assert json.loads(world.state.read_text(encoding="utf-8"))["folder"] == str(first.project.dir)


def test_broken_lock_file_does_not_block(world):
    lock = world.state.with_suffix(".lock")
    lock.parent.mkdir(exist_ok=True)
    lock.write_bytes(b"")
    assert world.open().session.owner


def test_language_change_keeps_the_memory(app, world):  # noqa: F811
    w = world.open()
    app.main_window = w
    world.read(w)
    w._reopen("en")
    app.processEvents()
    new = app.main_window
    assert new is not w and new.session.owner and world.state.exists()
    new.close()
    app.main_window = None
    assert not world.state.exists()


def test_windows_shutting_down_is_not_a_normal_close(world):
    w = world.open()
    world.read(w)
    w.windows_ending()
    w.close()
    assert world.state.exists()
    assert world.open().project is not None


# ---------------------------------------------------------------- lista utworów
def test_list_of_pieces_goes_on(app, world, monkeypatch):  # noqa: F811
    from altextractor.render import generate
    monkeypatch.setattr(generate, "generate_outputs", lambda *_a, **_k: {"files": {}, "errors": []})
    w = world.open()
    for t in ("Pierwszy", "Drugi"):
        w.drop.add_files([str(world.source)])
        w.title_edit.setText(t)
        w.queue_add_current()
    done = create_project("Pierwszy", "A", [world.source], w.settings)
    w.queue[0].update(status="w toku", folder=str(done.dir))          # zgasło w trakcie pierwszego
    w._doing = "lista"
    world.cut(w)
    w = world.open()
    wait_idle(app, w)
    assert [it["title"] for it in w.queue] == ["Pierwszy", "Drugi"]
    assert all(it["status"].startswith("gotow") for it in w.queue), w.queue
    assert w.queue[0]["folder"] == str(done.dir) and load_project(done.dir).has_piece()


# ---------------------------------------------------------------- naprawdę zabity program
CHILD = """
import sys, time
sys.argv = ["miocanto"]
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from altextractor.app.main_window import MainWindow
app = QApplication([])
w = MainWindow(); w.show(); w.start_session()
def go():
    w.drop.add_files([{src!r}]); w.title_edit.setText("Zabity"); w.start_import()
def ready():
    if w.piece and not w.runner.busy():
        w.score.select(1, 0)
        w.piece["measures"][1]["checked"] = True
        w._edited(1)
        QTimer.singleShot(1500, lambda: print("GOTOWE", flush=True))
    else:
        QTimer.singleShot(50, ready)
QTimer.singleShot(0, go); QTimer.singleShot(50, ready)
app.exec()
"""


def test_killed_program_comes_back(world, tmp_path):
    env = {**os.environ, "ALTEXTRACTOR_USERDIR": str(tmp_path / "dane"), "QT_QPA_PLATFORM": "offscreen", "PYTHONUTF8": "1"}
    p = subprocess.Popen([sys.executable, "-c", CHILD.format(src=str(world.source))], cwd=ROOT, env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    out = []
    for line in p.stdout:
        out.append(line)
        if "GOTOWE" in line:
            break
    p.kill()
    p.wait()
    assert "GOTOWE" in "".join(out), "".join(out[-20:])
    w = world.open()
    assert w.session.owner and w.project.title == "Zabity" and w.score.sel[0] == 1
    assert w.piece["measures"][1]["checked"] is True
    assert len(list(iter_measures(load_piece(w.project.piece_path)))) == len(w.piece["measures"])
