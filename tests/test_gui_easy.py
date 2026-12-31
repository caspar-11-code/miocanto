"""Rzeczy dodane dla muzyków: zmiana języka bez utraty pracy, przyciski nut, wybór głosu, przykład, tempo jak w nutach."""
import time

import pytest

from altextractor.core import i18n
from altextractor.core.performance import start_tempo, tempo_unit
from tests.test_gui import app, wait_idle  # noqa: F401  (app to fixture)
from tests.test_v2_edit import SA, TB, score, staff


@pytest.fixture
def win(app, tmp_path):  # noqa: F811
    from altextractor.app.main_window import MainWindow
    i18n.set_language("pl")
    src = tmp_path / "satb.musicxml"
    score(staff(*SA), staff(*TB)).write("musicxml", fp=str(src))
    w = MainWindow()
    w.resize(1400, 900)
    w.show()
    w.src = src
    app.main_window = w
    yield w
    w = app.main_window
    w.player.shutdown()
    w.close()
    app.main_window = None
    i18n.set_language(None)


def read(app, win):  # noqa: F811
    win.drop.add_files([str(win.src)])
    win.title_edit.setText("Próba")
    win.start_import()
    wait_idle(app, win)


def test_first_step_shows_only_what_is_needed(app, win):  # noqa: F811
    assert not win.form.isVisible(), "bez nut nie ma o co pytać"
    win.drop.add_files([str(win.src)])
    app.processEvents()
    assert win.form.isVisible() and win.voice_pick.isVisible()
    assert not win.opts.isVisible()
    win.opts_btn.click()
    app.processEvents()
    assert win.opts.isVisible()


def test_example_is_ready_to_read(app, win):  # noqa: F811
    win.add_example()
    app.processEvents()
    assert win.form.isVisible() and win.title_edit.text() == "Cicha noc"


def test_voice_is_remembered(app, win):  # noqa: F811
    from altextractor.core.paths import load_settings
    win.drop.add_files([str(win.src)])
    win.voice_pick.setValue("T")
    win.title_edit.setText("Tenor")
    win.start_import()
    wait_idle(app, win)
    assert win.piece["voice"] == "T" and load_settings()["voice"] == "T"
    win.settings["voice"] = "A"
    from altextractor.core.paths import save_settings
    save_settings(win.settings)


def test_language_switch_keeps_work(app, win):  # noqa: F811
    read(app, win)
    win.score.select(1, 0)
    win.notes.buttons[0].click()                 # ▲ – poprawka, która ma przetrwać zmianę języka
    piece, project = win.piece, win.project
    win.switch_language("en")
    for _ in range(20):
        app.processEvents()
        time.sleep(0.01)
    new = app.main_window
    assert new is not win, "okno powinno powstać od nowa w drugim języku"
    assert new.stack.currentIndex() == 1 and new.project.dir == project.dir
    assert new.piece["measures"] == piece["measures"]
    assert new.lang_btns["en"].isChecked() and not new.lang_btns["pl"].isChecked()
    assert i18n.language() == "en" and new.settings["language"] == "en"
    new.switch_language("pl")
    for _ in range(20):
        app.processEvents()
        time.sleep(0.01)
    assert i18n.language() == "pl" and app.main_window.piece["measures"] == piece["measures"]


def test_note_buttons(app, win):  # noqa: F811
    read(app, win)
    ev = lambda: win.piece["measures"][0]["events"][0]["lily"]  # noqa: E731
    first = next(i for i, m in enumerate(win.piece["measures"]) if not m["events"][0]["lily"].startswith(("r", "R")))
    assert first == 0
    win.score.select(0, 0)
    n, start = win.notes, ev()
    assert n.values["1"].isChecked(), "zaznaczona nuta to cała nuta, więc ten przycisk ma być podświetlony"
    n.buttons[0].click()
    assert ev() != start
    n.buttons[1].click()
    assert ev() == start
    n.values["2"].click()
    assert ev() == start.replace("1", "2") and n.values["2"].isChecked() and not n.values["1"].isChecked()
    n.dot.click()
    assert ev().endswith(".") and n.dot.isChecked()
    n.rest.click()
    assert ev().startswith("r") and n.rest.isChecked() and not n.syl.isEnabled()
    n.rest.click()
    assert not ev().startswith("r")
    while win.score.undo_stack if hasattr(win.score, "undo_stack") else False:
        win.score.undo()


def test_checking_measure_by_measure(app, win):  # noqa: F811
    read(app, win)
    for i in (1, 3):
        win.piece["measures"][i].update(flags=["skok większy niż oktawa"], confidence="medium")
        win.piece["measures"][i].pop("checked", None)
    win.score.set_piece(win.piece)
    win._update_summary()
    app.processEvents()
    assert "2 takty" in win.banner.text()
    win.next_flag(1)
    assert win.score.sel[0] == 1
    win.approve_and_next()
    assert win.piece["measures"][1]["checked"] and win.score.sel[0] == 3
    win.approve_and_next()
    app.processEvents()
    assert "nie ma wątpliwości" in win.banner.text()


