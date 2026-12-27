"""Zapis Performance do pliku MIDI (mido)."""
from __future__ import annotations

from pathlib import Path

import unicodedata

import mido

from ..core.i18n import tr
from ..core.performance import Performance

TPB = 960
CHANNELS = {"voice": 0, "cue": 1, "click": 9, "tick": 9}


def _ascii(s: str) -> str:
    s = s.replace("ł", "l").replace("Ł", "L")
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")


def _db_to_cc(db: float, base: int = 110) -> int:
    return max(1, min(127, int(round(base * 10 ** (db / 40.0)))))


def write_midi(perf: Performance, path: str | Path, settings: dict, include=("voice", "cue", "click", "tick"),
               title: str = "", voice_name: str = "Alt") -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    mid = mido.MidiFile(type=1, ticks_per_beat=TPB)

    def tk(beat: float) -> int:
        return int(round(beat * TPB))

    # --- ścieżka 0: tempo, metrum
    meta = []
    if title:
        meta.append((0, 0, mido.MetaMessage("track_name", name=_ascii(title))))
    for b, sig in perf.time_sigs:
        num, den = (int(x) for x in sig.split("/"))
        meta.append((tk(b), 0, mido.MetaMessage("time_signature", numerator=num, denominator=den)))
    for b, bpm in perf.tempo:
        meta.append((tk(b), 1, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm))))
    end_tick = tk(perf.end_beat + perf.tail_s * perf.tempo[-1][1] / 60.0)

    programs = settings.get("voice_programs", {})
    voice_prog = int(programs.get(settings.get("voice_sound", "upright"), 1))
    cue_prog = int(settings.get("cue_program", 20))
    if voice_prog in (16, 17, 18, 19, 20) and cue_prog in (16, 17, 18, 19, 20):
        cue_prog = 0        # głos na organach: wskazówki innym brzmieniem, żeby się nie zlewały
    tracks = {
        "voice": (voice_name, voice_prog, 110, 50),
        "cue": (tr("Wskazówki"), cue_prog, _db_to_cc(float(settings.get("cue_volume_db", -15))), 40),
        "drums": (tr("Odliczanie"), 0, 100, 0),
    }
    groups = {"voice": ["voice"], "cue": ["cue"], "drums": ["click", "tick"]}

    tr0 = mido.MidiTrack()
    mid.tracks.append(tr0)
    _flush(tr0, meta, end_tick)

    for gname, chans in groups.items():
        sel = [n for n in perf.notes if n.channel in chans and n.channel in include]
        if not sel and gname != "voice":
            continue
        name, prog, vol, rev = tracks[gname]
        ch = CHANNELS[chans[0]]
        evs = [(0, 0, mido.MetaMessage("track_name", name=_ascii(name)))]
        if ch != 9:
            evs.append((0, 1, mido.Message("program_change", channel=ch, program=prog)))
        evs.append((0, 2, mido.Message("control_change", channel=ch, control=7, value=vol)))
        evs.append((0, 3, mido.Message("control_change", channel=ch, control=91, value=rev)))
        for n in sel:
            on = tk(n.start)
            length = n.dur * n.legato if n.legato < 1.0 else n.dur
            length = max(length, min(n.dur, 0.05))
            off = max(on + 1, tk(n.start + length))
            for m in n.midis:
                evs.append((on, 5, mido.Message("note_on", channel=ch, note=m, velocity=n.velocity)))
                evs.append((off, 4, mido.Message("note_off", channel=ch, note=m, velocity=0)))
        track = mido.MidiTrack()
        mid.tracks.append(track)
        _flush(track, evs, end_tick)
    mid.save(path)
    return path


def _flush(track: mido.MidiTrack, evs: list, end_tick: int) -> None:
    evs.sort(key=lambda e: (e[0], e[1]))
    now = 0
    for t, _, msg in evs:
        track.append(msg.copy(time=t - now))
        now = t
    track.append(mido.MetaMessage("end_of_track", time=max(0, end_tick - now)))


def count_midi_notes(path: str | Path, channel: int | None = 0) -> int:
    mid = mido.MidiFile(path)
    n = 0
    for track in mid.tracks:
        for msg in track:
            if msg.type == "note_on" and msg.velocity > 0 and (channel is None or msg.channel == channel):
                n += 1
    return n
