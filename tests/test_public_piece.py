"""Cała droga na utworze, który jest w repozytorium: zdjęcie → odczyt → nuty zgodne z oryginałem → 4 pliki."""
from pathlib import Path

import pytest

from altextractor.core.model import iter_measures, load_piece
from altextractor.core.paths import default_settings
from tests._dane import PUBLIC


def _notes(piece):
    return [[(e.midis, float(e.dur)) for e in m.events] for m in iter_measures(piece)]


@pytest.mark.slow
def test_photo_is_read_like_the_original(tmp_path):
    from altextractor.core.importer import import_project
    from altextractor.core.project import create_project
    from altextractor.omr.base import ENGINES
    if not ENGINES["homr"].available():
        pytest.skip("homr niezainstalowany")
    st = {**default_settings(), "omr_engine": "homr"}
    proj = create_project("Silent Night", "A", [PUBLIC / "page1.jpg"], st, tmp_path / "Silent Night")
    res = import_project(proj, st, engine="homr")
    want = load_piece(PUBLIC / "reference.json")
    assert _notes(res.piece) == _notes(want)
    assert not [m["n"] for m in res.piece["measures"] if m.get("flags")]


@pytest.mark.slow
def test_files_from_public_piece(tmp_path):
    from altextractor.render.audio import media_duration
    from altextractor.render.generate import generate_outputs
    from altextractor.render.midi_writer import count_midi_notes
    st = {**default_settings(), "phone_film": False}         # filmy sprawdza test_film.py
    piece = load_piece(PUBLIC / "reference.json")
    rep = generate_outputs(piece, tmp_path, st)
    assert rep["ok"] and not rep["warnings"], (rep["checks"], rep["warnings"])
    # 12 taktów na 6/8 i jeden takt odliczania, ćwierćnuta z kropką = 46, na końcu wybrzmienie
    for key, factor in (("tempo", 1.0), ("wolno", st["slow_factor"])):
        want = 13 * 2 * 60 / 46 / factor + st["tail_s"]
        assert abs(media_duration(Path(rep["files"][key])) - want) <= 1.0, key
    assert count_midi_notes(rep["files"]["mid"]) == sum(len(m) for m in _notes(piece))
