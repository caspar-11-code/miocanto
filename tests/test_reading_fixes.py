"""Poprawki odczytu zdjęć: rozdzielanie głosów na wspólnej pięciolinii i naprawa rytmu. Takty ułożone na potrzeby testu."""
from fractions import Fraction as F

from music21 import chord, clef, meter, note, stream

from altextractor.core.extract_voice import score_to_piece
from altextractor.core.model import iter_measures
from altextractor.core.validate import adopt_clean, is_broken, validate_piece
from altextractor.omr.rhythm_fix import drop_stray_time, fix_score


def layer(spec: str, k: int) -> stream.Voice:
    """„0:C5^:1 1:R:1” → warstwa; ^ laseczka w górę, v w dół."""
    v = stream.Voice(id=str(k))
    for tok in spec.split():
        on, name, dur = tok.split(":")
        stem = {"^": "up", "v": "down"}.get(name[-1])
        name = name.rstrip("^v")
        e = note.Rest() if name == "R" else chord.Chord(name.split("+")) if "+" in name else note.Note(name)
        e.duration.quarterLength = F(dur)
        if stem:
            e.stemDirection = stem
        v.insert(F(on), e)
    return v


def score(*staves: list[list[str]], time: str = "4/4") -> stream.Score:
    """Każda pięciolinia: lista taktów, każdy takt: lista warstw. Druga pięciolinia jest w kluczu basowym."""
    sc = stream.Score()
    for si, bars in enumerate(staves):
        p = stream.Part()
        for k, layers in enumerate(bars):
            m = stream.Measure(number=k + 1)
            if k == 0:
                m.insert(0, clef.BassClef() if si else clef.TrebleClef())
                m.insert(0, meter.TimeSignature(time))
            for i, spec in enumerate(layers):
                m.insert(0, layer(spec, i + 1))
            p.append(m)
        sc.insert(0, p)
    return sc


SA = ["0:E5^:1 1:E5^:1 2:D5^:1 3:C5^:1", "0:G4v:1 1:G4v:1 2:F4v:1 3:E4v:1"]
TB = ["0:C4^:1 1:C4^:1 2:B3^:1 3:G3^:1", "0:C3v:1 1:C3v:1 2:D3v:1 3:C3v:1"]


def alto(sc) -> list[list[tuple]]:
    piece = score_to_piece(sc, "A")[0]
    return [[(tuple(e.midis), e.dur) for e in mc.events] for mc in iter_measures(piece)], piece["measures"]


def test_stems_decide_when_there_are_three_layers():
    """Cała nuta sopranu trafiła do osobnej warstwy, a w pierwszej jest nuta-widmo: alt to laseczki w dół."""
    bars = [SA, ["0:G5v:4", "0:R:1/2 1/2:E4v:1/2 1:G4v:1/2 3/2:B4v:1/2 2:D5v:1 3:C5v:1/2 7/2:B4v:1/2", "0:E5^:4"], SA]
    got, ms = alto(score(bars, [TB] * 3))
    assert got[1] == [((), F(1, 2)), ((64,), F(1, 2)), ((67,), F(1, 2)), ((71,), F(1, 2)), ((74,), F(1)),
                      ((72,), F(1, 2)), ((71,), F(1, 2))]
    assert any("więcej nut" in f for f in ms[1]["flags"])


def test_pickup_of_the_solo_voice_is_a_rest_for_the_other():
    bars = [SA, ["0:R:3 3:G4:3/4 15/4:G4:1/4"], ["0:G4^:2 2:G4^:2", "0:R:4"], SA]
    got, ms = alto(score(bars, [TB] * 4))
    assert all(p == () for p, _d in got[1]) and all(p == () for p, _d in got[2])
    assert any("przyjęto pauzę" in f for f in ms[1]["flags"])


def test_single_line_stays_unison_when_both_voices_sing_next():
    got, ms = alto(score([SA, ["0:R:3 3:G4:1"], SA], [TB] * 3))
    assert got[1][-1] == ((67,), F(1))
    assert any("unisono" in f for f in ms[1]["flags"])


def test_note_from_another_register_becomes_the_shared_note():
    bars = [SA, ["0:G4^:1 1:R:1 2:C5^:1 3:B4^:1", "0:A5v:1 2:A4v:1 3:G4v:1"], SA]
    got, ms = alto(score(bars, [TB] * 3))
    assert got[1][0] == ((67,), F(1)) and any("rejestru" in f for f in ms[1]["flags"])


