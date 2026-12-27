"""Eksport modelu JSON -> MusicXML (music21) – do poprawiania w MuseScore – oraz import z powrotem."""
from __future__ import annotations

from fractions import Fraction
from pathlib import Path

from .edit import slurs
from .form_expand import _build_repeats
from .i18n import tr
from .model import (VOICE_NAMES_PL, all_lyric_slots, index_by_number, iter_measures, key_fifths, pitch_parts,
                    time_to_quarters)
from .performance import TempoWords


def _m21_pitch(name: str):
    from music21 import pitch
    step, alter, octave = pitch_parts(name)
    p = pitch.Pitch(step.upper())
    p.octave = octave
    if alter:
        p.accidental = pitch.Accidental(alter)
    return p


def piece_to_score(piece: dict):
    from music21 import (bar, chord, clef, dynamics, expressions, key, layout, metadata, meter, note, repeat,
                         spanner, stream, tempo, tie)
    words = TempoWords()
    voice = piece.get("voice", "A")
    sc = stream.Score()
    md = metadata.Metadata()
    md.title = piece.get("title") or ""
    if piece.get("composer"):
        md.composer = piece["composer"]
    sc.insert(0, md)
    part = stream.Part()
    part.partName = tr(VOICE_NAMES_PL.get(voice, voice))
    part.partAbbreviation = voice

    # sylaby wszystkich zwrotek na miejscach
    slots = all_lyric_slots(piece)
    ctxs = list(iter_measures(piece))
    verse_syls = {1: {s: ctxs[s[0]].events[s[1]].syl for s in slots}}
    for k, v in enumerate(piece.get("lyrics_extra_verses") or []):
        syls = v[1:] if v and isinstance(v[0], str) and v[0].rstrip(".").isdigit() else v
        verse_syls[k + 2] = {s: (syls[i] if i < len(syls) else None) for i, s in enumerate(slots)}
    prev_hyphen = {n: False for n in verse_syls}

    idx = index_by_number(piece)
    reps = _build_repeats(piece, idx, [])
    placed: dict = {}
    form = piece.get("form") or {}
    cur_key = cur_time = None
    tie_open = False
    measures = []
    for mc in ctxs:
        meas = mc.meas
        n = meas.get("n")
        m = stream.Measure()
        if isinstance(n, float) and not n.is_integer():
            m.number = int(n)
            m.numberSuffix = "a"
        else:
            m.number = int(n) if n is not None else mc.index + 1
        if mc.index == 0:
            m.insert(0, {"treble": clef.TrebleClef(), "bass": clef.BassClef(), "treble_8": clef.Treble8vbClef()}[
                piece.get("clef") or {"T": "treble_8", "B": "bass"}.get(voice, "treble")])
        if mc.key != cur_key:
            from .model import parse_key
            tonic, mode = parse_key(mc.key)
            m.insert(0, key.KeySignature(key_fifths(mc.key)))
            cur_key = mc.key
        if mc.time != cur_time:
            m.insert(0, meter.TimeSignature(mc.time))
            cur_time = mc.time
        if mc.tempo_text or mc.tempo_bpm:
            r = words.lookup(mc.tempo_text) if mc.tempo_text else None
            if mc.tempo_text and r is not None and r[0] in ("rel", "restore"):
                m.insert(0, expressions.TextExpression(mc.tempo_text))
                if mc.tempo_bpm:
                    mm = tempo.MetronomeMark(number=mc.tempo_bpm)
                    mm.numberImplicit = True
                    m.insert(0, mm)
            else:
                mm = tempo.MetronomeMark(text=mc.tempo_text or None, number=mc.tempo_bpm or None)
                m.insert(0, mm)
        offset = Fraction(0)
        sig = time_to_quarters(mc.time)
        dyn_pending = meas.get("dynamics")
        for j, ev in enumerate(mc.events):
            q = sig if (ev.kind == "mrest" and not ev.mul) else ev.dur
            if ev.is_rest:
                el = note.Rest(quarterLength=q)
                if ev.kind == "mrest":
                    el.fullMeasure = True
            elif ev.kind == "chord":
                el = chord.Chord([_m21_pitch(p) for p in ev.pitches], quarterLength=q)
            else:
                el = note.Note(_m21_pitch(ev.pitches[0]), quarterLength=q)
            if not ev.is_rest:
                if tie_open and ev.tie:
                    el.tie = tie.Tie("continue")
                elif tie_open:
                    el.tie = tie.Tie("stop")
                elif ev.tie:
                    el.tie = tie.Tie("start")
                tie_open = ev.tie
                for vn, table in verse_syls.items():
                    s = table.get((mc.index, j))
                    if not s or s == "_":
                        continue
                    hyph = s.endswith("-") and len(s) > 1
                    text = s[:-1] if hyph else s
                    syllabic = ("middle" if hyph else "end") if prev_hyphen[vn] else ("begin" if hyph else "single")
                    prev_hyphen[vn] = hyph
                    from music21 import note as _n
                    el.lyrics.append(_n.Lyric(text=text.replace("~", " "), number=vn, syllabic=syllabic))
            else:
                tie_open = False
            if ev.fermata:
                el.expressions.append(expressions.Fermata())
            d = ev.dyn or (dyn_pending if not ev.is_rest else None)
            if d:
                m.insert(float(offset), dynamics.Dynamic(d))
                if d == dyn_pending:
                    dyn_pending = None
            m.insert(float(offset), el)
            placed[(mc.index, j)] = el
            offset += q
        if form.get("segno") == n:
            m.insert(0, repeat.Segno())
        if form.get("coda") == n:
            m.insert(0, repeat.Coda())
        if form.get("fine") == n:
            m.insert(float(offset), repeat.Fine())
        for k_, cls in (("ds_al_fine_at", repeat.DalSegnoAlFine), ("dc_al_fine_at", repeat.DaCapoAlFine),
                        ("ds_al_coda_at", repeat.DalSegnoAlCoda), ("dc_al_coda_at", repeat.DaCapoAlCoda),
                        ("ds_at", repeat.DalSegno), ("dc_at", repeat.DaCapo)):
            if form.get(k_) == n:
                m.insert(float(offset), cls())
        if meas.get("bar") == "|.":
            m.rightBarline = bar.Barline("final")
        elif meas.get("bar") == "||":
            m.rightBarline = bar.Barline("light-light")
        if meas.get("partial") or (mc.index == 0 and offset < sig):
            m.paddingLeft = float(sig - offset) if mc.index == 0 else 0
        measures.append(m)
        part.append(m)
    for r in reps:
        measures[r.start].leftBarline = bar.Repeat(direction="start")
        measures[r.endings[0][1] if r.endings else r.body_end].rightBarline = bar.Repeat(direction="end",
                                                                                          times=r.times)
        for k, (a, b) in enumerate(r.endings):
            rb = spanner.RepeatBracket(measures[a:b + 1], number=k + 1)
            part.insert(0, rb)
    for a, b in slurs(piece):
        part.insert(0, spanner.Slur(placed[a], placed[b]))
    if ctxs and not ctxs[-1].meas.get("bar") and not isinstance(measures[-1].rightBarline, bar.Repeat):
        measures[-1].rightBarline = bar.Barline("final")
    sc.insert(0, part)
    return sc


def piece_to_musicxml(piece: dict, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    sc = piece_to_score(piece)
    sc.write("musicxml", fp=str(path))
    return path


def musicxml_to_piece(path: str | Path, voice: str = "A") -> tuple[dict, list[str]]:
    from .extract_voice import file_to_piece
    return file_to_piece(path, voice)
