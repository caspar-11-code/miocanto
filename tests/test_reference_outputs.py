"""Kryterium akceptacji p. 9: dla JSON z Załącznika A wygenerowane pliki są poprawne.

Oczekiwane długości i liczby nut liczone NIEZALEŻNIE od kodu aplikacji – wprost z danych Załącznika A.
"""
import re
import sys
from pathlib import Path

import pytest

from altextractor.core.model import load_piece
from altextractor.core.paths import default_settings
from altextractor.render.generate import generate_outputs
from altextractor.render.midi_writer import count_midi_notes

from tests._dane import REF, needs_private

pytestmark = needs_private
sys.path.insert(0, str(REF))
DUR = re.compile(r"^(?:<[^>]+>|[a-g](?:isis|is|eses|es|ses|s)?[',]*|[rRs])(\d+)(\.*)")


def _q(tok: str) -> float:
    m = DUR.match(tok)
    q = 4.0 / int(m.group(1))
    add = q
    for _ in m.group(2):
        add /= 2
        q += add
    return q


def _tempo_at(tempo: dict, m) -> float:
    return tempo[max(k for k in tempo if k <= m)]


def _expected(order, tokens_of, tempo, fermata, beats, s, factor):
    breath, tail = s["fermata_breath_s"], s["tail_s"]
    t = beats * 60.0 / (_tempo_at(tempo, order[0]) * factor)
    notes, in_tie = 0, False
    for m in order:
        bpm = _tempo_at(tempo, m) * factor
        for tok in tokens_of(m):
            q = _q(tok)
            is_rest = tok[0] in "rRs"
            if "\\fermata" in tok:
                q *= fermata.get(m, s["fermata_factor"])
                if not is_rest:
                    t += breath
            t += q * 60.0 / bpm
            if not is_rest:
                if not in_tie:
                    notes += 1
                in_tie = "~" in tok
            else:
                in_tie = False
    return t + tail, notes


def _appendix(name):
    import hodie_data as h
    import pieces
    if name == "hodie":
        return (h.ORDER, lambda m: [x.partition(":")[0] for x in h.M[m]], h.TEMPO, h.FERMATA, 4)
    p = {"bracia": pieces.BRACIA, "nocnej": pieces.NOCNEJ}[name]
    return (p["order"], lambda m: p["measures"][m - 1], p["tempo"], p["fermata"], p["beats"])


@pytest.fixture(scope="module")
def outputs(tmp_path_factory):
    s = {**default_settings(), "phone_film": False}          # filmy sprawdza test_film.py
    res = {}
    for name in ("bracia", "nocnej", "hodie"):
        piece = load_piece(REF / name / "reference.json")
        out = tmp_path_factory.mktemp(name)
        res[name] = generate_outputs(piece, out, s, musicxml=False)
    return s, res


@pytest.mark.slow
@pytest.mark.parametrize("name", ["bracia", "nocnej", "hodie"])
def test_reference_outputs(outputs, name):
    s, res = outputs
    rep = res[name]
    assert rep["ok"], rep["checks"]
    assert rep["files"]["pdf"] and Path(rep["files"]["pdf"]).stat().st_size > 5000
    assert not rep["lilypond"]["errors"]
    assert not [w for w in rep["lilypond"]["warnings"] if "bar check" in w or "barcheck" in w]
    order, tokens_of, tempo, fermata, beats = _appendix(name)
    from altextractor.render.audio import media_duration
    for key, factor in (("tempo", 1.0), ("wolno", s["slow_factor"])):
        exp, n_notes = _expected(order, tokens_of, tempo, fermata, beats, s, factor)
        got = media_duration(Path(rep["files"][key]))
        assert abs(got - exp) <= 1.0, f"{name} {key}: {got:.2f} s vs {exp:.2f} s"
    assert count_midi_notes(rep["files"]["mid"]) == n_notes
