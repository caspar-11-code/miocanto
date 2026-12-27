"""Uczenie się na poprawkach: ten sam utwór drugi raz, ta sama pomyłka w innym takcie, nic bez oznaczenia."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from altextractor.core import edit, i18n
from altextractor.core import learning as L
from altextractor.core.compare import measure_sig
from altextractor.core.importer import import_project
from altextractor.core.model import iter_measures
from altextractor.core.project import create_project, load_project
from tests.test_gui import app  # noqa: F401  (fixture)

PUB = Path(__file__).parent / "public"


def truth() -> dict:
    p = json.loads((PUB / "reference.json").read_text(encoding="utf-8"))
    p = copy.deepcopy(p.get("piece", p))
    p["voice"], p["title"] = "A", "Kolęda"
    for m in p["measures"]:
        m.pop("checked", None)
    return p


def misread(p: dict, *bad: int) -> dict:
    """Odczyt z błędami: w podanych taktach pierwsza nuta jest o stopień za wysoko."""
    p = copy.deepcopy(p)
    for k in bad:
        edit.pitch_step(p, k, first_note(p, k), 1)
    return p


def first_note(p: dict, k: int) -> int:
    return next(i for i, e in enumerate(L.parse_events(p["measures"][k]["events"])) if not e.is_rest)


def sigs(p: dict) -> list:
    return [measure_sig(m) for m in iter_measures(p)]


def lesson(p: dict, checked) -> L.Lesson:
    p = copy.deepcopy(p)
    for k in checked:
        p["measures"][k]["checked"] = True
    return L.Lesson("Kolęda", "x", "A", p, *L._context(p))


def test_corrected_measures_come_back_and_are_marked():
    good = truth()
    n = len(good["measures"])
    read = misread(good, 2, 5)
    msg = L.after_reading(read, "A", [lesson(good, [2, 3])])
    assert len(msg) == 1 and "tylu taktach: 1" in msg[0]
    now, want = sigs(read), sigs(good)
    assert now[2] == want[2], "zatwierdzony takt wraca"
    assert now[5] != want[5], "takt, którego nikt nie zatwierdził, zostaje tak, jak został odczytany"
    assert any("Twoją poprawkę" in f for f in read["measures"][2]["flags"]) and not read["measures"][2].get("checked")
    assert len(read["measures"]) == n


def test_another_piece_is_left_alone():
    good, other = truth(), truth()
    for k in range(len(other["measures"])):
        edit.pitch_step(other, k, first_note(other, k), 1)
    before = json.dumps(other)
    assert L.after_reading(other, "A", [lesson(good, range(len(good["measures"])))]) == []
    assert json.dumps(other) == before


@pytest.fixture
def fake_omr(monkeypatch, tmp_path):
    """Odczyt zdjęć udawany: za każdym razem te same dwa błędy."""
    import altextractor.omr.pipeline as pipe
    monkeypatch.setenv("ALTEXTRACTOR_USERDIR", str(tmp_path / "uzytkownik"))
    good = truth()
    monkeypatch.setattr(pipe, "run_omr", lambda *a, **k: SimpleNamespace(
        piece=misread(good, 2, 5), lines=[], warnings=[], engine="homr", pages=[]))
    return good


def correct(proj, k: int) -> None:
    p = proj.load_piece()
    edit.pitch_step(p, k, first_note(p, k), -1)
    edit.after_edit(p, k)
    proj.save_piece(p)


def test_program_remembers_between_readings(fake_omr, tmp_path):
    want = sigs(fake_omr)
    a = create_project("Pierwszy raz", "A", [PUB / "page1.jpg"], {}, tmp_path / "a")
    import_project(a, {})
    assert sigs(a.load_piece())[2] != want[2]
    correct(a, 2)

    b = create_project("Drugi raz", "A", [PUB / "page1.jpg"], {}, tmp_path / "b")
    res = import_project(b, {})
    assert sigs(b.load_piece())[2] == want[2] and "Ten utwór był już poprawiany" in res.warnings[0]
    c = create_project("Inny głos", "T", [PUB / "page1.jpg"], {}, tmp_path / "c")
    assert not any("poprawiany" in w for w in import_project(c, {}).warnings)
    d = create_project("Wyłączone", "A", [PUB / "page1.jpg"], {}, tmp_path / "d")
    import_project(d, {"learn": False})
    assert sigs(d.load_piece())[2] != want[2]

    for _ in range(2):                                 # ponowny odczyt w tym samym utworze też nie gubi poprawek
        import_project(load_project(a.dir), {})
        assert sigs(load_project(a.dir).load_piece())[2] == want[2]
    assert L.learned_summary() == (1, 1)


def test_pieces_and_corrections_survive_a_new_computer(fake_omr, tmp_path, monkeypatch):
    from altextractor.core.project import history_load
    a = create_project("Kolęda", "A", [PUB / "page1.jpg"], {}, tmp_path / "uzytkownik" / "Kolęda")
    import_project(a, {})
    correct(a, 2)
    (tmp_path / "uzytkownik").rename(tmp_path / "ktoś inny")       # inna nazwa użytkownika Windows
    monkeypatch.setenv("ALTEXTRACTOR_USERDIR", str(tmp_path / "ktoś inny"))
    assert [h["folder"] for h in history_load()] == [str(tmp_path / "ktoś inny" / "Kolęda")]
    assert load_project(history_load()[0]["folder"]).load_piece()["title"] == "Kolęda"
    assert L.learned_summary() == (1, 1)


def test_tests_never_touch_the_users_list():
    from altextractor.core.paths import documents_dir, user_dir
    assert documents_dir() not in user_dir().parents


def twin() -> tuple[dict, dict]:
    """Dwa takty odczytane tak samo źle (ósemka z kropką i szesnastka zamiast dwóch ósemek) i jeden w tym samym rytmie."""
    ev = lambda *t: [{"lily": x} for x in t]
    wrong, other = ev("c''2", "b'8.", "a'16", "g'4"), ev("a'2", "g'8.", "f'16", "e'4")
    ms = [ev("c''4", "b'4", "a'2"), wrong, ev("e'2", "f'2"), copy.deepcopy(wrong), other]
    read = {"title": "x", "voice": "A", "clef": "treble", "measures": [{"n": k + 1, "events": e, "flags": []} for k, e in enumerate(ms)]}
    read["measures"][0].update(key="c major", time="4/4")
    fixed = copy.deepcopy(read)
    fixed["measures"][1].update(events=ev("c''2", "b'8", "a'8", "g'4"), checked=True, edited=True)
    return read, fixed


def test_same_mistake_elsewhere():
    read, cur = twin()
    assert L.similar(read, cur, 1) == [3, 4]
    L.mark_similar(cur, 1, [3, 4])
    assert all(cur["measures"][k]["confidence"] == "medium" for k in (3, 4))
    L.fix_like(cur, read, 1, [3, 4])
    s = sigs(cur)
    assert s[3] == s[1]
    assert [d for _p, d in s[4]] == [d for _p, d in s[1]] and [p for p, _d in s[4]] == [p for p, _d in sigs(read)[4]]
    assert all(not cur["measures"][k].get("checked") and "tak jak takt 2" in cur["measures"][k]["flags"][-1] for k in (3, 4))


def test_nothing_to_learn_from():
    read, cur = twin()
    cur["measures"][3]["checked"] = True                # już sprawdzony przez człowieka
    assert L.similar(read, cur, 1) == [4]
    cur["measures"][1]["from_line"] = True              # zmiana linii nut to nie pomyłka odczytu
    assert L.similar(read, cur, 1) == []
    assert L.similar(read, copy.deepcopy(read), 1) == []


def test_window_asks_before_correcting(app, tmp_path):  # noqa: F811
    from altextractor.app.main_window import MainWindow
    i18n.set_language("pl")
    read, cur = twin()
    w = MainWindow()
    try:
        proj = create_project("Dwa razy to samo", "A", [PUB / "page1.jpg"], {}, tmp_path / "p")
        proj.kind = "images"
        proj.save_piece(read, original=True)
        w._switch_project(proj)
        w._imported(SimpleNamespace(piece=copy.deepcopy(read), quality={}, warnings=[]))
        assert w.learn_bar.isHidden()
        w.score.select(1, 1)
        w.score._apply(edit.set_duration, "8")
        w.score._apply(edit.toggle_dot) if L.parse_events(w.piece["measures"][1]["events"])[1].dur != 0.5 else None
        w.score.select(1, 2)
        w.score._apply(edit.set_duration, "8")
        app.processEvents()
        assert w.learn_bar.isHidden(), "pytanie dopiero po przejściu do innego taktu"
        w.score.select(2, 0)
        app.processEvents()
        assert not w.learn_bar.isHidden() and "takty: 4, 5" in w.learn_text.text()
        w.learn_yes.click()
        assert sigs(w.piece)[3] == sigs(w.piece)[1] and w.learn_bar.isHidden()
        w.score.undo()
        assert sigs(w.piece)[3] == sigs(read)[3], "Ctrl+Z cofa poprawienie podobnych taktów"
    finally:
        w.player.shutdown()
        w.close()
        i18n.set_language(None)
