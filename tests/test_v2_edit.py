"""Wersja 2: łuki, dwudźwięki, klucz, tonacja, powtórki, układ głosów, projekty wielostronicowe."""
import json
import re

import pytest
from music21 import chord as m21chord, clef, converter, meter, note, spanner, stream

from altextractor.core import edit
from altextractor.core.extract_voice import detect_layout, score_lines, score_to_piece, tidy_arcs
from altextractor.core.form_expand import expand
from altextractor.core.model import pitch_to_midi


def P(*measures, **kw):
    ms = [{"n": k + 1, "events": [{"lily": x} for x in re.findall(r"<[^>]*>\S*|\S+", m)]}
          for k, m in enumerate(measures)]
    ms[0].update(key=kw.pop("key", "c major"), time=kw.pop("time", "4/4"))
    return {"title": "Test", "voice": "A", "form": {}, "measures": ms, **kw}


def L(piece, mi=None):
    ms = piece["measures"] if mi is None else [piece["measures"][mi]]
    return " | ".join(" ".join(e["lily"] for e in m["events"]) for m in ms)


# ------------------------------------------------------------------ łuki
def test_arc_key_picks_tie_or_slur():
    p = P("e'4 e'4 g'2")
    edit.toggle_arc(p, 0, 0)
    assert L(p) == "e'4~ e'4 g'2"
    edit.toggle_arc(p, 0, 1)
    assert L(p) == "e'4~ e'4( g'2)"
    edit.toggle_arc(p, 0, 1)
    edit.toggle_arc(p, 0, 0)
    assert L(p) == "e'4 e'4 g'2"


def test_slur_extends_across_barline_and_is_removed():
    p = P("c'4 d'4 e'4 f'4", "g'2 r2")
    edit.slur_extend(p, 0, 1)
    edit.slur_extend(p, 0, 2)
    edit.slur_extend(p, 0, 2)
    assert edit.slurs(p) == [((0, 1), (0, 2)), ((0, 2), (1, 0))]
    with pytest.raises(edit.EditError):
        edit.slur_extend(p, 0, 2)          # dalej jest pauza
    edit.slur_remove(p, 0, 3)
    assert edit.slurs(p) == [((0, 1), (0, 2))]


def test_new_slur_inside_old_one_splits_it():
    p = P("c'4( d'4 e'4 f'4)")
    edit.slur_extend(p, 0, 1)
    assert edit.slurs(p) == [((0, 0), (0, 1)), ((0, 1), (0, 2))]


def test_tidy_arcs():
    p = P("e'4~ g'4 c'4( c'4)", "d'4( r4 e'4) f'4")
    tidy_arcs(p)
    assert L(p, 0) == "e'4( g'4) c'4~ c'4"
    q = P("d'4) e'4 f'2(")
    tidy_arcs(q)
    assert L(q) == "d'4 e'4 f'2"


# ------------------------------------------------------------------ dwudźwięki
def test_pick_chord_notes():
    p = P("<d' f'>4( g'4) <c' e'>2")
    edit.pick_chord_note(p, 0, 0, "upper")
    assert L(p) == "f'4( g'4) <c' e'>2"
    assert edit.pick_all_chords(p, "lower") == 1
    assert L(p) == "f'4( g'4) c'2"
    with pytest.raises(edit.EditError):
        edit.pick_chord_note(p, 0, 0, "lower")


# ------------------------------------------------------------------ klucz, tonacja
def test_clef_misread_keeps_staff_places():
    p = P("e'4 fis'4 g'2", key="g major", clef="treble")
    edit.change_clef(p, "bass", 0, 0, "treble")
    assert L(p) == "g,4 a,4 b,2" and p["clef"] == "bass"
    edit.change_clef(p, "treble", 0, 0, "bass")
    assert L(p) == "e'4 fis'4 g'2"


def test_clef_notation_only_keeps_sound():
    p = P("e'4 f'4 g'2", clef="treble")
    edit.change_clef(p, "treble_8", 0, 0, "treble", misread=False)
    assert L(p) == "e'4 f'4 g'2" and p["clef"] == "treble_8"


def test_key_misread_changes_only_plain_notes_in_range():
    p = P("f'4 fis'4 b'2", "f'1", "f'1")
    edit.change_key(p, "f major", 0, 1)
    assert L(p) == "f'4 fis'4 bes'2 | f'1 | f'1"
    assert [m.get("key") for m in p["measures"]] == ["f major", None, "c major"]
    q = P("f'4 b'4 c'2")
    edit.change_key(q, "d major", 0, 0, misread=False)
    assert L(q) == "f'4 b'4 c'2"


@pytest.mark.parametrize("key,direction,semis", [("d major", "nearest", 2), ("b major", "nearest", -1),
                                                 ("as major", "up", 8), ("g major", "down", -5)])