def test_last_note_over_a_common_rest_is_shortened():
    sa = ["0:R:1 1:A4^:3/4 7/4:A4^:1/4 2:A4^:1 3:R:1", "1:F4v:3/4 7/4:F4v:1/4 2:F4v:2"]
    tb = ["0:R:1 1:C4^:3/4 7/4:C4^:1/4 2:C4^:1 3:R:1", "1:F3v:3/4 7/4:F3v:1/4 2:F3v:1"]
    sc = score([SA, sa, SA], [TB, tb, TB])
    assert fix_score(sc) == 1
    got, ms = alto(sc)
    assert got[1][-2:] == [((65,), F(1)), ((), F(1))] and any("pozostałe głosy" in f for f in ms[1]["flags"])
    # bas trzyma nutę: nie wiadomo, kto ma rację, więc nic nie zmieniamy
    sc = score([SA, sa, SA], [TB, ["0:R:1 1:C4^:3/4 7/4:C4^:1/4 2:C4^:2", "1:F3v:3/4 7/4:F3v:1/4 2:F3v:2"], TB])
    assert fix_score(sc) == 0


def test_lost_rest_is_restored_from_the_other_staff():
    sc = score([SA, ["0:R:1 1:B4^:3/4 7/4:B4^:1/4", "1:G4v:3/4 7/4:G4v:1/4"], SA], [TB, ["0:R:3 3:G3:3/4 15/4:B3:1/4"], TB])
    assert fix_score(sc) == 1
    got, ms = alto(sc)
    assert sum(d for _p, d in got[1]) == 4 and got[1][-2:] == [((67,), F(3, 4)), ((67,), F(1, 4))]
    assert any("brakującą pauzę" in f for f in ms[1]["flags"])


def test_hole_in_a_measure_is_removed():
    sa = ["0:D5^:2 2:C5^:1 3:D5^:1 4:R:1", "0:F4v:1 2:G4v:1 3:F4v:1"]
    sc = score([SA, sa, SA], [TB, ["0:A3:2 3:D3:1 4:R:1"], TB])
    assert fix_score(sc) == 2
    got, _ms = alto(sc)
    assert got[1] == [((65,), F(1)), ((67,), F(1)), ((65,), F(1)), ((), F(1))]


def test_correct_score_is_left_alone():
    sc = score([SA] * 4, [TB] * 4)
    assert fix_score(sc) == 0 and not drop_stray_time(sc, "4/4")
    assert not any(m.get("flags") for m in alto(sc)[1])


def test_false_time_signature_at_the_top_of_a_page():
    def page():
        sc = score([SA] * 4, [TB] * 4, time="9/8")
        for p in sc.parts:
            list(p.getElementsByClass(stream.Measure))[2].insert(0, meter.TimeSignature("4/4"))
        return sc
    sc = page()
    assert drop_stray_time(sc, "4/4")
    assert [t.ratioString for t in sc.parts[0].recurse().getElementsByClass(meter.TimeSignature)] == ["4/4"]
    assert not drop_stray_time(page(), "3/4") and not drop_stray_time(page(), None)


def test_second_reading_replaces_only_broken_measures():
    def piece(*bars):
        return {"title": "", "voice": "A", "form": {}, "measures": [
            {"n": k + 1, **({"time": "4/4", "key": "c major"} if k == 0 else {}), "events": [{"lily": t} for t in b.split()]}
            for k, b in enumerate(bars)]}
    good = "c'4 d'4 e'4 f'4"
    first, second = piece(good, "g'4 a'4 g'4", good, good), piece(good, "g'4 a'4 g'4 f'4", "c'4 d'4 e'4 g'4", good)
    validate_piece(first), validate_piece(second)
    assert [is_broken(m) for m in first["measures"]] == [False, True, False, False]
    assert adopt_clean(first, second, [(k, k) for k in range(4)]) == 1
    assert [e["lily"] for e in first["measures"][1]["events"]] == ["g'4", "a'4", "g'4", "f'4"]
    assert "drugiego odczytu" in first["measures"][1]["flags"][0]
    assert [e["lily"] for e in first["measures"][2]["events"]] == good.split()


def test_reader_that_did_not_start_is_not_blamed_on_the_photo(tmp_path, monkeypatch):
    import pytest

    from altextractor.omr import pipeline
    from altextractor.omr.base import OMRResult

    class Engine:
        name = "homr"
        broken = True

        def recognize(self, *_a):
            return OMRResult(engine="homr", ok=False, error="x", broken=self.broken)
    monkeypatch.setattr(pipeline, "pick_engine", lambda _e: Engine())
    page = [pipeline.PageInfo(tmp_path / "a.png", tmp_path / "a.png")]
    with pytest.raises(RuntimeError, match="nie wina zdjęcia"):
        pipeline.run_omr([tmp_path / "a.png"], tmp_path, pages=page)
    Engine.broken = False
    with pytest.raises(RuntimeError, match="wyraźniejsze zdjęcie"):
        pipeline.run_omr([tmp_path / "a.png"], tmp_path, pages=page)
