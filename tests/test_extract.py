"""E2: import partytur cyfrowych i wyodrębnianie głosu."""
from pathlib import Path

import pytest
from music21 import chord, meter, note, stream, key as m21key, metadata

from altextractor.core.extract_voice import detect_layout, file_to_piece, score_to_piece
from altextractor.core.model import iter_measures, load_piece
from altextractor.core.musicxml_io import piece_to_musicxml

from tests._dane import PRIVATE, PUBLIC, REF


def _n(p, q=1.0, lyric=None, stem=None):
    x = note.Note(p, quarterLength=q)
    if lyric:
        x.lyric = lyric
    if stem:
        x.stemDirection = stem
    return x


def _measure(num, *voices, ts=None, ks=None):
    m = stream.Measure(number=num)
    if ts:
        m.insert(0, meter.TimeSignature(ts))
    if ks is not None:
        m.insert(0, m21key.KeySignature(ks))
    if len(voices) == 1:
        for e in voices[0]:
            m.append(e)
    else:
        for k, vs in enumerate(voices):
            v = stream.Voice(id=str(k + 1))
            for e in vs:
                v.append(e)
            m.insert(0, v)
    return m


def _part(name, measures):
    p = stream.Part()
    p.partName = name
    for m in measures:
        p.append(m)
    return p


def _score(*parts, title="Test"):
    s = stream.Score()
    s.insert(0, metadata.Metadata(title=title))
    for p in parts:
        s.insert(0, p)
    return s


def _alt_tokens(piece):
    return [[e["lily"] for e in m["events"]] for m in piece["measures"]]


def _write(tmp_path, sc, name="t.musicxml"):
    path = tmp_path / name
    sc.write("musicxml", fp=str(path))
    return path


def test_sa_tb_two_voices(tmp_path):
    sa = _part("Sopran Alt", [
        _measure(1, [_n("E5", 2, "Glo-", "up"), _n("D5", 2, "ri", "up")], [_n("C5", 2, stem="down"), _n("B4", 2, stem="down")],
                 ts="4/4", ks=0),
        _measure(2, [_n("C5", 4, "a", "up")], [_n("G4", 4, stem="down")]),
    ])
    tb = _part("Tenor Bas", [
        _measure(1, [_n("G3", 2), _n("G3", 2)], [_n("C3", 2), _n("G2", 2)], ts="4/4", ks=0),
        _measure(2, [_n("E3", 4)], [_n("C3", 4)]),
    ])
    path = _write(tmp_path, _score(sa, tb))
    piece, w = file_to_piece(path, "A")
    assert _alt_tokens(piece) == [["c''2", "b'2"], ["g'1"]]
    # tekst wspólny pod SA przypisany altowi
    assert [e.get("syl") for m in piece["measures"] for e in m["events"]] == ["Glo-", "ri", "a"]
    t, _ = file_to_piece(path, "T")
    assert _alt_tokens(t) == [["g2", "g2"], ["e1"]]
    b, _ = file_to_piece(path, "B")
    assert _alt_tokens(b)[0] == ["c2", "g,2"]


def test_four_staves_and_cues(tmp_path):
    parts = [
        _part("Soprano", [_measure(1, [_n("G5", 3)], ts="3/4"), _measure(2, [_n("E5", 3)])]),
        _part("Alto", [_measure(1, [note.Rest(quarterLength=3)], ts="3/4"), _measure(2, [_n("C5", 3)])]),
        _part("Tenor", [_measure(1, [_n("C4", 1.5), _n("G3", 0.5), _n("E3", 1)], ts="3/4"), _measure(2, [_n("G3", 3)])]),
        _part("Bass", [_measure(1, [_n("C3", 3)], ts="3/4"), _measure(2, [_n("C3", 3)])]),
    ]
    piece, _ = score_to_piece(_score(*parts), "A")
    assert _alt_tokens(piece) == [["R2."], ["c''2."]]
    cues = [c["lily"] for c in piece["measures"][0]["cues"]]
    assert cues[0].startswith("<") and len(cues) == 3   # S+T+B współbrzmienie w rytmie tenoru


def test_chords_and_divisi(tmp_path):
    sa = _part("SA", [_measure(1, [chord.Chord(["A4", "C5", "E5"], quarterLength=2), chord.Chord(["B4", "D5"], quarterLength=2)],
                               ts="4/4")])
    tb = _part("TB", [_measure(1, [chord.Chord(["C3", "G3"], quarterLength=4)], ts="4/4")])
    piece, _ = score_to_piece(_score(sa, tb), "A")
    assert _alt_tokens(piece) == [["<a' c''>2", "b'2"]]   # divisi: dwa dolne dźwięki


