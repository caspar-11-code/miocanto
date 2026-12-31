"""Dodatki do czytnika homr: naprawa rytmu z dalszych propozycji i zaznaczanie taktów, których czytnik nie był pewny."""
import importlib.util
import json
from fractions import Fraction
from types import SimpleNamespace

import numpy as np
import pytest
from music21 import converter

from altextractor.core.extract_voice import score_to_piece
from altextractor.core.validate import DOUBT, adopt_clean, validate_piece
from altextractor.omr import base, doubts
from altextractor.omr.rhythm_fix import count_changed
from tests.test_v2_edit import SA, TB, P, score, staff

spec = importlib.util.spec_from_file_location("homr_reader", base.READER)
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)

WORDS = ["barline", "timeSignature/4", "note_1", "note_2", "note_2.", "note_4", "note_4.", "note_8", "rest_4", "rest_2", "note_0"]
T = R.Tokens({w: i for i, w in enumerate(WORDS)})


def sym(rhythm, pos="upper", pitch="F4", second=None, gap=1.0, sure=9.0):
    """Znak odczytany jako `rhythm`; `second` to druga propozycja czytnika, gorsza o `gap`."""
    z = np.zeros(len(WORDS))
    z[T.index[rhythm]] = sure
    if second:
        z[T.index[second]] = sure - gap
    other = np.array([sure, 0.0, 0.0])
    return SimpleNamespace(rhythm=rhythm, position=pos, pitch=pitch, lift="",
                           logits={"rhythm": z, "pitch": other, "lift": other, "position": other})


def bar(*groups, length=R.WHOLE):
    return R.Bar([g if isinstance(g, list) else [g] for g in groups], T, length)


@pytest.mark.parametrize("token, length", [("note_1", 768), ("note_4.", 288), ("rest_8", 96), ("note_12", 64), ("note_0", 0),
                                           ("note_4G", 0), ("barline", 0)])
def test_lengths(token, length):
    assert R.duration(token) == length


def test_measure_that_fits_is_never_touched():
    good = bar(*[sym("note_4", second="note_2", gap=0.01) for _ in range(4)])
    assert good.fits() and R.repair_page([[bar(sym("note_1")), good, bar(sym("note_1"))]]) == []


def test_second_proposal_repairs_the_rhythm():
    b = bar(sym("note_2"), sym("note_4"), sym("note_2", second="note_4"))
    page = [[bar(sym("note_1")), b, bar(sym("note_1"))]]
    [(which, r)] = R.repair_page(page)
    assert which is b and [T.name[int(i)] for i in r] == ["note_2", "note_4", "note_4"]
    b.apply(r)
    assert b.fits() and b.moved == [[576, 192, "F4", ""]]


def test_unlikely_proposal_is_not_used():
    b = bar(sym("note_2"), sym("note_4"), sym("note_2", second="note_4", gap=R.PRICE + 1))
    assert b.repair() is None


def test_two_voices_must_both_fill_the_measure():
    up, low = [sym("note_4") for _ in range(4)], [sym("note_2", "lower"), sym("note_4", "lower", second="note_2")]
    b = bar([up[0], low[0]], up[1], [up[2], low[1]], up[3])
    assert not b.fits()
    r = b.repair()
    assert r is not None and b.fits(r)
    b.apply(r)
    assert b.moved == [[384, 384, "F4", ""]], "zmiana dotyczy tylko dolnego głosu"


def test_shared_rest_is_not_a_hole():
    assert bar([sym("note_2"), sym("note_2", "lower")], sym("rest_2")).fits()


def test_pickup_is_left_alone():
    pickup = [bar(sym("note_4", second="note_1", gap=0.1)) for _ in range(2)]
    full = [bar(sym("note_1")) for _ in range(2)]
    assert R.repair_page([[pickup[0], full[0]], [pickup[1], full[1]]]) == []


def test_doubt_grows_with_hesitation_and_wrong_rhythm():
    sure = R.doubt(R.features(bar(*[sym("note_4") for _ in range(4)])))
    shaky = R.doubt(R.features(bar(*[sym("note_4", second="note_2", gap=0.1) for _ in range(4)])))
    wrong = R.doubt(R.features(bar(*[sym("note_4") for _ in range(3)])))
    assert 0 <= sure < shaky < 1 and sure < wrong < 1


# ---------------------------------------------------------------- z opisu do ostrzeżeń
@pytest.fixture
def read(tmp_path):
    """Nuty zapisane tak jak po odczycie, z opisem czytnika obok."""
    mx = tmp_path / "strona_01.homr.musicxml"
    score(staff(*SA), staff(*TB)).write("musicxml", fp=str(mx))
    n = len(converter.parse(str(mx)).parts[0].getElementsByClass("Measure"))

    def run(voice="A", rows=None, text=None):
        if rows is not None or text is not None:
            part = [None] * n
            for k, row in (rows or {}).items():
                part[k] = {"doubt": 0.1, "fixed": [], "moved": [], "f": [], **row}
            doubts.sidecar(mx).write_text(text if text is not None else json.dumps({"parts": [part, [None] * n]}), encoding="utf-8")
        sc = converter.parse(str(mx))
        doubts.tag_doubts(sc, mx)
        piece, _ = score_to_piece(sc, voice, str(mx))
        doubts.flag_doubts(piece)
        return piece
    return run


