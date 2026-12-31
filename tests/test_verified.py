"""Kartoteka sprawdzonych stron: co jest odkładane, kiedy i co z tego liczy egzamin."""
import copy
import json
from types import SimpleNamespace

import pytest

from altextractor.core import edit
from altextractor.core import verified as V
from altextractor.core.project import create_project
from tests.test_learning import first_note, misread, truth


@pytest.fixture
def proj(tmp_path):
    """Odczytany utwór ze zdjęcia: dwie strony, błąd w trzecim takcie, oznaczenia w trzecim i piątym."""
    photo = tmp_path / "strona.png"
    photo.write_bytes(b"obraz")
    p = create_project("Kolęda", "A", [photo], folder=tmp_path / "Kolęda")
    piece = misread(truth(), 2)
    half = len(piece["measures"]) // 2
    for k, m in enumerate(piece["measures"]):
        m["page"], m["flags"] = 1 if k < half else 2, []
    for k in (2, 4):
        piece["measures"][k]["flags"] = ["Odczyt: sprawdź"]
    p.kind, p.engine, p.status = "images", "homr", "odczytany"
    p.save_piece(piece, original=True)
    p.save()
    p.half = half
    return p


def change(proj, fn):
    piece = proj.load_piece()
    fn(piece)
    proj.save_piece(piece)


def approve(*ks):
    def fn(piece):
        for k in ks:
            piece["measures"][k].update(checked=True, flags=[])
    return fn


def saved(proj):
    return json.loads(V.record_path(proj.work, "A").read_text(encoding="utf-8"))


def test_nothing_is_kept_until_someone_checks(proj):
    assert not V.keep_verified(proj)
    change(proj, approve(0, 1, 2))
    assert not V.keep_verified(proj), "kilka taktów to jeszcze nie strona"
    assert not V.record_path(proj.work, "A").exists()


def test_whole_page_is_kept_with_reading_and_correction(proj):
    change(proj, lambda p: edit.pitch_step(p, 2, first_note(p, 2), -1))
    change(proj, approve(*range(proj.half)))
    assert V.keep_verified(proj)
    r = saved(proj)
    assert r["pages"] == {"1": V.WHOLE} and r["sources"] == ["strona.png"] and r["voice"] == "A"
    assert r["read"]["measures"][2] != r["approved"]["measures"][2]
    rows = V.score_reading(r["approved"], r["pages"], r["read"])
    assert len(rows) == proj.half, "druga strona nie jest sprawdzona, więc się nie liczy"
    assert [x["measure"] for x in rows if not x["ok"]] == [2] and rows[2]["warned"]
    assert [x["measure"] for x in rows if x["ok"] and x["warned"]] == [4]


def test_recording_with_all_marks_settled_is_weaker_proof(proj):
    change(proj, approve(2, 4))
    assert not V.keep_verified(proj), "bez nagrania nie wiadomo, czy praca jest skończona"
    proj.status = "wygenerowany"
    assert V.keep_verified(proj)
    r = saved(proj)
    assert r["pages"] == {"1": V.USED, "2": V.USED}
    assert sum(x["sure"] for x in V.score_reading(r["approved"], r["pages"], r["read"])) == 2


def test_later_correction_updates_and_weaker_reading_does_not(proj):
    change(proj, approve(*range(len(proj.load_piece()["measures"]))))
    assert V.keep_verified(proj) and saved(proj)["pages"] == {"1": V.WHOLE, "2": V.WHOLE}
    change(proj, lambda p: edit.pitch_step(p, 6, first_note(p, 6), 1))         # pomyłka znaleziona na próbie
    assert V.keep_verified(proj)
    kept = saved(proj)
    assert kept["approved"] == proj.load_piece()
    again = misread(truth(), 1)                                                   # nowy odczyt tych samych zdjęć
    proj.save_piece(again, original=True)
    proj.status = "wygenerowany"
    V.keep_verified(proj)
    assert saved(proj) == kept, "samo nagranie nie zastępuje sprawdzenia takt po takcie"


def test_digital_files_and_damaged_records_are_ignored(proj):
    change(proj, approve(*range(proj.half)))
    proj.kind = "digital"
    assert not V.keep_verified(proj)
    proj.kind = "images"
    V.record_path(proj.work, "A").write_text("{", encoding="utf-8")
    assert V.records([proj.dir]) == []
    assert V.keep_verified(proj) and len(V.records([proj.dir])) == 1


def test_measure_added_by_hand_belongs_to_its_page():
    piece = {"measures": [{"page": 1, "checked": True}, {"checked": True}, {"page": 2}]}
    assert V.pages_of(piece) == [1, 1, 2] and V.grade_pages(piece, False) == {"1": V.WHOLE}


def test_lost_measure_counts_as_a_silent_error():
    good = truth()
    short = copy.deepcopy(good)
    del short["measures"][5]
    bad = [r for r in V.score_reading(good, {"1": V.WHOLE}, short) if not r["ok"]]
    assert any(r["lost"] and not r["warned"] for r in bad)


def test_new_reading_first_puts_the_old_one_away(proj, monkeypatch):
    from altextractor.core import importer
    from altextractor.omr import pipeline
    change(proj, approve(*range(proj.half)))
    monkeypatch.setattr(pipeline, "run_omr", lambda *_a, **_k: SimpleNamespace(
        piece=truth(), lines=[], warnings=[], engine="homr", pages=[]))
    monkeypatch.setattr(importer, "classify", lambda _s: "images")
    importer.import_project(proj, {"learn": False})
    assert not V.record_path(proj.work, "A").exists(), "wyłączone uczenie nic nie odkłada"
    proj.save_piece(proj.load_piece())
    change(proj, approve(*range(len(truth()["measures"]))))
    importer.import_project(proj, {"learn": True})
    assert V.record_path(proj.work, "A").exists()


def test_exam_reports_both_ways(proj, monkeypatch, capsys):
    import importlib.util
    import os
    from pathlib import Path

    from altextractor.omr import pipeline
    spec = importlib.util.spec_from_file_location("egzamin", Path(__file__).parent.parent / "scripts" / "egzamin.py")
    exam = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(exam)
    change(proj, lambda p: edit.pitch_step(p, 2, first_note(p, 2), -1))
    change(proj, approve(*range(proj.half)))
    V.keep_verified(proj)
    read = {"1": misread(truth(), 1), "0": misread(truth(), 1, 3)}
    monkeypatch.setattr(pipeline, "run_omr", lambda *_a, **_k: SimpleNamespace(piece=read[os.environ["MIOCANTO_REPAIR"]]))
    monkeypatch.setattr(exam.sys, "argv", ["egzamin.py", str(proj.dir)])
    monkeypatch.setenv("MIOCANTO_REPAIR", "1")
    assert exam.main() == 0
    out = capsys.readouterr().out
    assert "naprawione takty 1, popsute 0" in out and f"dobre {proj.half - 1}/{proj.half}" in out
