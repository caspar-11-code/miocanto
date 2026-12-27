"""Partia na telefon: położenie nut, czas każdej nuty i gotowy film."""
from pathlib import Path

import cv2
import numpy as np
import pytest

from altextractor.core.model import iter_measures, load_piece
from altextractor.core.paths import default_settings, tool
from altextractor.core.performance import build_performance
from altextractor.render import film
from altextractor.render.audio import media_duration, midi_to_wav, run_tool, wav_to_mp3
from altextractor.render.midi_writer import write_midi




@pytest.fixture(scope="module")
def piece():
    return load_piece(next(Path(__file__).parent.rglob("public/**/reference.json")))


def _rests():
    """Wiersz samych pauz, wiązanie, akord, triola, powtórka i fermata: wszystko, co ma własny zapis."""
    ms = [{"n": i, "events": ["R1"] if i > 1 else []} for i in range(1, 5)]
    ms += [{"n": 5, "events": ["c'4", "<c' e'>4", "d'2~"]}, {"n": 6, "events": ["d'2", "r2\\fermata"]},
           {"n": 7, "events": ["g'1\\fermata"]}]
    for m in ms:
        m["events"] = [{"lily": t} for t in m["events"]]
    return {"title": "Próba bardzo długiego tytułu utworu na chór", "voice": "A", "key": "c \\major", "time": "4/4",
            "tempo_bpm": 120, "measures": ms}


def test_every_note_has_its_place(piece, tmp_path):
    for p in (piece, _rests()):
        sheet = film.make_sheet(p, default_settings(), "Alt", tmp_path)
        want = {(mc.index, j) for mc in iter_measures(p) for j in range(max(1, len(mc.events)))}
        assert set(sheet.at) == want
        staff = (sheet.image.max(axis=2) < 110).mean(axis=1) > 0.6
        for a, b in sheet.rows:                             # w każdym wierszu jest cała pięciolinia
            lines = np.flatnonzero(np.diff(staff[a:b].astype(int)) == 1)
            assert len(lines) == 5, (a, b, lines)
        for (mi, _e), (_row, x0, x1) in sheet.at.items():   # nuta leży wewnątrz swojego taktu
            assert sheet.bars[mi][0] <= x0 < x1 <= sheet.bars[mi][1] + 2


def test_notes_light_up_when_they_sound(piece):
    for p in (piece, _rests()):
        perf = build_performance(p, default_settings(), 0.7)
        steps = film.timeline(p, perf)
        assert steps[0][2] == -1 and [s[0] for s in steps] == sorted(s[0] for s in steps)
        at = {(m, e, round(t, 3)) for t, m, e in steps}
        for n in perf.notes:
            if n.channel == "voice":
                assert (n.measure_index, n.event_index, round(perf.seconds_at(n.start), 3)) in at


def test_film_plays_and_follows_the_score(tmp_path):
    st, p = default_settings(), _rests()
    perf = build_performance(p, st)
    write_midi(perf, tmp_path / "a.mid", st)
    mp3 = wav_to_mp3(midi_to_wav(tmp_path / "a.mid", tmp_path / "a.wav", st), tmp_path / "a.mp3", st, duration=perf.total_seconds)
    out = film.make_film(p, mp3, tmp_path / "wyniki ąę" / "film.mp4", st, 1.0, "Alt, w tempie")
    assert abs(media_duration(out) - perf.total_seconds) < 0.3
    info = run_tool([tool("ffmpeg"), "-hide_banner", "-i", out]).stderr_text
    assert "h264 (Main)" in info and "yuv420p" in info and "aac" in info and f"{film.WIDTH}x{film.HEIGHT}" in info
    # w chwili piątego taktu podświetlona jest jego pierwsza nuta
    sheet = film.make_sheet(p, st, "Alt, w tempie", tmp_path)
    t = next(t for t, m, e in film.timeline(p, perf) if (m, e) == (4, 0)) + 0.2
    run_tool([tool("ffmpeg"), "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", out, "-frames:v", "1", tmp_path / "k.png"])
    img = cv2.imread(str(tmp_path / "k.png")).astype(int)
    lit = (abs(img - np.array(film.NOTE_TINT)).sum(axis=2) < 40)
    _row, x0, x1 = sheet.at[(4, 0)]
    xs = np.flatnonzero(lit.sum(axis=0) > 60)
    assert len(xs) and abs(xs[0] - (x0 - 10)) < 8 and abs(xs[-1] - (x1 + 10)) < 8
