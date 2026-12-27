"""Wykonanie utworu w czasie: kolejność taktów (forma), mapa temp, fermaty, odliczanie, wskazówki.

Wynik (Performance) jest wspólny dla generatora MIDI/audio, odtwarzacza w GUI i kontroli końcowej
(oczekiwana długość MP3). Czas w ćwierćnutach (beat), przeliczany na sekundy przez mapę temp.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction

from .form_expand import expand
from .model import Ev, beats_of_time, iter_measures, parse_events, time_to_quarters
from .paths import load_json_config

CLICK_ACCENT, CLICK_NORMAL, TICK_NOTE = 76, 77, 37   # GM perkusja: hi/low wood block, side stick


@dataclass
class PNote:
    start: float                 # w ćwierćnutach od początku nagrania
    dur: float
    midis: list[int]
    channel: str                 # voice | cue | click | tick
    velocity: int = 96
    legato: float = 0.95
    measure_index: int | None = None
    event_index: int | None = None


@dataclass
class Performance:
    notes: list[PNote]
    tempo: list[tuple[float, float]]                  # (beat, bpm) – już przemnożone przez tempo_factor
    end_beat: float
    count_in_beats: float
    measure_starts: list[tuple[float, int]]           # (beat, indeks taktu) w kolejności wykonania
    time_sigs: list[tuple[float, str]]
    warnings: list[str] = field(default_factory=list)
    tail_s: float = 1.5
    order: list[int] = field(default_factory=list)

    def seconds_at(self, beat: float) -> float:
        t, prev_b, prev_bpm = 0.0, 0.0, self.tempo[0][1]
        for b, bpm in self.tempo:
            if b >= beat:
                break
            t += (b - prev_b) * 60.0 / prev_bpm
            prev_b, prev_bpm = b, bpm
        return t + (beat - prev_b) * 60.0 / prev_bpm

    def beat_at_seconds(self, sec: float) -> float:
        t, prev_b, prev_bpm = 0.0, 0.0, self.tempo[0][1]
        for b, bpm in self.tempo:
            seg = (b - prev_b) * 60.0 / prev_bpm
            if t + seg >= sec:
                break
            t += seg
            prev_b, prev_bpm = b, bpm
        return prev_b + (sec - t) * prev_bpm / 60.0

    def bpm_at(self, beat: float) -> float:
        cur = self.tempo[0][1]
        for b, bpm in self.tempo:
            if b > beat:
                break
            cur = bpm
        return cur

    @property
    def music_seconds(self) -> float:
        return self.seconds_at(self.end_beat)

    @property
    def total_seconds(self) -> float:
        return self.music_seconds + self.tail_s

    def voice_note_count(self) -> int:
        return sum(1 for n in self.notes if n.channel == "voice")


class TempoWords:
    def __init__(self) -> None:
        cfg = load_json_config("tempo_words.json")
        self.absolute = {k.lower(): v for k, v in cfg["absolute"].items()}
        self.relative = {k.lower(): v for k, v in cfg["relative"].items()}
        self.restore = {k.lower(): v for k, v in cfg["restore"].items()}
        self.gradual_measures = cfg.get("gradual_measures", 2)

    @staticmethod
    def _norm(text: str) -> str:
        return " ".join(text.strip().rstrip(",;:").split()).lower()

    def lookup(self, text: str):
        """-> ('abs', bpm) | ('rel', dict) | ('restore', 'last'|'first') | None"""
        t = self._norm(text)
        if not t:
            return None
        for table, kind in ((self.absolute, "abs"), (self.restore, "restore"), (self.relative, "rel")):
            if t in table:
                return kind, table[t]
            if t.rstrip(".") in table:
                return kind, table[t.rstrip(".")]
        # najdłuższe dopasowanie początku ("Allegro moderato (ma non troppo)")
        best = None
        for table, kind in ((self.absolute, "abs"), (self.restore, "restore"), (self.relative, "rel")):
            for k, v in table.items():
                if t.startswith(k) and (best is None or len(k) > len(best[2])):
                    best = (kind, v, k)
        return (best[0], best[1]) if best else None

    def is_metronomic_word(self, text: str) -> bool:
        r = self.lookup(text)
        return bool(r and r[0] == "abs")


def _voice_pitches(ev: Ev, divisi: str) -> list[int]:
    m = ev.midis
    if len(m) <= 1 or divisi == "both":
        return m
    return [max(m)] if divisi == "high" else [min(m)]


def tempo_unit(piece: dict) -> tuple[str, float]:
    """Jednostka tempa taka jak w nutach: ♩. w metrum 6/8, 9/8, 12/8, w pozostałych ♩ (znak, ile to ćwierćnut)."""
    mc = next(iter_measures(piece), None)
    num, _, den = (mc.time if mc else "4/4").partition("/")
    compound = den == "8" and num.isdigit() and int(num) > 3 and int(num) % 3 == 0
    return ("♩.", 1.5) if compound else ("♩", 1.0)


def start_tempo(piece: dict, settings: dict, order: list[int] | None = None) -> tuple[float, bool]:
    """(ćwierćnuty na minutę na początku utworu, czy to tempo jest w nutach)."""
    words = TempoWords()
    ctxs = list(iter_measures(piece))
    for i in expand(piece, settings.get("repeats_on_ds"))[0] if order is None else order:
        mc = ctxs[i]
        if mc.tempo_bpm:
            return float(mc.tempo_bpm), True
        r = words.lookup(mc.tempo_text) if mc.tempo_text else None
        if r and r[0] == "abs":
            return float(r[1]), True
    if piece.get("tempo_bpm"):
        return float(piece["tempo_bpm"]), True
    return float(settings.get("default_bpm", 90)), False


def build_performance(piece: dict, settings: dict, tempo_factor: float = 1.0, count_in: bool | None = None,
                      cues: bool | None = None) -> Performance:
    words = TempoWords()
    count_in = settings.get("count_in", True) if count_in is None else count_in
    cues = settings.get("cues", True) if cues is None else cues
    fermata_default = float(settings.get("fermata_factor", 1.8))
    breath_s = float(settings.get("fermata_breath_s", 0.3))
    divisi = settings.get("divisi_audio", "low")
    legato = float(settings.get("legato", 0.95))
    tick_vel = int(round(100 * 10 ** (float(settings.get("tick_volume_db", -12)) / 40)))

    ctxs = list(iter_measures(piece))
    order, warnings = expand(piece, settings.get("repeats_on_ds"))
    if not order:
        raise ValueError("Utwór nie ma taktów do zagrania.")

    # tempo początkowe
    first_bpm, found = start_tempo(piece, settings, order)
    if not found and not settings.get("tempo_override_bpm"):
        sign, quarters = tempo_unit(piece)
        warnings.append(f"W nutach nie ma tempa – nagranie jest w tempie {sign} = {first_bpm / quarters:.0f}.")
    # tempo ustawione ręcznie w projekcie: skaluje całe tempo (zmiany tempa w nutach zostają proporcjonalne)
    override = settings.get("tempo_override_bpm")
    if override:
        tempo_factor = tempo_factor * float(override) / first_bpm

    notes: list[PNote] = []
    tempo: list[tuple[float, float]] = []
    measure_starts: list[tuple[float, int]] = []
    time_sigs: list[tuple[float, str]] = []
    unknown_words: set[str] = set()

    def set_tempo(beat: float, bpm: float) -> None:
        bpm_s = bpm * tempo_factor
        if tempo and abs(tempo[-1][0] - beat) < 1e-9:
            tempo[-1] = (beat, bpm_s)
        elif not tempo or abs(tempo[-1][1] - bpm_s) > 1e-9:
            tempo.append((beat, bpm_s))

    beat = 0.0
    cur_bpm = first_bpm
    last_abs = first_bpm
    set_tempo(0.0, cur_bpm)

    first_time = ctxs[order[0]].time
    if count_in:
        n, unit = beats_of_time(first_time)
        for k in range(n):
            notes.append(PNote(beat + k * float(unit), float(unit) * 0.5, [CLICK_ACCENT if k == 0 else CLICK_NORMAL],
                               "click", 112 if k == 0 else 90, 1.0))
        beat += n * float(unit)
    count_in_beats = beat

    gradual = None   # (start_beat, start_bpm, target_bpm, length_beats)
    pending_tie: PNote | None = None
    in_slur = False
    last_time = None

    for i in order:
        mc = ctxs[i]
        meas = mc.meas
        if mc.time != last_time:
            time_sigs.append((beat, mc.time))
            last_time = mc.time
        measure_starts.append((beat, i))
        sig_len = float(time_to_quarters(mc.time))

        # --- tempo z oznaczenia w takcie
        if mc.tempo_bpm:
            cur_bpm = float(mc.tempo_bpm)
            gradual = None
            if not (mc.tempo_text and words.lookup(mc.tempo_text) and words.lookup(mc.tempo_text)[0] == "rel"):
                last_abs = cur_bpm
            set_tempo(beat, cur_bpm)
        elif mc.tempo_text:
            r = words.lookup(mc.tempo_text)
            if r is None:
                unknown_words.add(mc.tempo_text)
            elif r[0] == "abs":
                cur_bpm = last_abs = float(r[1])
                gradual = None
                set_tempo(beat, cur_bpm)
            elif r[0] == "restore":
                cur_bpm = first_bpm if r[1] == "first" else last_abs
                gradual = None
                set_tempo(beat, cur_bpm)
            else:
                factor = float(r[1]["factor"])
                if r[1].get("gradual"):
                    gradual = (beat, cur_bpm, cur_bpm * factor, sig_len * words.gradual_measures)
                else:
                    cur_bpm *= factor
                    gradual = None
                    set_tempo(beat, cur_bpm)

        events = mc.events
        all_rest = all(e.is_rest for e in events)
        m_start = beat
        for j, ev in enumerate(events):
            d = float(sig_len if (ev.kind == "mrest" and not ev.mul) else ev.dur)
            # stopniowa zmiana tempa – krok co ćwierćnutę
            if gradual is not None:
                g0, b0, b1, glen = gradual
                k = 0.0
                while k < d - 1e-9:
                    frac = min(1.0, (beat + k - g0) / glen)
                    cur_bpm = b0 + (b1 - b0) * frac
                    set_tempo(beat + k, cur_bpm)
                    k += 1.0
                if beat + d - g0 >= glen - 1e-9:
                    cur_bpm = b1
                    gradual = None
                    set_tempo(beat + d, cur_bpm)
            ext = 0.0
            if ev.fermata:
                f = ev.fermata_factor or fermata_default
                ext = d * (f - 1.0)
            if ev.is_rest:
                pending_tie = None
            else:
                midis = _voice_pitches(ev, divisi)
                if pending_tie is not None and pending_tie.midis == midis:
                    pending_tie.dur += d + ext
                    note = pending_tie
                else:
                    note = PNote(beat, d + ext, midis, "voice", 96, legato, i, j)
                    notes.append(note)
                if ev.slur_start or (in_slur and not ev.slur_end) or (ev.src.get("syl") == "_"):
                    note.legato = 1.0
                in_slur = ev.slur_start or (in_slur and not ev.slur_end)
                pending_tie = note if ev.tie else None
            beat += d + ext
            if ev.fermata and not ev.is_rest and breath_s > 0:
                beat += breath_s * (cur_bpm * tempo_factor) / 60.0
        if not events:
            beat += sig_len
            all_rest = True

        # --- wskazówki w taktach pauzy
        if all_rest and cues:
            m_len = beat - m_start
            cue_tokens = meas.get("cues") or []
            if cue_tokens:
                try:
                    cue_evs = parse_events(cue_tokens)
                except ValueError as exc:
                    warnings.append(f"T. {meas.get('n')}: nieczytelne wskazówki ({exc}) – pominięto.")
                    cue_evs = []
                cb = m_start
                for ce in cue_evs:
                    cd = float(ce.dur)
                    if cb >= m_start + m_len - 1e-9:
                        break
                    cd = min(cd, m_start + m_len - cb)
                    if not ce.is_rest:
                        notes.append(PNote(cb, cd, ce.midis, "cue", 80, 0.92, i, None))
                    cb += cd
            else:
                n, unit = beats_of_time(mc.time)
                u = float(unit)
                k = 0.0
                while k < m_len - 1e-6:
                    notes.append(PNote(m_start + k, u * 0.4, [TICK_NOTE], "tick", tick_vel, 1.0, i, None))
                    k += u

    for w in sorted(unknown_words):
        warnings.append(f"Nieznane oznaczenie tempa „{w}” – tempo bez zmian (dopisz do słownika tempa).")

    tempo.sort()
    return Performance(notes, tempo, beat, count_in_beats, measure_starts, time_sigs, warnings,
                       float(settings.get("tail_s", 1.5)), order)