def test_solo_plus_choir(tmp_path):
    solo = _part("", [_measure(1, [_n("D5", 1), _n("E5", 1), _n("F5", 2)], ts="4/4"),
                      _measure(2, [note.Rest(quarterLength=4)])])
    sa = _part("", [_measure(1, [note.Rest(quarterLength=4)], [note.Rest(quarterLength=4)], ts="4/4"),
                    _measure(2, [_n("G5", 4)], [_n("B4", 4)])])
    tb = _part("", [_measure(1, [note.Rest(quarterLength=4)], [note.Rest(quarterLength=4)], ts="4/4"),
                    _measure(2, [_n("D4", 4)], [_n("G2", 4)])])
    sc = _score(solo, sa, tb)
    lay = detect_layout(sc)
    assert lay.solo == [0] and lay.sources["A"].staff == 1 and lay.sources["A"].position == "lower"
    piece, _ = score_to_piece(sc, "A")
    assert _alt_tokens(piece) == [["R1"], ["b'1"]]
    assert piece["measures"][0].get("note") == "śpiewa solista"
    assert [c["lily"] for c in piece["measures"][0]["cues"]] == ["d''4", "e''4", "f''2"]


def test_single_line_stems_up_means_alt_rests(tmp_path):
    sa = _part("SA", [
        _measure(1, [_n("C5", 2, stem="up"), _n("D5", 2, stem="up")], ts="4/4"),
        _measure(2, [_n("E5", 2), _n("C5", 2)], [_n("C5", 2), _n("A4", 2)]),
    ])
    tb = _part("TB", [_measure(1, [_n("C3", 4)], ts="4/4"), _measure(2, [_n("C3", 4)])])
    piece, _ = score_to_piece(_score(sa, tb), "A")
    assert _alt_tokens(piece)[0] == ["R1"]
    assert piece["measures"][0]["flags"]


@pytest.mark.parametrize("name", ["public", *(["bracia", "nocnej", "hodie"] if PRIVATE else [])])
def test_musicxml_roundtrip(tmp_path, name):
    ref = load_piece((PUBLIC if name == "public" else REF / name) / "reference.json")
    path = piece_to_musicxml(ref, tmp_path / f"{name}.musicxml")
    back, _ = file_to_piece(path, "A")
    a = list(iter_measures(ref))
    b = list(iter_measures(back))
    assert len(a) == len(b)
    for ma, mb in zip(a, b):
        pa = [(e.kind if e.kind != "mrest" else "rest", e.midis, e.dur) for e in ma.events]
        pb = [(e.kind if e.kind != "mrest" else "rest", e.midis, e.dur) for e in mb.events]
        # pauzy całotaktowe porównujemy jako jedną pauzę
        assert [x for x in pa if x[0] != "rest"] == [x for x in pb if x[0] != "rest"], ma.meas["n"]
        assert sum(x[2] for x in pa) == sum(x[2] for x in pb) or ma.meas["events"][0]["lily"].startswith("R")
    syl_a = [e.syl for mc in a for e in mc.events if e.syl and e.syl != "_"]
    syl_b = [e.syl for mc in b for e in mc.events if e.syl and e.syl != "_"]
    assert [s.replace("~", " ") for s in syl_a] == syl_b
    assert back["form"].get("repeats") == ref["form"].get("repeats") or not ref["form"].get("repeats") \
        or [list(r) if isinstance(r, list) else r for r in back["form"]["repeats"]] == ref["form"]["repeats"]


def test_midi_import(tmp_path):
    parts = [
        _part("Soprano", [_measure(1, [_n("G5", 2), _n("A5", 2)], ts="4/4")]),
        _part("Alto", [_measure(1, [_n("E-5", 2), _n("F5", 2)], ts="4/4", ks=-3)]),
        _part("Tenor", [_measure(1, [_n("C4", 4)], ts="4/4")]),
        _part("Bass", [_measure(1, [_n("C3", 4)], ts="4/4")]),
    ]
    path = tmp_path / "t.mid"
    _score(*parts).write("midi", fp=str(path))
    piece, _ = file_to_piece(path, "A")
    toks = [e["lily"] for m in piece["measures"] for e in m["events"] if not e["lily"].startswith(("r", "R"))]
    assert toks[:2] == ["es''2", "f''2"]