def test_transpose(key, direction, semis):
    p = P("c'4 e'4 fis'4 bes'4", "g'1")
    p["measures"][1]["key"] = "g major"
    p["measures"][1]["cues"] = [{"lily": "<c' e'>1"}]
    before = [pitch_to_midi(x) for x in ("c'", "e'", "fis'", "bes'")]
    assert edit.transpose(p, key, direction) == semis
    after = [pitch_to_midi(e["lily"].rstrip("0123456789.")) for e in p["measures"][0]["events"]]
    assert after == [x + semis for x in before]
    assert p["measures"][0]["key"] == key


def test_transpose_spelling():
    p = P("c'4 e'4 g'2")
    edit.transpose(p, "es major", "up")
    assert L(p) == "ees'4 g'4 bes'2"


# ------------------------------------------------------------------ powtórki
def test_repeat_marks_and_voltas():
    p = P(*["c'1"] * 8)
    edit.toggle_repeat_start(p, 1)
    edit.toggle_repeat_end(p, 4)
    assert p["form"]["repeats"] == [[2, 5]]
    edit.set_first_volta(p, 4)
    edit.set_second_volta_end(p, 6)
    assert p["form"]["repeats"] == [{"start": 2, "end": 7, "endings": [[5, 5], [6, 7]]}]
    order, warn = expand(p)
    assert [i + 1 for i in order] == [1, 2, 3, 4, 5, 2, 3, 4, 6, 7, 8] and not warn
    assert edit.repeat_marks(p) == ({1}, {4})
    edit.remove_voltas(p, 4)
    assert p["form"]["repeats"] == [[2, 5]]
    edit.toggle_repeat_end(p, 4)
    edit.toggle_repeat_start(p, 1)
    assert "repeats" not in p["form"]


def test_volta_needs_repeat_and_one_jump():
    p = P(*["c'1"] * 4)
    with pytest.raises(edit.EditError):
        edit.set_first_volta(p, 1)
    edit.toggle_sign(p, 1, "segno")
    edit.toggle_sign(p, 3, "ds_at")
    edit.toggle_sign(p, 3, "dc_at")
    assert p["form"] == {"segno": 2, "dc_at": 4}


def test_claude_voltas_become_endings():
    from altextractor.hybrid.json_import import normalize
    p = P(*["c'1"] * 5)
    p["form"] = {"repeats": [[1, 3]], "voltas": [{"number": 1, "measures": [3, 3]}, {"number": 2, "measures": [4, 5]}],
                 "segno": None}
    q = normalize(p)
    assert q["form"] == {"repeats": [{"start": 1, "end": 5, "endings": [[3, 3], [4, 5]]}]}
    assert [i + 1 for i in expand(q)[0]] == [1, 2, 3, 1, 2, 4, 5]


def test_form_survives_many_pages():
    from altextractor.omr.pipeline import merge_pieces
    a, b = P(*["c'1"] * 4), P(*["d'1"] * 3)
    a["form"] = {"repeats": [{"start": 2, "end": None}], "segno": 3}
    b["form"] = {"repeats": [{"start": None, "end": 2}], "fine": 3}
    m = merge_pieces([a, b], "x", "A")
    assert m["form"] == {"repeats": [[2, 6]], "segno": 3, "fine": 7}


# ------------------------------------------------------------------ układ głosów
def staff(kind, lines, n=4, name=""):
    """Pięciolinia: kind G/F/T, lines = lista wysokości (1 = jedna linia, 2 = dwie warstwy)."""
    p = stream.Part()
    p.partName = name
    for k in range(n):
        m = stream.Measure(number=k + 1)
        if k == 0:
            m.insert(0, {"G": clef.TrebleClef, "F": clef.BassClef, "T": clef.Treble8vbClef}[kind]())
        for i, pit in enumerate(lines):
            v = stream.Voice(id=str(i + 1))
            v.append(note.Note(pit, quarterLength=4.0))
            m.insert(0, v)
        p.append(m)
    return p


def score(*parts):
    s = stream.Score()
    for p in parts:
        s.insert(0, p)
    return s


SA, TB = ("G", ["A4", "E4"]), ("F", ["C4", "F3"])