def flags(piece):
    return {k: m["flags"] for k, m in enumerate(piece["measures"]) if m.get("flags")}


def test_doubtful_measure_is_marked_without_changing_notes(read):
    plain = read()
    marked = read(rows={1: {"doubt": 0.8}, 2: {"doubt": 0.4}})
    assert [m["events"] for m in plain["measures"]] == [m["events"] for m in marked["measures"]]
    assert DOUBT in marked["measures"][1]["flags"] and marked["measures"][1]["confidence"] != "high"
    assert flags(marked).keys() - flags(plain).keys() == {1}, "poniżej progu bez oznaczenia"


def test_repair_is_marked_only_in_the_voice_it_concerns(read):
    alto = read("A")["measures"][1]["events"][0]
    from altextractor.core.model import parse_events
    ev = parse_events([alto])[0]
    pc = {v: k for k, v in doubts.STEPS.items()}
    midi = ev.midis[0] % 12
    name, lift = (pc[midi], "") if midi in pc else (pc[midi - 1], "#")
    row = {1: {"fixed": [["note_2", "note_4"]], "moved": [[0, int(ev.dur * 192), f"{name}4", lift]]}}
    a, s = read("A", row), read("S", row)
    assert any("półnuta → ćwierćnuta" in f for f in a["measures"][1]["flags"]) and count_changed(a) == 1
    assert not any("→" in f for f in s["measures"][1].get("flags") or [])


def test_unclear_repair_is_marked_in_both_voices(read):
    row = {1: {"fixed": [["note_2", "note_4"], ["rest_4", "rest_8"]], "moved": [[700, 5, "", ""]]}}
    for v in "SA":
        assert doubts.REPAIRED in read(v, row)["measures"][1]["flags"]


@pytest.mark.parametrize("text", ["", "{", "[]", '{"parts": [[null]]}'])
def test_missing_or_damaged_description_changes_nothing(read, text):
    plain = read()
    assert read(text=text)["measures"] == plain["measures"]


def test_checked_measure_is_not_marked_again():
    p = P("c'1", "d'1")
    p["measures"][0].update(doubt=0.9, checked=True)
    p["measures"][1].update(doubt=0.9, flags=["Odczyt: inna uwaga"])
    assert doubts.flag_doubts(p) == 0


def test_second_look_accepts_a_measure_marked_only_by_hesitation():
    first, second = P("f'1", "c'4 d'4 e'4", "f'1"), P("f'1", "c'4 d'4 e'4 f'4", "f'1")
    validate_piece(first, "A")
    second["measures"][1].update(doubt=0.7, flags=[DOUBT])
    assert adopt_clean(first, second, [(0, 0), (1, 1), (2, 2)]) == 1
    assert len(first["measures"][1]["events"]) == 4 and first["measures"][1]["doubt"] == 0.7


def test_repair_text():
    assert "półnuta → ćwierćnuta" in doubts.repair_text([["note_2", "note_4"]] * 2)
    assert doubts.repair_text([["note_2", "note_4"], ["note_8", "note_4"]]) == doubts.REPAIRED
    assert doubts.repair_text([["rest_4", "rest_8"]]) == doubts.REPAIRED
    assert doubts._moved([[96, 192, "F4", "#"]]) == [(Fraction(1, 2), Fraction(1), 6)]


def test_reading_goes_on_without_our_reader(monkeypatch, tmp_path):
    monkeypatch.setattr(base, "READER", tmp_path / "nie_ma.py")
    monkeypatch.setattr(base, "bundled_python", lambda: "python.exe")
    cmd, _ = base.HomrEngine().command()
    assert cmd[-2] == "-c" and "homr.main" in cmd[-1]


# ---------------------------------------------------------------- przerwany odczyt
def test_finished_pages_are_not_read_again(tmp_path):
    from altextractor.omr.pipeline import _already_read
    out = tmp_path / "homr"
    assert _already_read(out, tmp_path / "strona_01.png", "homr") == []
    out.mkdir()
    for n in ("strona_01.homr.musicxml", "strona_01.homr.json", "strona_01.rzedy.homr.musicxml", "strona_02.audiveris1.mxl"):
        (out / n).write_text("x", encoding="utf-8")
    assert [p.name for p in _already_read(out, tmp_path / "strona_01.png", "homr")] == ["strona_01.homr.musicxml"]
    assert _already_read(out, tmp_path / "strona_02.png", "audiveris") == [], "bez głównego pliku zapis był przerwany"
