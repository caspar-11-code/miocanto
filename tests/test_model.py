from fractions import Fraction

import pytest

from altextractor.core.model import (ascii_slug, dur_from_text, key_fifths, midi_to_pitch, parse_key, parse_token,
                                     pitch_to_midi, split_duration)


@pytest.mark.parametrize("p,m", [("c'", 60), ("a'", 69), ("fis'", 66), ("bes", 58), ("b", 59), ("c''", 72),
                                 ("es'", 63), ("as'", 68), ("cis,", 37), ("eses'", 62)])
def test_pitch(p, m):
    assert pitch_to_midi(p) == m


def test_midi_to_pitch_roundtrip():
    for m in range(40, 90):
        assert pitch_to_midi(midi_to_pitch(m)) == m
        assert pitch_to_midi(midi_to_pitch(m, prefer_flats=True)) == m


@pytest.mark.parametrize("d,q", [("4", 1), ("8.", Fraction(3, 4)), ("2.", 3), ("1", 4), ("16", Fraction(1, 4))])
def test_dur(d, q):
    base = d.rstrip(".")
    assert dur_from_text(base, d[len(base):]) == q


def test_tokens():
    e = parse_token("fis'4\\fermata")
    assert e.fermata and e.pitches == ["fis'"] and e.dur == 1
    e = parse_token("g'8[(")
    assert e.slur_start and not e.slur_end and e.extra == ""
    e = parse_token('d\'2.\\fermata_\\markup \\italic "(Fine)"')
    assert e.fermata and not e.slur_start and '"(Fine)"' in e.extra
    e = parse_token('R2.^\\markup \\italic \\small "tenory i basy"')
    assert e.kind == "mrest" and e.dur == 3
    e = parse_token("<f' a'>4")
    assert e.kind == "chord" and e.midis == [65, 69]
    e = parse_token("c'2~")
    assert e.tie


def test_key():
    assert parse_key("g major") == ("g", "major")
    assert parse_key("\\key bes \\major") == ("bes", "major")
    assert parse_key("Bb major") == ("bes", "major")
    assert key_fifths("d major") == 2 and key_fifths("bes major") == -2


def test_split_and_slug():
    assert split_duration(Fraction(5)) == ["1", "4"]
    assert ascii_slug("Jezu Chryste, wieków Panie") == "Jezu_Chryste_wiekow_Panie"
    assert ascii_slug("Żółć łąka") == "Zolc_laka"