@pytest.mark.parametrize("staves,alt,desc", [
    ([SA, TB], (0, "lower"), "SA + TB"),
    ([SA, TB, ("G", ["C5", "G4"]), ("F", ["E3", "C3"])], (0, "lower"), "akompaniament"),            # chór + organy
    ([("G", ["C5"]), ("G", ["E4"]), ("F", ["C4"]), ("F", ["F3"])], (1, "all"), "4 osobne"),          # S A T B
    ([("G", ["C5"]), ("G", ["E4"]), ("T", ["C4"]), ("F", ["F3"])], (1, "all"), "4 osobne"),          # tenor z ósemką
    ([("G", ["D5"]), SA, TB], (1, "lower"), "solista"),                                              # solo + SA + TB
    ([("G", ["D5"]), ("G", ["C5"]), ("G", ["E4"]), ("F", ["C4"]), ("F", ["F3"])], (2, "all"), "solo"),  # solo S A T B
    ([("G", ["C5"]), ("G", ["E4"]), TB], (1, "all"), "S, A, TB"),
    ([("G", ["C5"]), ("G", ["E4"]), ("F", ["C4"]), ("F", ["F3"]), SA, TB], (1, "all"), "akompaniament"),
    ([("F", ["C3"]), SA, TB], (1, "lower"), "SA + TB"),                                              # solo basowe
])
def test_layout_by_clefs(staves, alt, desc):
    lay = detect_layout(score(*[staff(k, ls) for k, ls in staves]))
    assert (lay.sources["A"].staff, lay.sources["A"].position) == alt, lay.description
    assert desc in lay.description


def test_choir_written_on_piano_template():
    s = score(staff(*SA, name="Piano"), staff(*TB, name="Piano"))
    piece, warn = score_to_piece(s, "A")
    assert L(piece, 0) == "e'1" and any("niepewny" in w for w in warn)
    # prawdziwy akompaniament obok nazwanego chóru nadal jest pomijany
    s = score(staff(*SA, name="Choir"), staff(*TB), staff("G", ["C5"], name="Piano"), staff("F", ["C3"], name="Piano"))
    assert detect_layout(s).sources["A"].staff == 0


def test_lines_can_replace_the_voice():
    s = score(staff(*SA), staff(*TB))
    piece, _ = score_to_piece(s, "A")
    lines = score_lines(s, "A")
    assert [(x["staff"], x["position"], x["default"]) for x in lines][:2] == [(0, "upper", False), (0, "lower", True)]
    tenor = next(x for x in lines if (x["staff"], x["position"]) == (1, "upper"))
    assert edit.replace_measures(piece, 1, tenor["measures"][1:3]) == 2
    assert L(piece) == "e'1 | c'1 | c'1 | e'1"
    json.dumps(piece)


def test_slurs_are_imported_and_exported(tmp_path):
    p = stream.Part()
    m = stream.Measure(number=1)
    ns = [note.Note(x, quarterLength=1.0) for x in ("E4", "G4", "A4", "G4")]
    m.append(ns)
    p.append(m)
    p.insert(0, spanner.Slur(ns[0], ns[2]))
    piece, _ = score_to_piece(score(p), "S")
    assert L(piece) == "e'4( g'4 a'4) g'4"
    from altextractor.core.musicxml_io import piece_to_musicxml
    out = tmp_path / "x.musicxml"
    piece_to_musicxml(piece, out)
    back = converter.parse(str(out))
    assert len(list(back.recurse().getElementsByClass("Slur"))) == 1


# ------------------------------------------------------------------ gubione półnuty i całe nuty
def two_voices(up, down, sig="4/4", stems=True, cl=clef.TrebleClef):
    """Takt z dwiema warstwami; pozycje podane wprost: [(początek, wartość, wysokości)]."""
    m = stream.Measure(number=1)
    m.insert(0, cl())
    m.insert(0, meter.TimeSignature(sig))
    for k, evs in enumerate((up, down)):
        v = stream.Voice(id=str(k + 1))
        for on, q, ps in evs:
            el = note.Rest(quarterLength=q) if ps is None else note.Note(ps, quarterLength=q) if isinstance(ps, str) \
                else m21chord.Chord(ps, quarterLength=q)
            if ps is not None and stems and isinstance(ps, str):
                el.stemDirection = "up" if k == 0 else "down"
            v.insert(on, el)
        m.insert(0, v)
    return m


def one_staff(*measures, sig="4/4"):
    p = stream.Part()
    for k, m in enumerate(measures):
        m.number = k + 1
        p.append(m)
    return p


def sa(m, voice):
    piece, _ = score_to_piece(score(one_staff(m), staff("F", ["C3", "G2"], n=1)), voice)
    return L(piece), piece["measures"][0].get("flags") or []


def test_shared_stem_or_whole_note_gives_both_voices():
    # pierwszy dźwięk obu głosów zapisany jako jeden akord w górnej warstwie
    m = lambda: two_voices([(0, 2, ["E4", "G4"]), (2, 2, "A4")], [(2, 2, "F4")])
    assert sa(m(), "A") == ("e'2 f'2", []) and sa(m(), "S") == ("g'2 a'2", [])
    # …albo w dolnej
    m = lambda: two_voices([(1, 3, "A4")], [(0, 1, ["E4", "G4"]), (1, 3, "F4")])
    assert sa(m(), "A")[0] == "e'4 f'2." and sa(m(), "S")[0] == "g'4 a'2."


