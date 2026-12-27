"""Testy edycji nut (core/edit.py) – logika edytora GUI."""
import copy

import pytest

from altextractor.core import edit
from altextractor.core.model import all_lyric_slots, parse_events


def _piece():
    return {
        "title": "Test", "voice": "A", "key": "g major", "time": "4/4",
        "measures": [
            {"n": 1, "events": [{"lily": "g'4", "syl": "Ho-"}, {"lily": "a'4", "syl": "di-"},
                                {"lily": "b'2", "syl": "e"}]},
            {"n": 2, "events": [{"lily": "e'4~", "syl": "Chri-"}, {"lily": "e'4"}, {"lily": "r2"}]},
            {"n": 3, "events": [{"lily": "R1"}]},
        ],
        "lyrics_extra_verses": [["2.", "A-", "B-", "C", "D"]],
    }


def lily(p, mi, ei):
    return p["measures"][mi]["events"][ei]["lily"]


def test_pitch_step_uses_key_signature():
    p = _piece()
    edit.pitch_step(p, 0, 0, +1)       # g' -> a'
    assert lily(p, 0, 0) == "a'4"
    edit.pitch_step(p, 0, 1, -1)       # a' -> g'
    edit.pitch_step(p, 0, 1, -1)       # g' -> fis' (G-dur)
    assert lily(p, 0, 1) == "fis'4"
    edit.pitch_step(p, 0, 2, +1)       # b' -> c''
    assert lily(p, 0, 2) == "c''2"


def test_alter_duration_dot():
    p = _piece()
    edit.pitch_alter(p, 0, 0, +1)
    assert lily(p, 0, 0) == "gis'4"
    edit.pitch_alter(p, 0, 0, -2)
    assert lily(p, 0, 0) == "ges'4"
    edit.set_duration(p, 0, 0, "4")   # klawisz 4 = ósemka
    assert lily(p, 0, 0) == "ges'8"
    edit.toggle_dot(p, 0, 0)
    assert lily(p, 0, 0) == "ges'8."
    edit.toggle_dot(p, 0, 0)
    assert lily(p, 0, 0) == "ges'8"


def test_rest_note_roundtrip_keeps_verses_with_notes():
    p = _piece()
    assert p["lyrics_extra_verses"][0][1:] == ["A-", "B-", "C", "D"]
    edit.to_rest(p, 0, 1)              # a'4 (B-) -> pauza
    assert lily(p, 0, 1) == "r4"
    assert "syl" not in p["measures"][0]["events"][1]
    assert p["lyrics_extra_verses"][0][1:] == ["A-", "C", "D"]
    edit.to_note(p, 0, 1)              # z powrotem nuta – wysokość z poprzedniej nuty
    assert lily(p, 0, 1) == "g'4"
    assert p["lyrics_extra_verses"][0][1:] == ["A-", "", "C", "D"]


def test_mrest_to_note_gets_full_bar():
    p = _piece()
    edit.to_note(p, 2, 0)
    assert lily(p, 2, 0) == "e'1"     # ostatnia nuta przed taktem: e'


def test_insert_delete_and_tie_slots():
    p = _piece()
    n0 = len(all_lyric_slots(p))
    edit.toggle_tie(p, 1, 0)           # zdejmij łuk: e'4 e'4 -> dwa miejsca na sylaby
    assert len(all_lyric_slots(p)) == n0 + 1
    assert p["lyrics_extra_verses"][0][1:] == ["A-", "B-", "C", "D", ""]
    k = edit.insert_after(p, 0, 0)
    assert k == 1 and lily(p, 0, 1) == "g'4"
    assert p["lyrics_extra_verses"][0][1:] == ["A-", "", "B-", "C", "D", ""]
    edit.delete_event(p, 0, 1)
    assert p["lyrics_extra_verses"][0][1:] == ["A-", "B-", "C", "D", ""]
    with pytest.raises(edit.EditError):
        edit.delete_event(p, 2, 0)


def test_syllables_and_paste():
    p = _piece()
    edit.set_syllable(p, 0, 2, "e,")
    assert p["measures"][0]["events"][2]["syl"] == "e,"
    edit.set_syllable(p, 0, 0, "X", verse=3)
    assert p["lyrics_extra_verses"][1][0] == "3." and p["lyrics_extra_verses"][1][1] == "X"
    assert edit.get_syllable(p, 0, 0, verse=3) == "X"
    n = edit.paste_lyrics(p, "Glo-ri-a in", verse=1)
    assert n == 4
    syl = [e.get("syl") for m in p["measures"] for e in m["events"]]
    assert syl[:4] == ["Glo-", "ri-", "a", "in"]
    with pytest.raises(edit.EditError):
        edit.set_syllable(p, 1, 2, "x")   # pauza


def test_after_edit_and_approve_clear_flags():
    p = _piece()
    p["measures"][0]["flags"] = ["Odczyt: system 1 – sprawdź takty"]
    p["measures"][0]["confidence"] = "low"
    edit.set_duration(p, 0, 0, "2")   # suma 5/4 -> twarda flaga mimo edycji
    edit.after_edit(p, 0)
    assert p["measures"][0]["confidence"] == "low"
    assert any("suma" in f for f in p["measures"][0]["flags"])
    assert not any(f.startswith("Odczyt:") for f in p["measures"][0]["flags"])
    edit.set_duration(p, 0, 0, "3")
    edit.after_edit(p, 0)
    assert p["measures"][0]["flags"] == [] and p["measures"][0]["confidence"] == "high"
    # zatwierdzenie taktu z miękką flagą (zakres)
    q = _piece()
    q["measures"][1]["events"][0]["lily"] = "e4~"   # e3 – poza zakresem altu
    q["measures"][1]["events"][1]["lily"] = "e4"
    from altextractor.core.validate import validate_piece
    validate_piece(q, "A")
    assert q["measures"][1]["flags"]
    edit.approve_measure(q, 1)
    assert q["measures"][1]["flags"] == [] and q["measures"][1]["confidence"] == "high"


def test_events_still_parse_after_edits():
    p = _piece()
    for fn in (lambda: edit.pitch_step(p, 0, 0, 1), lambda: edit.set_duration(p, 1, 2, "2"),
               lambda: edit.toggle_tie(p, 1, 0), lambda: edit.pitch_octave(p, 0, 2, 1)):
        fn()
    for m in p["measures"]:
        parse_events(m["events"])