def test_tempo_from_step_three(app, win):  # noqa: F811
    read(app, win)
    win.go(2)
    app.processEvents()
    assert win.gen_tempo.value() == 90 and win.gen_tempo.prefix() == "♩ = "
    assert win.gen_tempo_hint.isVisibleTo(win), "bez tempa w nutach program ma o nie poprosić"
    win.gen_tempo.setValue(60)
    win.gen_slow.setValue(50)
    assert win.project.tempo_bpm == 60 and win.project.slow_factor == 0.5
    st = win.project.settings_for(win.settings)
    assert st["tempo_override_bpm"] == 60 and st["slow_factor"] == 0.5
    assert not win.gen_tempo_hint.isVisibleTo(win)
    win.go(1)
    win.go(2)
    assert win.gen_tempo.value() == 60 and win.gen_slow.value() == 50


def piece(time_sig, tempo=None):
    m = {"n": 1, "events": [{"lily": "c'4"}]}
    if tempo:
        m["tempo"] = tempo
    return {"title": "x", "voice": "A", "key": "c major", "time": time_sig, "measures": [m]}


def test_tempo_unit_like_in_the_score():
    assert tempo_unit(piece("6/8")) == ("♩.", 1.5) and tempo_unit(piece("12/8")) == ("♩.", 1.5)
    assert tempo_unit(piece("4/4")) == ("♩", 1.0) and tempo_unit(piece("3/8")) == ("♩", 1.0)
    assert start_tempo(piece("4/4"), {"default_bpm": 80}) == (80.0, False)
    assert start_tempo(piece("4/4", {"bpm": 72}), {}) == (72.0, True)
    assert start_tempo(piece("4/4", {"text": "Andante"}), {})[1]


def test_polish_plurals():
    i18n.set_language("pl")
    try:
        assert [i18n.tr(f"{n} taktów") for n in (1, 3, 12, 22, 25)] == ["1 takt", "3 takty", "12 taktów", "22 takty", "25 taktów"]
        assert i18n.tr("Do sprawdzenia: 1 taktów.") == "Do sprawdzenia: 1 takt."
    finally:
        i18n.set_language(None)


def test_phone_film_can_be_copied_for_a_messenger(app, tmp_path):  # noqa: F811
    from PySide6.QtWidgets import QApplication

    from altextractor.app.main_window import MainWindow
    f = tmp_path / "Cicha_noc_alt_na_telefon.mp4"
    f.write_bytes(b"x")
    w = MainWindow()
    old = QApplication.clipboard().text()
    w._copy_file(f)
    urls = QApplication.clipboard().mimeData().urls()
    QApplication.clipboard().setText(old)
    w.close()
    assert [u.toLocalFile() for u in urls] == [f.as_posix()]


@pytest.mark.parametrize("lang", ["pl", "en"])
def test_choices_say_what_they_are_good_for(app, monkeypatch, lang):  # noqa: F811
    """Pod listą metod i modeli stoi jedno zdanie „do czego”, zmienia się z wyborem, a metody, której nie ma, nie da się wybrać."""
    from altextractor.app.hybrid_dialog import efforts, model_hints
    from altextractor.app.settings_dialog import SettingsDialog
    from altextractor.app.widgets.choice_hint import _Hint
    from altextractor.core.paths import default_settings
    from altextractor.hybrid.api_client import MODEL_HINTS, MODELS
    from altextractor.omr.base import ENGINES
    i18n.set_language(lang)
    try:
        for name, engine in ENGINES.items():
            monkeypatch.setattr(engine, "available", lambda name=name: name != "oemer")
        dlg = SettingsDialog({**default_settings(), "omr_engine": "oemer"})
        assert dlg.engine.currentData() == "auto", "zapisana metoda, której już nie ma, wraca do automatycznej"
        hint, seen = dlg.engine.parentWidget().findChild(_Hint), set()
        for i in range(dlg.engine.count()):
            name = dlg.engine.itemData(i)
            assert dlg.engine.model().item(i).isEnabled() == (name != "oemer")
            dlg.engine.setCurrentIndex(i)
            assert hint.text() and dlg.engine.accessibleDescription() == hint.text()
            seen.add(hint.text())
        assert len(seen) == len(ENGINES) + 1, "każda pozycja ma własny opis"
        assert set(MODEL_HINTS) == set(MODELS) and len(set(model_hints().values())) == len(MODELS)
        if lang == "en":
            texts = [*seen, *model_hints().values(), *efforts().values(), *(dlg.engine.itemText(i) for i in range(dlg.engine.count()))]
            assert not [t for t in texts if set(t) & set("ąćęłńóśźż")]
        dlg.close()
    finally:
        i18n.set_language(None)


def test_instruction_fields_are_visible_in_english(app):  # noqa: F811
    """„<TITLE>” wygląda dla Qt jak znacznik HTML i kiedyś ucinało opis pól polecenia dla asystenta."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLabel
    from altextractor.app.hybrid_dialog import claude_settings_tab
    from altextractor.core.paths import default_settings
    i18n.set_language("en")
    try:
        tab = claude_settings_tab(default_settings())
        page = tab[1] if isinstance(tab, (tuple, list)) else tab
        label = next(x for x in page.findChildren(QLabel) if "<TITLE>" in x.text())
        assert label.textFormat() == Qt.PlainText
    finally:
        i18n.set_language(None)