def test_real_rest_stays_and_lost_note_is_flagged():
    # drugi głos ma zapisaną pauzę: akord to dwudźwięk w alcie, zostaje cały
    m = two_voices([(0, 2, None), (2, 2, "A4")], [(0, 2, ["C4", "E4"]), (2, 2, "F4")])
    assert sa(m, "A") == ("<c' e'>2 f'2", [])
    # ani nuty, ani pauzy: pauza w odczycie, ale z ostrzeżeniem
    ev, flags = sa(two_voices([(0, 2, "G4"), (2, 2, "A4")], [(2, 2, "F4")]), "A")
    assert ev == "r2 f'2" and any("mogła zginąć nuta" in f for f in flags)


def test_layers_on_own_staff_are_merged():
    m = two_voices([(0, 2, "E4"), (2, 2, "F4")], [(0, 2, "C4")])
    alto = staff("G", ["E4"], n=8)
    old = list(alto.getElementsByClass("Measure"))[3]
    m.number = 4
    alto.replace(old, m)
    piece, _ = score_to_piece(score(staff("G", ["C5"], n=8), alto, staff("F", ["C4"], n=8), staff("F", ["F3"], n=8)), "A")
    assert L(piece, 3) == "<c' e'>2 f'2" and L(piece, 0) == "e'1"


def test_whole_note_read_instead_of_half_is_repaired():
    from altextractor.omr.rhythm_fix import fix_score
    # tenor: półnuta odczytana jako cała, więc reszta taktu przesunęła się o dwie miary
    bad = two_voices([(0, 4, "B3"), (4, 2, "B3")], [(0, 1, "G3"), (1, 1, "F3"), (4, 1, "E3"), (5, 1, "D3")])
    s = score(staff(*SA, n=3), one_staff(two_voices([(0, 4, "B3")], [(0, 4, "G3")]), bad,
                                         two_voices([(0, 4, "B3")], [(0, 4, "G3")])))
    assert fix_score(s) == 1
    piece, _ = score_to_piece(s, "B")
    assert L(piece, 1) == "g4 f4 e4 d4" and any("poprawiono wartość" in f for f in piece["measures"][1]["flags"])


def test_false_barline_is_joined():
    from altextractor.omr.rhythm_fix import fix_score
    whole = lambda: two_voices([(0, 4, "G4")], [(0, 4, "E4")])
    a = two_voices([(0, 4, "G4")], [(0, 4, "C4")])
    b = two_voices([(0, 1, "E4"), (1, 1, "D4")], [(0, 1, "C4"), (1, 1, "B3")])
    F = clef.BassClef
    tb = lambda: one_staff(two_voices([(0, 4, "C4")], [(0, 4, "F3")], cl=F),
                           two_voices([(0, 2, "C4"), (2, 1, "C4"), (3, 1, "D4")], [(0, 4, "F3")], cl=F),
                           two_voices([(0, 4, "C4")], [(0, 4, "F3")], cl=F))
    s = score(one_staff(whole(), a, b, whole()), tb(), tb())
    assert fix_score(s) == 1
    piece, _ = score_to_piece(s, "A")
    assert L(piece) == "e'1 | c'2 c'4 b4 | e'1" and [m["n"] for m in piece["measures"]] == [1, 2, 3]


def test_ambiguous_repair_is_not_guessed():
    from altextractor.omr.rhythm_fix import fix_score
    # niepełny takt można dokleić do poprzedniego albo następnego – inne linie nie rozstrzygają
    whole = lambda: two_voices([(0, 4, "G4")], [(0, 4, "E4")])
    b = two_voices([(0, 1, "E4"), (1, 1, "D4")], [(0, 1, "C4"), (1, 1, "B3")])
    s = score(one_staff(whole(), whole(), b, whole()), staff(*TB, n=3), staff(*TB, n=3))
    assert fix_score(s) == 0


def test_correct_measures_are_left_alone():
    from altextractor.omr.rhythm_fix import fix_score
    s = score(staff(*SA), staff(*TB))
    assert fix_score(s) == 0
    # wszystkie pięciolinie tak samo „za długie” – to raczej metrum, nie nuty
    s = score(*[one_staff(*[two_voices([(0, 4, "G4"), (4, 2, "G4")], [(0, 6, "E4")]) for _ in range(3)]) for _ in "ab"])
    assert fix_score(s) == 0


# ------------------------------------------------------------------ projekty
def test_foreign_piece_is_put_aside(tmp_path):
    from altextractor.core.project import Project
    pr = Project(str(tmp_path), "Nowy")
    pr.work.mkdir()
    pr.save_piece(P("c'1"))
    assert pr.quarantine_foreign_piece().name == "piece_z_innego_utworu.json"
    assert not pr.has_piece()
    pr.save_piece(P("c'1"), original=True)
    assert pr.quarantine_foreign_piece() is None and pr.has_piece()
