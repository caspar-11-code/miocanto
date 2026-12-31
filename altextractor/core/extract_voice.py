"""Krok E: wyodrębnienie jednego głosu z partytury cyfrowej (music21) do modelu JSON.

Obsługiwane układy (p. 1 specyfikacji):
- 4 osobne pięciolinie S, A, T, B,
- 2 pięciolinie: SA (S = górny głos / laseczki w górę, A = dolny), TB (T = górny, B = dolny),
- solista nad chórem (osobny głos, nigdy nie mylony z sopranem),
- divisi (akord 3 dźwięków na SA: alt = dwa dolne dźwięki, w audio grany najniższy).
Tekst wspólny pod pięciolinią SA jest przypisywany także altowi. W taktach pauzy wybranego głosu
zapisywane są wskazówki ("cues"): linia solisty, jeśli śpiewa, inaczej współbrzmienie pozostałych głosów.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field, replace
from fractions import Fraction
from pathlib import Path

from .model import (VOICE_NAMES_PL, dur_to_text, fifths_to_key, make_pitch, midi_to_pitch, split_duration)

ROLE_PATTERNS = [
    ("piano", r"\b(piano|pianoforte|fortepian\w*|organ\w*|organy|keyboard|klaw\w*|harm\w*|akomp\w*|pf|org|"
              r"accomp\w*|gitar\w*|guitar)\b"),
    ("solo", r"\b(solo|soli|solist\w*|soloist)\b"),
    ("SATB", r"\b(satb|choir|chor|coro)\b"),
    ("SA", r"\b(s\s*a|sa|s\s*/\s*a|soprano?\s*(i|/|&|and)?\s*alt[oa]?|sopran\w*\s+alt\w*|women|kobiety|"
           r"glosy zenskie)\b"),
    ("TB", r"\b(t\s*b|tb|t\s*/\s*b|tenor\w*\s*(i|/|&|and)?\s*bas\w*|men|mezczyzni|glosy meskie)\b"),
    ("S", r"\b(soprano?|sopran\w*|s|sop|discant\w*|cantus)\b"),
    ("A", r"\b(alto|alt|alty|a|contralto|altus)\b"),
    ("T", r"\b(tenor\w*|t|ten)\b"),
    ("B", r"\b(bass\w*|bas|basy|b|basso|baritone|baryton)\b"),
]


def _norm(text: str) -> str:
    t = (text or "").replace("ß", "ss").replace("ł", "l").replace("Ł", "L")
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode("ascii").lower()
    t = re.sub(r"[-.,;:()\[\]]", " ", t)
    return " ".join(t.split())


def role_from_name(name: str) -> str | None:
    n = _norm(name)
    if not n:
        return None
    for role, pat in ROLE_PATTERNS:
        if re.search(pat, n):
            return role
    return None


class VoiceNotFound(ValueError):
    """Partytura odczytana, ale nie wiadomo, która linia jest wybranym głosem."""


@dataclass
class StaffInfo:
    index: int
    part: object
    name: str
    role: str | None
    clef: str
    max_voices: int
    note_count: int
    avg_pitch: float
    multi_ratio: float       # odsetek taktów z ≥2 głosami lub akordami


@dataclass
class VoiceSource:
    staff: int
    position: str            # all | upper | lower
    label: str               # S / A / T / B / solo


@dataclass
class Layout:
    staves: list[StaffInfo]
    sources: dict[str, VoiceSource]                # S/A/T/B -> źródło
    solo: list[int] = field(default_factory=list)  # indeksy pięciolinii solistów
    description: str = ""
    skipped: list[int] = field(default_factory=list)   # akompaniament (indeksy pięciolinii)
    uncertain: bool = False


def _clef_of(part) -> str | None:
    from music21 import clef
    c = part.recurse().getElementsByClass(clef.Clef).first()
    if c is None:
        return None
    if isinstance(c, clef.BassClef):
        return "bass"
    if isinstance(c, clef.Treble8vbClef) or getattr(c, "octaveChange", 0) == -1:
        return "treble_8"
    return "treble"


def _measure_streams(m) -> list[list]:
    """Elementy taktu w podziale na głosy (warstwy) – w kolejności numerów głosów."""
    out = []
    voices = list(m.voices)
    if voices:
        voices.sort(key=lambda v: (str(v.id).isdigit() and int(v.id) or 99, str(v.id)))
        for v in voices:
            out.append([e for e in v.notesAndRests if not e.duration.isGrace])
        direct = [e for e in m.getElementsByClass(("Note", "Chord", "Rest")) if not e.duration.isGrace]
        if direct:
            out.insert(0, direct)
    else:
        out.append([e for e in m.notesAndRests if not e.duration.isGrace])
    return out


def _avg_midi(elems) -> float | None:
    vals = []
    for e in elems:
        if e.isNote:
            vals.append(e.pitch.midi)
        elif e.isChord:
            vals.extend(p.midi for p in e.pitches)
    return sum(vals) / len(vals) if vals else None


def analyze_staff(index: int, part) -> StaffInfo:
    from music21 import stream
    name = part.partName or part.partAbbreviation or ""
    measures = list(part.getElementsByClass(stream.Measure))
    maxv, notes, total, multi, psum = 1, 0, 0, 0, 0.0
    for m in measures:
        streams = _measure_streams(m)
        sounding = [s for s in streams if any(not e.isRest for e in s)]
        maxv = max(maxv, len(sounding))
        has_chord = any(e.isChord for s in streams for e in s)
        if sounding:
            total += 1
            if len(sounding) >= 2 or has_chord:
                multi += 1
        for s in streams:
            for e in s:
                if e.isNote:
                    notes += 1
                    psum += e.pitch.midi
                elif e.isChord:
                    notes += len(e.pitches)
                    psum += sum(p.midi for p in e.pitches)
    avg = psum / notes if notes else 0.0
    role = role_from_name(name)
    clef = _clef_of(part)
    if clef is None:       # MIDI nie ma kluczy – z wysokości nut
        clef = "bass" if notes and avg < 57 and role not in ("S", "A", "SA") else "treble"
    return StaffInfo(index, part, name, role, clef, maxv, notes, avg, multi / total if total else 0.0)


MULTI = 0.3     # od takiego odsetka taktów z dwoma liniami pięciolinia jest „wspólna” (SA, TB)


def split_blocks(staves: list[StaffInfo]) -> list[list[StaffInfo]]:
    """Pięciolinie systemu w grupach „klucze wiolinowe, potem basowe”. Chór i organy/fortepian to dwie takie
    grupy jedna pod drugą (G F | G F), a cztery głosy na osobnych liniach – jedna (G G F F)."""
    out: list[list[StaffInfo]] = []
    for s in staves:
        if not out or (out[-1][-1].clef == "bass" and s.clef != "bass"):
            out.append([s])
        else:
            out[-1].append(s)
    return out


def _pair(s: StaffInfo, up: str, low: str) -> dict[str, VoiceSource]:
    return {up: VoiceSource(s.index, "upper", up), low: VoiceSource(s.index, "lower", low)}


def _own(**kw: StaffInfo) -> dict[str, VoiceSource]:
    return {r: VoiceSource(s.index, "all", r) for r, s in kw.items()}


def _assign_block(block: list[StaffInfo]) -> tuple[dict[str, VoiceSource], list[int], str, bool]:
    """Role w jednej grupie pięciolinii: sopran i alt są w kluczu wiolinowym, tenor i bas w basowym
    (tenor także w wiolinowym z ósemką). Zwraca (źródła głosów, soliści, opis, czy_niepewne)."""
    g = [s for s in block if s.clef != "bass"]
    f = [s for s in block if s.clef == "bass"]
    shared = [s.multi_ratio > MULTI for s in g]
    f_shared = bool(f) and f[0].multi_ratio > MULTI
    if len(f) >= 2:
        low = _own(T=f[0], B=f[1])
        if not g:
            return low, [], "2 pięciolinie basowe (T, B)", False
        if len(g) == 1:
            return {**_pair(g[0], "S", "A"), **low}, [], "3 pięciolinie (SA, T, B)", False
        if shared[-1] and not shared[-2]:
            return {**_pair(g[-1], "S", "A"), **low}, [s.index for s in g[:-1]], "solo + SA, T, B", False
        solo = [s.index for s in g[:-2]]
        return ({**_own(S=g[-2], A=g[-1]), **low}, solo,
                ("solo + " if solo else "") + "4 osobne pięciolinie (S, A, T, B)", False)
    if len(f) == 1:
        tb = f[0]
        if not g:
            return _pair(tb, "T", "B"), [], "1 pięciolinia basowa (TB)", False
        if len(g) == 1:
            return {**_pair(g[0], "S", "A"), **_pair(tb, "T", "B")}, [], "2 pięciolinie (SA + TB)", False
        if len(g) == 2:
            if g[1].clef == "treble_8":
                return {**_pair(g[0], "S", "A"), **_own(T=g[1], B=tb)}, [], "3 pięciolinie (SA, T, B)", False
            if shared[1] and not shared[0]:
                return ({**_pair(g[1], "S", "A"), **_pair(tb, "T", "B")}, [g[0].index],
                        "solista + 2 pięciolinie (SA + TB)", False)
            if f_shared:
                return {**_own(S=g[0], A=g[1]), **_pair(tb, "T", "B")}, [], "3 pięciolinie (S, A, TB)", False
            if shared[0] and not shared[1]:
                return {**_pair(g[0], "S", "A"), **_own(T=g[1], B=tb)}, [], "3 pięciolinie (SA, T, B)", True
            return _own(S=g[0], A=g[1], B=tb), [], "3 pięciolinie (S, A, B)", True
        if shared[-1] and f_shared:
            return ({**_pair(g[-1], "S", "A"), **_pair(tb, "T", "B")}, [s.index for s in g[:-1]],
                    "soliści + 2 pięciolinie (SA + TB)", False)
        solo = [s.index for s in g[:-3]]
        return (_own(S=g[-3], A=g[-2], T=g[-1], B=tb), solo,
                ("solo + " if solo else "") + "4 osobne pięciolinie (S, A, T, B)", False)
    # same klucze wiolinowe
    if len(g) == 1:
        return _pair(g[0], "S", "A"), [], "1 pięciolinia", False
    if len(g) == 2:
        if any(shared) or g[1].clef == "treble_8" or g[0].avg_pitch - g[1].avg_pitch > 10:
            return {**_pair(g[0], "S", "A"), **_pair(g[1], "T", "B")}, [], "2 pięciolinie (SA + TB)", True
        return _own(S=g[0], A=g[1]), [], "2 pięciolinie wiolinowe (S, A)", True
    if len(g) == 3:
        if g[2].clef == "treble_8":
            return _own(S=g[0], A=g[1], T=g[2]), [], "3 pięciolinie (S, A, T)", False
        return _own(S=g[0], A=g[2]), [], "3 pięciolinie wiolinowe (S1, S2, A)", True
    return _own(S=g[-4], A=g[-3], T=g[-2], B=g[-1]), [s.index for s in g[:-4]], "4 osobne pięciolinie (S, A, T, B)", False


def detect_layout(score) -> Layout:
    """Rozpoznaj układ chóru: które pięciolinie/głosy to S, A, T, B, solista, a które akompaniament.
    Pierwszeństwo mają nazwy pięciolinii w nutach, potem klucze i kolejność, na końcu wielogłosowość."""
    staves = [analyze_staff(i, p) for i, p in enumerate(score.parts)]
    sounding = [s for s in staves if s.note_count > 0]
    vocal = [s for s in sounding if s.role != "piano"]
    suffix, uncertain = "", False
    if not vocal and sounding:
        # chór przepisany na szablonie fortepianu (częste w MuseScore)
        vocal, suffix, uncertain = sounding, "; partie nazwane jak fortepian – przyjęto, że to chór", True
    solo = [s.index for s in vocal if s.role == "solo"]
    choir = [s for s in vocal if s.role != "solo"]
    sources: dict[str, VoiceSource] = {}
    desc, skipped = "", []

    named = {s.role: s for s in choir if s.role in ("S", "A", "T", "B", "SA", "TB")}
    if all(r in named for r in "SATB"):
        sources = _own(S=named["S"], A=named["A"], T=named["T"], B=named["B"])
        desc = "4 osobne pięciolinie (S, A, T, B)"
    elif "SA" in named and "TB" in named:
        sources = {**_pair(named["SA"], "S", "A"), **_pair(named["TB"], "T", "B")}
        desc = "2 pięciolinie (SA + TB)"
    elif choir:
        blocks = split_blocks(choir)
        # pojedyncza pięciolinia basowa nad chórem = solista (bas/baryton)
        while len(blocks) > 1 and all(s.clef == "bass" for s in blocks[0]):
            solo += [s.index for s in blocks.pop(0)]
        # chór stoi w partyturze nad akompaniamentem – kolejne grupy to organy/fortepian
        sources, more_solo, desc, unsure = _assign_block(blocks[0])
        solo += more_solo
        uncertain |= unsure
        skipped = [s.index for blk in blocks[1:] for s in blk]
        if skipped:
            desc += "; pominięto akompaniament (pięciolinie " + ", ".join(str(i + 1) for i in skipped) + ")"
        # nazwy pojedynczych pięciolinii mają pierwszeństwo przed heurystyką
        for r, s in named.items():
            if r in ("S", "A", "T", "B"):
                sources[r] = VoiceSource(s.index, "all", r)
            elif r == "SA":
                sources.update(_pair(s, "S", "A"))
            elif r == "TB":
                sources.update(_pair(s, "T", "B"))
    return Layout(staves, sources, sorted(set(solo)), desc + suffix, skipped, uncertain)


# ------------------------------------------------------------------ zdarzenia
def _pitch_name(p, fifths: int | None = None, respell: bool = False) -> str:
    if respell:
        return midi_to_pitch(p.midi, prefer_flats=(fifths or 0) < 0)
    alter = int(round(p.accidental.alter)) if p.accidental is not None else 0
    return make_pitch(p.step.lower(), alter, p.octave if p.octave is not None else 4)


def _dur_tokens(q: Fraction) -> tuple[list[str], str | None]:
    """Wartość -> (lista zapisów do połączenia łukiem, triola)."""
    t = dur_to_text(q)
    if t:
        return [t], None
    t3 = dur_to_text(q * Fraction(3, 2))
    if t3:
        return [t3], "3/2"
    try:
        return split_duration(q), None
    except ValueError:
        return [dur_to_text(Fraction(1, 4)) or "16"], None


def _lyric_texts(e) -> dict[int, str]:
    """{numer zwrotki: sylaba w konwencji JSON (z '-' na końcu przy łączniku)}"""
    out = {}
    for ly in getattr(e, "lyrics", []) or []:
        text = (ly.text or "").strip()
        if not text:
            continue
        num = ly.number or 1
        if ly.syllabic in ("begin", "middle"):
            text += "-"
        out[num] = text
    return out


@dataclass
class RawEv:
    offset: Fraction
    dur: Fraction
    midis: list[int]
    names: list[str]
    is_rest: bool
    tie_start: bool = False
    tie_stop: bool = False
    fermata: bool = False
    lyrics: dict = field(default_factory=dict)
    stem: str | None = None
    slur_start: bool = False
    slur_stop: bool = False


def tag_slurs(score) -> None:
    """Łuki legato w music21 to osobne obiekty (Spanner), które giną przy kopiowaniu taktów – zapisz początek
    i koniec łuku przy samych nutach."""
    from music21 import spanner
    for sl in list(score.recurse().getElementsByClass(spanner.Slur)):
        a, b = sl.getFirst(), sl.getLast()
        if a is None or b is None or a is b:
            continue
        a.editorial.altxSlurStart = True
        b.editorial.altxSlurStop = True


def _raw_events(elems, fifths: int, respell: bool) -> list[RawEv]:
    out = []
    for e in elems:
        q = Fraction(e.duration.quarterLength).limit_denominator(96)
        if q <= 0:
            continue
        if e.isRest and getattr(e.style, "hideObjectOnPrint", False):
            continue   # ukryta pauza (dopełnienie taktu / nieużywana warstwa)
        ferm = any(type(x).__name__ == "Fermata" for x in getattr(e, "expressions", []))
        tie = getattr(e, "tie", None)
        r = RawEv(Fraction(e.offset).limit_denominator(96), q, [], [], e.isRest,
                  tie is not None and tie.type in ("start", "continue"),
                  tie is not None and tie.type in ("stop", "continue"), ferm, _lyric_texts(e),
                  getattr(e, "stemDirection", None))
        if e.hasEditorialInformation:
            r.slur_start = bool(e.editorial.get("altxSlurStart"))
            r.slur_stop = bool(e.editorial.get("altxSlurStop"))
        if e.isNote:
            r.midis, r.names = [e.pitch.midi], [_pitch_name(e.pitch, fifths, respell)]
        elif e.isChord:
            ps = sorted(e.pitches, key=lambda p: p.midi)
            r.midis = [p.midi for p in ps]
            r.names = [_pitch_name(p, fifths, respell) for p in ps]
        out.append(r)
    return out


def _select(raw: list[RawEv], position: str) -> list[RawEv]:
    """Z pojedynczej warstwy z akordami wybierz górny/dolny głos."""
    if position == "all":
        return raw
    out = []
    for r in raw:
        if r.is_rest or len(r.midis) <= 1:
            out.append(r)
            continue
        if position == "upper":
            out.append(replace(r, midis=r.midis[-1:], names=r.names[-1:]))
        else:
            keep = slice(0, len(r.midis) - 1) if len(r.midis) >= 3 else slice(0, 1)
            out.append(replace(r, midis=r.midis[keep], names=r.names[keep]))
    return out


def _fill_gaps(raw: list[RawEv], length: Fraction) -> list[RawEv]:
    """Uzupełnij luki pauzami (głos bez zapisanych pauz) i usuń nakładki."""
    raw = sorted(raw, key=lambda r: r.offset)
    out, t = [], Fraction(0)
    for r in raw:
        if r.offset > t:
            out.append(RawEv(t, r.offset - t, [], [], True))
            t = r.offset
        if r.offset < t:
            continue
        out.append(r)
        t = r.offset + r.dur
    if t < length:
        out.append(RawEv(t, length - t, [], [], True))
    return out


UNISON_NOTE = "jedna linia na wspólnej pięciolinii – przyjęto unisono"


def _touched(m, position: str, moved: list[tuple], fifths: int, respell: bool) -> bool:
    """Czy naprawa rytmu dotyczy tego głosu, a nie sąsiada z tej samej pięciolinii. `moved`: (początek, długość, klasa wysokości
    albo None dla pauzy). Gdy nie da się tego rozstrzygnąć, odpowiedź brzmi „tak”: lepiej oznaczyć takt niepotrzebnie."""
    def mine(pos: str) -> bool:
        evs, _ = voice_in_measure(m, pos, fifths, respell, True)
        return any(e.offset == start and (e.is_rest and e.dur == dur if pc is None else
                                          any((x - pc) % 12 in (0, 1, 11) for x in e.midis)) for start, dur, pc in moved for e in evs)
    return mine(position) or not mine("lower" if position == "upper" else "upper")


def voice_in_measure(m, position: str, fifths: int, respell: bool, combined: bool) -> tuple[list[RawEv], list[str]]:
    """Zdarzenia wybranego głosu w takcie + notatki (flagi) o niepewności."""
    notes: list[str] = []
    streams = [_raw_events(s, fifths, respell) for s in _measure_streams(m)]
    streams = [s for s in streams if s]
    if not streams:
        return [], notes
    if position == "all" or not combined:
        return (_merge_layers(streams, notes) if len(streams) > 1 else streams[0]), notes
    by_stem = _split_by_stems(streams, notes)
    if by_stem:
        pick, other = by_stem if position == "upper" else by_stem[::-1]
        return _share(pick, other, position, notes), notes
    if len(streams) >= 2:
        avgs = [(_avg_midi_raw(s), k) for k, s in enumerate(streams)]
        # domyślnie warstwa 1 = górna; zamień, jeśli wyraźnie niższa od kolejnej
        order = list(range(len(streams)))
        a0, a1 = avgs[0][0], avgs[-1][0]
        stems = [{r.stem for r in s if not r.is_rest} for s in (streams[0], streams[-1])]
        if stems == [{"down"}, {"up"}]:
            order.reverse()
        elif stems != [{"up"}, {"down"}] and a0 is not None and a1 is not None and a0 < a1 - 2:
            order.reverse()
        pick, other = (streams[order[0]], streams[order[-1]])
        if position == "lower":
            pick, other = other, pick
        return _share(pick, other, position, notes), notes
    # jedna warstwa na wspólnej pięciolinii
    s = streams[0]
    if any(len(r.midis) > 1 for r in s):
        return _select(s, position), notes
    sounding = [r for r in s if not r.is_rest]
    stems = {r.stem for r in sounding if r.stem in ("up", "down")}
    if sounding and stems == {"up"} and position == "lower":
        notes.append("tylko laseczki w górę – przyjęto pauzę dolnego głosu")
        return [RawEv(Fraction(0), sum((r.dur for r in s), Fraction(0)), [], [], True)], notes
    if sounding and stems == {"down"} and position == "upper":
        notes.append("tylko laseczki w dół – przyjęto pauzę górnego głosu")
        return [RawEv(Fraction(0), sum((r.dur for r in s), Fraction(0)), [], [], True)], notes
    if sounding:
        notes.append(UNISON_NOTE)
    return s, notes


def _split_by_stems(streams: list[list[RawEv]], notes: list[str]) -> tuple[list[RawEv], list[RawEv]] | None:
    """Wspólna pięciolinia rozrzucona na więcej niż dwie warstwy: głosy rozdziela kierunek laseczek (w górę = górny).
    Zwraca (górny, dolny) albo None, gdy wystarczą dwie zwykłe warstwy lub laseczek nie ma."""
    if len(streams) < 3 or not {"up", "down"} <= {r.stem for s in streams for r in s}:
        return None
    sides: dict[str, list[list[RawEv]]] = {"up": [], "down": []}
    for s in streams:
        n_up, n_down = (sum(r.stem == d for r in s) for d in ("up", "down"))
        main = "up" if n_up > n_down else "down"        # pauzy i nuty bez laseczki idą z resztą swojej warstwy
        for d in sides:
            piece = [r for r in s if (r.stem if r.stem in sides else main) == d]
            if piece:
                sides[d].append(piece)
    out, lost = [], False
    for pieces in (sides["up"], sides["down"]):
        pieces.sort(key=lambda s: -sum(not r.is_rest for r in s))
        line = [replace(r) for r in pieces[0]]
        for r in (r for s in pieces[1:] for r in s):
            twin = next((x for x in line if x.offset == r.offset and not x.is_rest), None)
            if r.is_rest:
                if not _busy(line, r.offset, r.offset + r.dur):
                    line.append(replace(r))
            elif twin and max(twin.midis + r.midis) - min(twin.midis + r.midis) <= 12:
                both = sorted({**dict(zip(twin.midis, twin.names)), **dict(zip(r.midis, r.names))}.items())
                twin.midis, twin.names = [m for m, _n in both], [n for _m, n in both]    # jedna laseczka = jedna wartość
            elif not _busy([x for x in line if not x.is_rest], r.offset, r.offset + r.dur):
                line = [x for x in line if not (x.is_rest and _busy([x], r.offset, r.offset + r.dur))] + [replace(r)]
            else:
                lost = True
        out.append(sorted(line, key=lambda r: r.offset))
    if lost:
        notes.append("Odczyt: program widział tu więcej nut, niż mieszczą dwa głosy – sprawdź")
    return out[0], out[1]


def _pickup_to_solo(measures: list, mi: int, position: str, fifths: int) -> bool:
    """Pojedyncza linia zaczynająca się pauzą, a w następnym takcie śpiewa tylko drugi głos (nasz ma pauzę całotaktową):
    to przedtakt tamtego głosu, nie unisono."""
    if mi + 1 >= len(measures):
        return False
    here = [_raw_events(s, fifths, False) for s in _measure_streams(measures[mi])]
    after = [s for s in (_raw_events(s, fifths, False) for s in _measure_streams(measures[mi + 1])) if s]
    if len(here) != 1 or not here[0] or not here[0][0].is_rest or len(after) != 2:
        return False
    silent = [all(r.is_rest for r in s) for s in after]
    return silent == ([False, True] if position == "lower" else [True, False])


def _busy(s: list[RawEv], t0: Fraction, t1: Fraction) -> bool:
    return any(r.offset < t1 and r.offset + r.dur > t0 for r in s)


def _share(pick: list[RawEv], other: list[RawEv], position: str, notes: list[str]) -> list[RawEv]:
    """Dwa głosy na jednej pięciolinii, ale w tym miejscu zapisane w jednej warstwie (wspólna laseczka albo cała nuta
    bez laseczki). Głos, który milczy, ma w nutach pauzę – jeśli nie ma ani nuty, ani pauzy, jego dźwięk jest
    w akordzie drugiej warstwy."""
    def part(r: RawEv) -> RawEv:
        cut = slice(-1, None) if position == "upper" else slice(0, -1)
        return replace(r, midis=r.midis[cut], names=r.names[cut])

    out = []
    for r in pick:                      # akord w naszej warstwie, a drugi głos nie ma tu nic → akord obu głosów
        if not r.is_rest and len(r.midis) > 1 and not _busy(other, r.offset, r.offset + r.dur):
            own = "up" if position == "upper" else "down"
            if r.stem == own:
                notes.append("Odczyt: akord może należeć do dwóch głosów – sprawdź, która nuta jest Twoja")
            r = part(r)
        twin = next((o for o in other if not o.is_rest and (o.offset, o.dur) == (r.offset, r.dur)), None)
        if twin and len(r.midis) == len(twin.midis) == 1:
            # wspólna główka z dwiema laseczkami bywa czytana raz dobrze, a raz jako nuta nie z tego rejestru
            rest_of = sorted(x for q in pick if q is not r for x in q.midis)
            mid = rest_of[len(rest_of) // 2] if rest_of else None
            cross = r.midis[0] - twin.midis[0] if position == "lower" else twin.midis[0] - r.midis[0]
            if mid is not None and cross >= 10 and abs(r.midis[0] - mid) > 7 >= abs(twin.midis[0] - mid):
                r = replace(r, midis=twin.midis, names=twin.names)
                notes.append("Odczyt: nuta spoza rejestru głosu – przyjęto wspólną nutę obu głosów, sprawdź")
        out.append(r)
    missing = False
    for o in other:
        end = o.offset + o.dur
        if o.is_rest or _busy(pick, o.offset, end):
            continue
        if len(o.midis) > 1:
            out.append(part(o))
        elif o.stem not in ("up", "down"):
            out.append(o)
            notes.append("wspólna nuta obu głosów – przyjęto unisono")
        else:
            missing = True
    if missing:
        notes.append("Odczyt: w części taktu nie ma ani nuty, ani pauzy tego głosu – mogła zginąć nuta")
    return sorted(out, key=lambda r: r.offset)


def _merge_layers(streams: list[list[RawEv]], notes: list[str]) -> list[RawEv]:
    """Osobna pięciolinia z kilkoma warstwami: nuty o tym samym początku i wartości → dwudźwięk; nuty z miejsc,
    w których pierwsza warstwa milczy, też należą do głosu (OMR rozrzuca całe nuty po warstwach)."""
    order = sorted(streams, key=lambda s: -sum(r.dur for r in s if not r.is_rest))
    out = [replace(r) for r in order[0]]
    lost = False
    for s in order[1:]:
        for r in s:
            if r.is_rest:
                continue
            twin = next((x for x in out if not x.is_rest and x.offset == r.offset and x.dur == r.dur), None)
            if twin:
                both = sorted({**dict(zip(twin.midis, twin.names)), **dict(zip(r.midis, r.names))}.items())
                twin.midis, twin.names = [m for m, _n in both], [n for _m, n in both]
                twin.lyrics = twin.lyrics or r.lyrics
            elif not _busy([x for x in out if not x.is_rest], r.offset, r.offset + r.dur):
                out = [x for x in out if not (x.is_rest and x.offset < r.offset + r.dur and x.offset + x.dur > r.offset)]
                out.append(replace(r))
            else:
                lost = True
    if lost:
        notes.append("Odczyt: dwa głosy o różnym rytmie na tej pięciolinii – pokazano jeden, sprawdź")
    return sorted(out, key=lambda r: r.offset)


def _avg_midi_raw(s: list[RawEv]) -> float | None:
    vals = [m for r in s for m in r.midis]
    return sum(vals) / len(vals) if vals else None


def _sounding_at(streams: list[list[RawEv]], t0: Fraction, t1: Fraction) -> set[int]:
    out = set()
    for s in streams:
        for r in s:
            if not r.is_rest and r.offset < t1 and r.offset + r.dur > t0:
                out.update(r.midis)
    return out


def make_cues(streams: list[list[RawEv]], length: Fraction, fifths: int, max_notes: int = 4) -> list[dict]:
    """Współbrzmienie innych głosów w takcie jako uproszczona linia tokenów (akordy dozwolone)."""
    points = {Fraction(0), length}
    for s in streams:
        for r in s:
            if not r.is_rest:
                points.add(min(length, r.offset))
                points.add(min(length, r.offset + r.dur))
    pts = sorted(p for p in points if p <= length)
    segs = []
    for a, b in zip(pts, pts[1:]):
        if b <= a:
            continue
        ms = sorted(_sounding_at(streams, a, b))
        if len(ms) > max_notes:
            ms = ms[-max_notes:]
        onset = any(r.offset == a and not r.is_rest for s in streams for r in s)
        if segs and segs[-1][2] == ms and not onset:
            segs[-1][1] += b - a
        else:
            segs.append([a, b - a, ms])
    out = []
    flats = fifths < 0
    for _, d, ms in segs:
        toks, _tup = _dur_tokens(d)
        for k, t in enumerate(toks):
            if not ms:
                out.append({"lily": f"r{t}"})
            elif len(ms) == 1:
                out.append({"lily": f"{midi_to_pitch(ms[0], flats)}{t}" + ("~" if k < len(toks) - 1 else "")})
            else:
                out.append({"lily": "<" + " ".join(midi_to_pitch(x, flats) for x in ms) + ">" + t
                            + ("~" if k < len(toks) - 1 else "")})
    return out


def raw_to_events(raw: list[RawEv], bar_len: Fraction) -> list[dict]:
    """Zamiana RawEv na zdarzenia JSON (tokeny LilyPond)."""
    out: list[dict] = []
    if raw and all(r.is_rest for r in raw):
        t = dur_to_text(bar_len)
        if t:
            return [{"lily": f"R{t}"}]
    for r in raw:
        toks, tup = _dur_tokens(r.dur)
        for k, t in enumerate(toks):
            last = k == len(toks) - 1
            if r.is_rest:
                ev = {"lily": f"r{t}"}
            else:
                head = r.names[0] if len(r.names) == 1 else "<" + " ".join(r.names) + ">"
                tie = (r.tie_start or not last)
                ev = {"lily": head + t + ("~" if tie else "")
                      + ("(" if r.slur_start and k == 0 else "") + (")" if r.slur_stop and last else "")}
                if k == 0 and r.lyrics:
                    ev["_lyrics"] = dict(r.lyrics)
                if r.fermata and last:
                    ev["fermata"] = True
                if k > 0 or r.tie_stop:
                    ev["_tied_from_prev"] = True
            if tup:
                ev["tuplet"] = tup
            out.append(ev)
    return out


# ------------------------------------------------------------------ cały utwór
TEXT_FORM = [
    (r"d\.?\s*s\.?\s*al\s*fine", "ds_al_fine_at"), (r"d\.?\s*c\.?\s*al\s*fine", "dc_al_fine_at"),
    (r"d\.?\s*s\.?\s*al\s*coda", "ds_al_coda_at"), (r"d\.?\s*c\.?\s*al\s*coda", "dc_al_coda_at"),
    (r"dal\s*segno\s*al\s*fine", "ds_al_fine_at"), (r"da\s*capo\s*al\s*fine", "dc_al_fine_at"),
    (r"^d\.?\s*s\.?$|dal\s*segno", "ds_at"), (r"^d\.?\s*c\.?$|da\s*capo", "dc_at"),
    (r"^fine$", "fine"), (r"to\s*coda", "to_coda"),
]
DYN_VALUES = {"ppp", "pp", "p", "mp", "mf", "f", "ff", "fff", "sf", "sfz", "fp", "sfp", "rfz"}


def score_to_piece(score, voice: str = "A", source: str = "", respell: bool = False,
                   layout: Layout | None = None) -> tuple[dict, list[str]]:
    from music21 import bar, expressions, key as m21key, meter, repeat, spanner, stream, tempo

    warnings: list[str] = []
    tag_slurs(score)
    layout = layout or detect_layout(score)
    if layout.uncertain:
        warnings.append(f"Układ głosów jest niepewny ({layout.description}) – sprawdź, czy to właściwa linia. "
                        "Inną wybierzesz przyciskiem „Głos, klucz i słowa”.")
    if voice not in layout.sources:
        raise VoiceNotFound(f"nie znaleziono głosu {VOICE_NAMES_PL.get(voice, voice)} "
                            f"(układ: {layout.description or 'nieznany'})")
    src = layout.sources[voice]
    part = score.parts[src.staff]
    combined = src.position in ("upper", "lower")
    measures = list(part.getElementsByClass(stream.Measure))
    all_parts_measures = [list(p.getElementsByClass(stream.Measure)) for p in score.parts]

    md = score.metadata
    title = (md.title if md and md.title else "") or (md.movementName if md and md.movementName else "") \
        or Path(source).stem.replace("_", " ")
    piece: dict = {"title": title, "voice": voice, "pages": 1, "form": {}, "measures": [],
                   "composer": (md.composer if md and md.composer else "") or "", "source": Path(source).name,
                   "layout": layout.description}
    piece["clef"] = layout.staves[src.staff].clef
    if voice == "T" and piece.get("clef") == "treble":
        piece["clef"] = "treble_8"

    fifths, cur_time = 0, "4/4"
    form = piece["form"]
    repeats, open_start = [], None
    other_sources = [(k, v) for k, v in layout.sources.items() if k != voice]
    last_num = None

    for mi, m in enumerate(measures):
        meas: dict = {}
        num = m.number if m.number is not None else mi + 1
        if m.numberSuffix:
            meas["n"] = num + 0.5
            meas["partial"] = True
        else:
            meas["n"] = num
            if last_num is not None and num == last_num and mi > 0:
                meas["n"] = num + 0.5
                meas["partial"] = True
        last_num = num
        ks = m.keySignature
        if ks is not None:
            fifths = ks.sharps
            mode = getattr(ks, "mode", "major") if isinstance(ks, m21key.Key) else "major"
            meas["key"] = fifths_to_key(fifths, mode if mode in ("major", "minor") else "major")
        elif mi == 0:
            meas["key"] = "c major"
        ts = m.timeSignature
        if ts is not None:
            cur_time = ts.ratioString
            meas["time"] = cur_time
        elif mi == 0:
            meas["time"] = cur_time
        num_, den_ = (int(x) for x in cur_time.split("/"))
        bar_len = Fraction(num_ * 4, den_)

        # tempo – z dowolnej pięciolinii w tym takcie
        for pm in all_parts_measures:
            if mi < len(pm):
                mm = pm[mi].getElementsByClass(tempo.TempoIndication).first()
                if mm is not None:
                    t: dict = {"text": getattr(mm, "text", None) or None, "bpm": None}
                    try:
                        if isinstance(mm, tempo.MetronomeMark) and mm.number:
                            t["bpm"] = round(float(mm.getQuarterBPM()), 1)
                    except Exception:
                        pass
                    if t["text"] or t["bpm"]:
                        meas["tempo"] = t
                    break

        raw, notes = voice_in_measure(m, src.position, fifths, respell, combined)
        if UNISON_NOTE in notes and _pickup_to_solo(measures, mi, src.position, fifths):
            raw = [RawEv(Fraction(0), sum((r.dur for r in raw), Fraction(0)), [], [], True)]
            notes[notes.index(UNISON_NOTE)] = "Odczyt: przyjęto pauzę, bo w następnym takcie śpiewa tylko drugi głos – sprawdź"
        # rzeczywista długość taktu = koniec widocznych zdarzeń we wszystkich warstwach
        vis_len = Fraction(0)
        for s in _measure_streams(m):
            for r in _raw_events(s, fifths, respell):
                vis_len = max(vis_len, r.offset + r.dur)
        length = vis_len if Fraction(0) < vis_len < bar_len else bar_len
        if length < bar_len and mi == 0 and "partial" not in meas and meas["n"] in (0, 1):
            meas["partial"] = True
        raw = _fill_gaps(raw, length)

        # tekst wspólny pod pięciolinią SA: skopiuj z drugiej warstwy przy tym samym onsecie
        if combined and any(not r.is_rest and not r.lyrics for r in raw):
            others = [_raw_events(s, fifths, respell) for s in _measure_streams(m)]
            for r in raw:
                if r.is_rest or r.lyrics or r.tie_stop:
                    continue
                for s in others:
                    hit = next((o for o in s if o.offset == r.offset and o.lyrics), None)
                    if hit:
                        r.lyrics = dict(hit.lyrics)
                        break
        meas["events"] = raw_to_events(raw, length)
        if m.hasEditorialInformation and m.editorial.get("altxFix"):
            notes.append(m.editorial.altxFix)
        if m.hasEditorialInformation and m.editorial.get("altxRepair"):
            text, moved = m.editorial.altxRepair
            if not combined or src.position == "all" or _touched(m, src.position, moved, fifths, respell):
                notes.append(text)
        if m.hasEditorialInformation and m.editorial.get("altxDoubt") is not None:
            meas["doubt"] = m.editorial.altxDoubt
        if notes:
            meas["flags"] = list(dict.fromkeys(notes))
            meas["confidence"] = "medium"

        # dynamika z pięciolinii głosu
        for d in m.recurse().getElementsByClass("Dynamic"):
            if d.value in DYN_VALUES:
                meas.setdefault("dynamics", d.value)
                break

        # wskazówki w taktach pauzy
        if all(e["lily"].startswith(("r", "R")) for e in meas["events"]):
            cue_streams = []
            for si in layout.solo:
                if mi < len(all_parts_measures[si]):
                    sm = all_parts_measures[si][mi]
                    cue_streams = [_raw_events(s, fifths, respell) for s in _measure_streams(sm)]
                    if any(not r.is_rest for s in cue_streams for r in s):
                        meas["note"] = "śpiewa solista"
                        break
                    cue_streams = []
            if not cue_streams:
                for k, vs in other_sources:
                    pm = all_parts_measures[vs.staff]
                    if mi < len(pm):
                        r2, _ = voice_in_measure(pm[mi], vs.position, fifths, respell, vs.position != "all")
                        cue_streams.append(r2)
            if any(not r.is_rest for s in cue_streams for r in s):
                meas["cues"] = make_cues(cue_streams, length, fifths)

        # forma: repetycje, volty, segno, fine, D.S.
        lb, rb = m.leftBarline, m.rightBarline
        if isinstance(lb, bar.Repeat) and lb.direction == "start":
            open_start = meas["n"]
        if isinstance(rb, bar.Repeat) and rb.direction == "end":
            item = {"start": open_start, "end": meas["n"]}
            if rb.times and rb.times > 2:
                item["times"] = rb.times
            repeats.append(item)
            open_start = None
        if isinstance(rb, bar.Barline) and not isinstance(rb, bar.Repeat):
            if rb.type == "final" and mi < len(measures) - 1:
                meas["bar"] = "|."
            elif rb.type in ("light-light", "double"):
                meas["bar"] = "||"
        for pm in all_parts_measures:
            if mi >= len(pm):
                continue
            for el in pm[mi].recurse():
                cls = type(el).__name__
                if cls == "Segno":
                    form["segno"] = meas["n"]
                elif cls == "Coda":
                    form["coda"] = meas["n"]
                elif cls == "Fine":
                    form["fine"] = meas["n"]
                elif cls in ("DalSegnoAlFine", "DaCapoAlFine", "DalSegnoAlCoda", "DaCapoAlCoda", "DalSegno",
                             "DaCapo"):
                    key = {"DalSegnoAlFine": "ds_al_fine_at", "DaCapoAlFine": "dc_al_fine_at",
                           "DalSegnoAlCoda": "ds_al_coda_at", "DaCapoAlCoda": "dc_al_coda_at",
                           "DalSegno": "ds_at", "DaCapo": "dc_at"}[cls]
                    form[key] = meas["n"]
                elif isinstance(el, expressions.TextExpression):
                    txt = _norm(el.content or "")
                    for pat, key in TEXT_FORM:
                        if re.search(pat, txt):
                            form.setdefault(key, meas["n"])
                            break
        piece["measures"].append(meas)

    if open_start is not None:
        repeats.append({"start": open_start, "end": None})
    # volty (RepeatBracket)
    brackets = [sp for sp in part.recurse().getElementsByClass(spanner.RepeatBracket)] or \
        [sp for sp in score.recurse().getElementsByClass(spanner.RepeatBracket)]
    if brackets:
        idx_of = {id(mm): k for k, mm in enumerate(measures)}
        groups = []
        for br in brackets:
            ms = [idx_of[id(x)] for x in br.getSpannedElements() if id(x) in idx_of]
            if ms:
                groups.append((min(ms), max(ms), br.number))
        groups.sort()
        for rep in repeats:
            end_i = next((k for k, mm in enumerate(piece["measures"]) if mm["n"] == rep["end"]), None)
            if end_i is None:
                continue
            first = [g for g in groups if g[0] <= end_i <= g[1]]
            if first:
                g0 = first[0]
                following = [g for g in groups if g[0] > g0[1]][:3]
                ends = [g0] + [g for g in following if g[0] == (g0[1] + 1) or True][:1]
                rep["endings"] = [[piece["measures"][a]["n"], piece["measures"][b]["n"]] for a, b, _ in ends]
                rep["end"] = rep["endings"][-1][1]
    if repeats:
        form["repeats"] = [r if r.get("endings") or r.get("times") or r["start"] is None or r["end"] is None
                           else [r["start"], r["end"]] for r in repeats]

    _finish_lyrics(piece)
    tidy_arcs(piece)
    return piece, warnings + ([f"Układ: {layout.description}"] if layout.description else [])


CLEF_NAMES = {"treble": "klucz wiolinowy", "treble_8": "klucz wiolinowy z ósemką", "bass": "klucz basowy"}
POSITION_NAMES = {"all": "cała linia", "upper": "górne nuty", "lower": "dolne nuty"}


def score_lines(score, voice: str = "A", respell: bool = False, layout: Layout | None = None) -> list[dict]:
    """Wszystkie linie partytury (każda pięciolinia, a na wspólnej osobno górne i dolne nuty) – do ręcznego
    wskazania właściwej partii. Takty mają te same indeksy co utwór z `score_to_piece`."""
    layout = layout or detect_layout(score)
    default = layout.sources.get(voice)
    out = []
    for st in layout.staves:
        if not st.note_count:
            continue
        for pos in (("upper", "lower", "all") if st.multi_ratio > 0 else ("all",)):
            src = VoiceSource(st.index, pos, voice)
            lay = Layout(layout.staves, {**layout.sources, voice: src}, layout.solo, layout.description)
            piece, _w = score_to_piece(score, voice, "", respell, lay)
            who = [r for r, s in layout.sources.items() if s.staff == st.index and s.position in (pos, "all")]
            role = ("solo" if st.index in layout.solo else "akompaniament" if st.index in layout.skipped
                    else "/".join(VOICE_NAMES_PL[r].lower() for r in who))
            out.append({
                "staff": st.index, "position": pos, "clef": piece.get("clef") or st.clef, "role": role,
                "name": f"{st.index + 1}. pięciolinia od góry, {CLEF_NAMES[st.clef]} – {POSITION_NAMES[pos]}",
                "default": bool(default and default.staff == st.index and default.position == pos),
                "measures": [{k: m[k] for k in ("events", "cues", "flags", "confidence", "note") if k in m}
                             for m in piece["measures"]]})
    return out


def tidy_arcs(piece: dict) -> int:
    """Porządek w łukach: łuk wiązania łączy tylko nuty tej samej wysokości – między różnymi to łuk legato;
    legato między dwiema sąsiednimi nutami tej samej wysokości to wiązanie; łuki bez pary znikają.
    Zwraca liczbę zmienionych zdarzeń."""
    from .model import ev_to_token, parse_events
    flat = []
    for m in piece["measures"]:
        for j, ev in enumerate(parse_events(m.get("events", []))):
            flat.append((m["events"][j], ev, ev_to_token(ev, with_fermata=False)))
    for k, (_e, ev, _t) in enumerate(flat):
        nxt = flat[k + 1][1] if k + 1 < len(flat) else None
        ok = nxt is not None and not nxt.is_rest
        same = ok and bool(set(ev.pitches) & set(nxt.pitches))
        if ev.tie and not same:
            ev.tie = False
            if ok:
                ev.slur_start = nxt.slur_end = True
        elif ev.slur_start and ok and nxt.slur_end and ev.pitches == nxt.pitches:
            ev.slur_start = nxt.slur_end = False
            ev.tie = True
    start = None
    for k, (_e, ev, _t) in enumerate(flat):
        if ev.is_rest:
            ev.slur_start = ev.slur_end = False
            continue
        if ev.slur_end:
            if start is None:
                ev.slur_end = False
            start = None
        if ev.slur_start:
            if start is not None:
                flat[start][1].slur_start = False
            start = k
    if start is not None:
        flat[start][1].slur_start = False
    n = 0
    for e, ev, before in flat:
        now = ev_to_token(ev, with_fermata=False)
        if now != before:
            e["lily"] = now
            e.pop("tie", None)
            n += 1
    return n


def _finish_lyrics(piece: dict) -> None:
    """_lyrics (wszystkie zwrotki) -> syl (zwrotka 1) + lyrics_extra_verses; melizmaty jako '_'."""
    slots = []
    has_lyrics = False
    for mi, meas in enumerate(piece["measures"]):
        for ej, ev in enumerate(meas["events"]):
            if ev["lily"].startswith(("r", "R")):
                slots.append(None)  # pauza przerywa melizmat
                continue
            if ev.pop("_tied_from_prev", False):
                ev.pop("_lyrics", None)
                continue
            slots.append((mi, ej, ev.pop("_lyrics", {})))
            has_lyrics |= bool(slots[-1][2])
    if not has_lyrics:
        return
    verses = sorted({n for s in slots if s for n in s[2]})
    extra: dict[int, list[str]] = {n: [] for n in verses if n != verses[0]}
    prev_has = {n: False for n in verses}
    for s in slots:
        if s is None:
            prev_has = {n: False for n in verses}
            continue
        mi, ej, lyr = s
        for n in verses:
            text = lyr.get(n)
            if text:
                val = text
                prev_has[n] = True
            elif prev_has[n]:
                val = "_"
            else:
                val = ""
            if n == verses[0]:
                if val:
                    piece["measures"][mi]["events"][ej]["syl"] = val
            else:
                extra[n].append(val)
    if extra:
        piece["lyrics_extra_verses"] = [[f"{n}."] + v for n, v in extra.items()]
        piece["verse1_label"] = f"{verses[0]}."


# ------------------------------------------------------------------ wejścia
def find_musescore(settings: dict | None = None) -> Path | None:
    import os
    cands = []
    if settings and settings.get("musescore_path"):
        cands.append(Path(settings["musescore_path"]))
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", "")):
        if base:
            cands += [Path(base) / "MuseScore 4" / "bin" / "MuseScore4.exe",
                      Path(base) / "MuseScore 3" / "bin" / "MuseScore3.exe"]
    return next((c for c in cands if c.exists()), None)


def load_score(path: str | Path, settings: dict | None = None):
    """MusicXML / MXL / MIDI / MSCZ -> music21 Score."""
    from music21 import converter
    p = Path(path)
    ext = p.suffix.lower()
    if ext in (".mscz", ".mscx"):
        ms = find_musescore(settings)
        if not ms:
            raise RuntimeError("Do otwarcia plików MuseScore (.mscz) potrzebny jest zainstalowany MuseScore. "
                               "Zapisz plik w MuseScore jako MusicXML albo zainstaluj MuseScore.")
        import tempfile
        from ..render.audio import run_tool
        out = Path(tempfile.mkdtemp(prefix="altx_mscz_")) / (p.stem + ".musicxml")
        cp = run_tool([ms, "-o", out, p], timeout=180)
        if cp.returncode != 0 or not out.exists():
            raise RuntimeError(f"MuseScore nie przekonwertował pliku: {cp.stderr_text[-500:]}")
        p = out
    if ext in (".mid", ".midi"):
        return converter.parse(str(p), quantizePost=True), True
    return converter.parse(str(p)), False


def file_to_piece(path: str | Path, voice: str = "A", settings: dict | None = None) -> tuple[dict, list[str]]:
    score, is_midi = load_score(path, settings)
    return score_to_piece(score, voice, str(path), respell=is_midi)
