"""Edycja nut w modelu JSON (używane przez edytor w GUI; bez zależności od Qt).

Każda funkcja zmienia `piece` w miejscu. Po edycji wywołaj `after_edit(piece, mi)`, żeby
oznaczyć takt jako sprawdzony przez użytkownika i ponownie zwalidować utwór.
Zwrotki 2+ (`lyrics_extra_verses`) są przypisane do kolejnych miejsc na sylaby w całym utworze –
gdy edycja zmienia liczbę miejsc (nuta ↔ pauza, łuk wiązania, wstawienie/usunięcie), sylaby
pozostałych nut zostają przy swoich nutach.
"""
from __future__ import annotations

import copy
from fractions import Fraction

from .model import (Ev, all_lyric_slots, dur_from_text, ev_to_token, fifths_to_key, index_by_number, iter_measures,
                    key_fifths, key_signature_alters, make_pitch, midi_to_pitch, parse_events, parse_key, pitch_parts,
                    pitch_to_midi)
from .validate import validate_piece

STEPS_ORDER = "cdefgab"
DURATION_KEYS = {"1": "1", "2": "2", "3": "4", "4": "8", "5": "16", "6": "32"}   # klawisz -> wartość
DEFAULT_PITCH = {"S": "d''", "A": "a'", "T": "a", "B": "d"}


class EditError(ValueError):
    pass


# ---------------------------------------------------------------- dostęp
def measure_ctx(piece: dict, mi: int):
    for mc in iter_measures(piece):
        if mc.index == mi:
            return mc
    raise EditError(f"Brak taktu {mi}")


def get_ev(piece: dict, mi: int, ei: int) -> Ev:
    evs = parse_events(piece["measures"][mi].get("events", []))
    if not 0 <= ei < len(evs):
        raise EditError("Nie ma takiego zdarzenia w takcie")
    return evs[ei]


def _write(piece: dict, mi: int, ei: int, ev: Ev) -> None:
    e = piece["measures"][mi]["events"][ei]
    e["lily"] = ev_to_token(ev, with_fermata=False)
    if ev.is_rest:
        e.pop("syl", None)
        e.pop("tie", None)
    if ev.fermata and not e.get("fermata"):
        e["fermata"] = True
    if not ev.fermata:
        e.pop("fermata", None)
    if ev.dyn:
        e["dyn"] = ev.dyn
    if ev.tie:
        e["tie"] = True
    else:
        e.pop("tie", None)


class _VerseGuard:
    """Zachowuje przypisanie sylab zwrotek 2+ do nut przy zmianie liczby miejsc na sylaby."""

    def __init__(self, piece: dict, shift: tuple[int, int, int] | None = None):
        # shift = (mi, od_ei, delta): zdarzenia w takcie mi od indeksu od_ei przesuwają się o delta
        self.piece = piece
        self.shift = shift
        self.old = all_lyric_slots(piece)
        self.verses = piece.get("lyrics_extra_verses") or []

    def _key(self, mi: int, ei: int) -> tuple[int, int]:
        if self.shift and mi == self.shift[0] and ei >= self.shift[1]:
            return mi, ei + self.shift[2]
        return mi, ei

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type or not self.verses:
            return False
        new = all_lyric_slots(self.piece)
        out = []
        for v in self.verses:
            label, syls = v[0], v[1:]
            amap = {}
            for k, (mi, ei) in enumerate(self.old):
                if k < len(syls):
                    amap[self._key(mi, ei)] = syls[k]
            out.append([label] + [amap.get(s, "") for s in new])
        self.piece["lyrics_extra_verses"] = out
        return False


# ---------------------------------------------------------------- wysokość
def pitch_step(piece: dict, mi: int, ei: int, direction: int) -> None:
    """↑/↓: następny stopień gamy (z uwzględnieniem znaków przykluczowych)."""
    ev = get_ev(piece, mi, ei)
    if ev.is_rest:
        return
    alters = key_signature_alters(measure_ctx(piece, mi).key)
    out = []
    for p in ev.pitches:
        step, _alt, octv = pitch_parts(p)
        k = STEPS_ORDER.index(step) + (1 if direction > 0 else -1)
        if k > 6:
            k, octv = 0, octv + 1
        elif k < 0:
            k, octv = 6, octv - 1
        ns = STEPS_ORDER[k]
        out.append(make_pitch(ns, alters.get(ns, 0), octv))
    ev.pitches = out
    _write(piece, mi, ei, ev)


def pitch_alter(piece: dict, mi: int, ei: int, delta: int) -> None:
    """# / b: podwyższenie / obniżenie o półton (ta sama nazwa nuty, maks. podwójny znak)."""
    ev = get_ev(piece, mi, ei)
    if ev.is_rest:
        return
    out = []
    for p in ev.pitches:
        step, alt, octv = pitch_parts(p)
        out.append(make_pitch(step, max(-2, min(2, alt + delta)), octv))
    ev.pitches = out
    _write(piece, mi, ei, ev)


def pitch_octave(piece: dict, mi: int, ei: int, delta: int) -> None:
    ev = get_ev(piece, mi, ei)
    if ev.is_rest:
        return
    ev.pitches = [make_pitch(s, a, o + delta) for s, a, o in (pitch_parts(p) for p in ev.pitches)]
    _write(piece, mi, ei, ev)


def set_pitch(piece: dict, mi: int, ei: int, pitch: str) -> None:
    pitch_to_midi(pitch)
    ev = get_ev(piece, mi, ei)
    with _VerseGuard(piece):
        if ev.is_rest:
            ev.kind = "note"
        ev.pitches = [pitch]
        if ev.kind == "chord":
            ev.kind = "note"
        _write(piece, mi, ei, ev)


# ---------------------------------------------------------------- rytm
def _split_dur(ev: Ev) -> tuple[str, int]:
    base = ev.dur_text.rstrip(".")
    return base, len(ev.dur_text) - len(base)


def set_duration(piece: dict, mi: int, ei: int, base: str) -> None:
    """Klawisze 1–6: cała, półnuta, ćwierćnuta, ósemka, szesnastka, trzydziestodwójka (kropki zostają)."""
    if base in DURATION_KEYS:
        base = DURATION_KEYS[base]
    ev = get_ev(piece, mi, ei)
    _b, dots = _split_dur(ev)
    if ev.kind == "mrest":
        ev.kind = "rest"
        ev.mul = None
    ev.dur_text = base + "." * dots
    ev.dur = dur_from_text(base, "." * dots, ev.mul)
    _write(piece, mi, ei, ev)


def toggle_dot(piece: dict, mi: int, ei: int) -> None:
    ev = get_ev(piece, mi, ei)
    base, dots = _split_dur(ev)
    dots = 0 if dots else 1
    ev.dur_text = base + "." * dots
    _write(piece, mi, ei, ev)


def toggle_tie(piece: dict, mi: int, ei: int) -> None:
    ev = get_ev(piece, mi, ei)
    if ev.is_rest:
        return
    with _VerseGuard(piece):
        ev.tie = not ev.tie
        _write(piece, mi, ei, ev)


def to_rest(piece: dict, mi: int, ei: int) -> None:
    ev = get_ev(piece, mi, ei)
    if ev.is_rest:
        return
    with _VerseGuard(piece):
        ev.kind, ev.pitches, ev.tie = "rest", [], False
        ev.slur_start = ev.slur_end = False
        _write(piece, mi, ei, ev)


def _nearest_pitch(piece: dict, mi: int, ei: int) -> str:
    for m in range(mi, -1, -1):
        evs = parse_events(piece["measures"][m].get("events", []))
        rng = range(ei - 1, -1, -1) if m == mi else range(len(evs) - 1, -1, -1)
        for j in rng:
            if not evs[j].is_rest:
                return evs[j].pitches[-1] if evs[j].kind == "chord" else evs[j].pitches[0]
    return DEFAULT_PITCH.get(piece.get("voice", "A"), "a'")


def to_note(piece: dict, mi: int, ei: int) -> None:
    ev = get_ev(piece, mi, ei)
    if not ev.is_rest:
        return
    with _VerseGuard(piece):
        if ev.kind == "mrest":
            ctx = measure_ctx(piece, mi)
            from .model import dur_to_text, time_to_quarters
            q = time_to_quarters(ctx.time) if not ev.mul else ev.dur
            ev.dur_text = dur_to_text(q) or "1"
            ev.mul = None
        ev.kind, ev.pitches = "note", [_nearest_pitch(piece, mi, ei)]
        _write(piece, mi, ei, ev)


def insert_after(piece: dict, mi: int, ei: int) -> int:
    """Wstaw kopię zdarzenia za nim (bez sylaby). Zwraca indeks nowego zdarzenia."""
    events = piece["measures"][mi]["events"]
    ev = get_ev(piece, mi, ei)
    with _VerseGuard(piece, (mi, ei + 1, 1)):
        new = {"lily": ev_to_token(Ev(kind=ev.kind if ev.kind != "mrest" else "rest", pitches=list(ev.pitches),
                                      dur=ev.dur, dur_text=ev.dur_text))}
        events.insert(ei + 1, new)
    return ei + 1


def delete_event(piece: dict, mi: int, ei: int) -> None:
    events = piece["measures"][mi]["events"]
    if len(events) <= 1:
        raise EditError("Takt musi mieć co najmniej jedno zdarzenie – zamień nutę na pauzę.")
    with _VerseGuard(piece, (mi, ei + 1, -1)):
        events.pop(ei)


# ---------------------------------------------------------------- łuki
def _all_events(piece: dict) -> list[tuple[int, int, Ev]]:
    return [(mc.index, j, ev) for mc in iter_measures(piece) for j, ev in enumerate(mc.events)]


def slurs(piece: dict) -> list[tuple[tuple[int, int], tuple[int, int]]]:
    """Łuki legato jako pary (takt, zdarzenie) początku i końca."""
    out, start = [], None
    for mi, ei, ev in _all_events(piece):
        if ev.slur_end and start is not None:
            out.append((start, (mi, ei)))
            start = None
        if ev.slur_start:
            start = (mi, ei)
    return out


def _set_slur(piece: dict, pos: tuple[int, int], start: bool | None = None, end: bool | None = None) -> None:
    ev = get_ev(piece, *pos)
    if start is not None:
        ev.slur_start = start
    if end is not None:
        ev.slur_end = end
    _write(piece, *pos, ev)


def _next_note(piece: dict, pos: tuple[int, int]) -> tuple[tuple[int, int], Ev] | None:
    """Następne zdarzenie, jeśli jest nutą (pauza przerywa łuk)."""
    evs = _all_events(piece)
    k = next(i for i, (m, e, _ev) in enumerate(evs) if (m, e) == pos)
    if k + 1 < len(evs) and not evs[k + 1][2].is_rest:
        return (evs[k + 1][0], evs[k + 1][1]), evs[k + 1][2]
    return None


def toggle_arc(piece: dict, mi: int, ei: int) -> None:
    """Klawisz T: łuk do następnej nuty. Ta sama wysokość = łuk wiązania (jeden dźwięk), inna = legato."""
    ev = get_ev(piece, mi, ei)
    if ev.is_rest:
        return
    if ev.tie:
        toggle_tie(piece, mi, ei)
        return
    if ev.slur_start:
        slur_remove(piece, mi, ei)
        return
    nxt = _next_note(piece, (mi, ei))
    if nxt is None:
        raise EditError("Za tą nutą nie ma nuty, do której mógłby prowadzić łuk.")
    if set(nxt[1].pitches) & set(ev.pitches):
        toggle_tie(piece, mi, ei)
    else:
        slur_extend(piece, mi, ei)


def slur_extend(piece: dict, mi: int, ei: int) -> None:
    """Klawisz L: łuk legato od zaznaczonej nuty do następnej; każde kolejne naciśnięcie wydłuża go o nutę."""
    pos = (mi, ei)
    if get_ev(piece, mi, ei).is_rest:
        raise EditError("Łuk zaczyna się na nucie, nie na pauzie.")
    current = slurs(piece)
    mine = next((s for s in current if s[0] == pos), None)
    if mine is None:
        nxt = _next_note(piece, pos)
        if nxt is None:
            raise EditError("Za tą nutą nie ma nuty, do której mógłby prowadzić łuk.")
        around = next((s for s in current if s[0] < pos < s[1]), None)
        if around:                      # jeden głos nie ma łuków zagnieżdżonych – poprzedni kończy się tutaj
            _set_slur(piece, around[1], end=False)
            _set_slur(piece, pos, end=True)
        _set_slur(piece, pos, start=True)
        _set_slur(piece, nxt[0], end=True)
        return
    nxt = _next_note(piece, mine[1])
    if nxt is None or any(s[0] == mine[1] for s in current):
        raise EditError("Dalej nie da się wydłużyć łuku (pauza, koniec albo następny łuk).")
    _set_slur(piece, mine[1], end=False)
    _set_slur(piece, nxt[0], end=True)


def slur_remove(piece: dict, mi: int, ei: int) -> None:
    """Shift+L: usuń łuk legato, pod którym jest ta nuta."""
    pos = (mi, ei)
    hits = [s for s in slurs(piece) if s[0] <= pos <= s[1]]
    if not hits:
        raise EditError("Nad tą nutą nie ma łuku legato.")
    a, b = next((s for s in hits if s[0] == pos), hits[0])
    _set_slur(piece, a, start=False)
    _set_slur(piece, b, end=False)


# ---------------------------------------------------------------- dwudźwięki (dwugłos)
def pick_chord_note(piece: dict, mi: int, ei: int, which: str) -> None:
    """Z dwudźwięku zostaw górną („upper”) albo dolną („lower”) nutę."""
    ev = get_ev(piece, mi, ei)
    if ev.kind != "chord" or len(ev.pitches) < 2:
        raise EditError("To jest pojedyncza nuta – nie ma z czego wybierać.")
    ordered = sorted(ev.pitches, key=pitch_to_midi)
    ev.pitches, ev.kind = [ordered[-1] if which == "upper" else ordered[0]], "note"
    _write(piece, mi, ei, ev)


def chord_positions(piece: dict) -> list[tuple[int, int]]:
    return [(mi, ei) for mi, ei, ev in _all_events(piece) if ev.kind == "chord" and len(ev.pitches) > 1]


def pick_all_chords(piece: dict, which: str) -> int:
    pos = chord_positions(piece)
    for mi, ei in pos:
        pick_chord_note(piece, mi, ei, which)
    return len(pos)


# ---------------------------------------------------------------- klucz i tonacja
CLEF_BOTTOM = {"treble": 30, "treble_8": 23, "bass": 18}     # stopień (oktawa*7 + krok) dolnej linii


def _map_pitches(piece: dict, a: int, b: int, fn, cues: bool = False) -> None:
    """fn(nazwa, znaki przykluczowe taktu) -> nazwa; takty a..b włącznie."""
    for mc in list(iter_measures(piece)):
        if not a <= mc.index <= b:
            continue
        alters = key_signature_alters(mc.key)
        for key in ("events", "cues") if cues else ("events",):
            for e, ev in zip(mc.meas.get(key) or [], parse_events(mc.meas.get(key) or [])):
                if ev.is_rest:
                    continue
                ev.pitches = [fn(p, alters) for p in ev.pitches]
                e["lily"] = ev_to_token(ev, with_fermata="\\fermata" in e["lily"])


def _shift_steps(pitch: str, d: int, alters: dict[str, int]) -> str:
    """Przesunięcie o d miejsc na pięciolinii: znak przy nucie zostaje, znaki przykluczowe działają na nowe miejsce."""
    step, alt, octv = pitch_parts(pitch)
    octv, k = divmod(octv * 7 + STEPS_ORDER.index(step) + d, 7)
    new = STEPS_ORDER[k]
    return make_pitch(new, alters.get(new, 0) if alt == alters.get(step, 0) else alt, octv)


def change_clef(piece: dict, new: str, a: int, b: int, current: str, misread: bool = True) -> None:
    """Zmiana klucza w taktach a..b (indeksy).
    misread=True  – klucz był źle odczytany: nuty zostają w tych samych miejscach pięciolinii, zmieniają się dźwięki;
    misread=False – dźwięki zostają, zmienia się tylko zapis (dotyczy całego utworu)."""
    if new not in CLEF_BOTTOM:
        raise EditError(f"Nieznany klucz: {new}")
    whole = a <= 0 and b >= len(piece["measures"]) - 1
    if misread:
        d = CLEF_BOTTOM[new] - CLEF_BOTTOM[current]
        _map_pitches(piece, a, b, lambda p, alt: _shift_steps(p, d, alt))
    if whole or not misread:
        piece["clef"] = new


def change_key(piece: dict, new_key: str, a: int, b: int, misread: bool = True) -> None:
    """Zmiana tonacji w taktach a..b (indeksy).
    misread=True  – źle odczytane znaki przy kluczu: nuty bez własnego znaku przejmują nowe znaki;
    misread=False – dźwięki zostają, zmienia się tylko zapis."""
    new_alters = key_signature_alters(new_key)
    ms = piece["measures"]
    keys = [mc.key for mc in iter_measures(piece)]
    if misread:
        def fn(p, alters):
            step, alt, octv = pitch_parts(p)
            return make_pitch(step, new_alters.get(step, 0), octv) if alt == alters.get(step, 0) else p
        _map_pitches(piece, a, b, fn)
    ms[a]["key"] = new_key
    for i in range(a + 1, b + 1):
        ms[i].pop("key", None)
    if b + 1 < len(ms) and "key" not in ms[b + 1]:
        ms[b + 1]["key"] = keys[b + 1]


def transpose(piece: dict, new_key: str, direction: str = "nearest") -> int:
    """Transpozycja całego utworu (ze wskazówkami innych głosów), tak żeby pierwszy takt był w `new_key`.
    direction: nearest | up | down. Zwraca przesunięcie w półtonach."""
    keys = [mc.key for mc in iter_measures(piece)]
    (old_t, old_m), (new_t, _m) = parse_key(keys[0]), parse_key(new_key)
    semis = (pitch_to_midi(new_t) - pitch_to_midi(old_t)) % 12
    if direction == "down" or (direction == "nearest" and semis > 6):
        semis -= 12 if semis else 0
    s0, a0, o0 = pitch_parts(old_t)
    s1, _a1, _o1 = pitch_parts(new_t)
    base = STEPS_ORDER.index(s1) - STEPS_ORDER.index(s0)
    # ta oktawa stopnia, która najlepiej odpowiada przesunięciu w półtonach
    steps = min((base + 7 * k for k in (-2, -1, 0, 1, 2)), key=lambda d: abs(d * 12 / 7 - semis))
    if not semis and not steps:
        change_key(piece, new_key, 0, len(keys) - 1, misread=False)
        return 0
    flats = key_fifths(new_key) < 0

    def fn(p, _alters):
        step, _alt, octv = pitch_parts(p)
        target = pitch_to_midi(p) + semis
        o2, k = divmod(octv * 7 + STEPS_ORDER.index(step) + steps, 7)
        alt = target - pitch_to_midi(make_pitch(STEPS_ORDER[k], 0, o2))
        return make_pitch(STEPS_ORDER[k], alt, o2) if abs(alt) <= 2 else midi_to_pitch(target, flats)

    _map_pitches(piece, 0, len(keys) - 1, fn, cues=True)
    df = key_fifths(new_key) - key_fifths(keys[0])
    for i, m in enumerate(piece["measures"]):
        if i == 0 or "key" in m:
            f = key_fifths(keys[i]) + df
            f += 12 if f < -7 else -12 if f > 7 else 0
            m["key"] = fifths_to_key(f, parse_key(keys[i])[1])
    return semis


# ---------------------------------------------------------------- inna linia partytury
def replace_measures(piece: dict, start: int, measures: list[dict]) -> int:
    """Zastąp nuty taktów od indeksu `start` nutami innej linii partytury (numery, metrum i forma zostają)."""
    ms = piece["measures"]
    n = 0
    with _VerseGuard(piece):
        for k, src in enumerate(measures):
            if start + k >= len(ms):
                break
            m = ms[start + k]
            for key in ("events", "cues", "note", "flags", "confidence"):
                m.pop(key, None)
            m.update(copy.deepcopy(src))
            m.setdefault("flags", [])
            m["edited"], m["checked"] = True, False
            m["from_line"] = True              # inna linia nut to nie pomyłka odczytu (core/learning.py)
            n += 1
    return n


# ---------------------------------------------------------------- powtórki i volty
JUMPS = {"ds_al_fine_at": "D.S. al Fine", "dc_al_fine_at": "D.C. al Fine", "ds_al_coda_at": "D.S. al Coda",
         "dc_al_coda_at": "D.C. al Coda", "ds_at": "D.S.", "dc_at": "D.C."}
SIGNS = {"segno": "Segno", "fine": "Fine", "to_coda": "To Coda", "coda": "Coda"}


def repeats(piece: dict) -> list[dict]:
    """Powtórki jako słowniki {"start", "end", "endings", "times"} (numery taktów)."""
    out = []
    for r in (piece.get("form") or {}).get("repeats") or []:
        r = dict(r) if isinstance(r, dict) else {"start": r[0], "end": r[1] if len(r) > 1 else None}
        r.setdefault("start", None)
        r.setdefault("end", None)
        out.append(r)
    return out


def _store_repeats(piece: dict, reps: list[dict]) -> None:
    form = piece.setdefault("form", {})
    out = []
    for r in reps:
        r = {k: v for k, v in r.items() if k in ("start", "end") or v}
        out.append([r["start"], r["end"]] if set(r) == {"start", "end"} and None not in r.values() else r)
    if out:
        form["repeats"] = out
    else:
        form.pop("repeats", None)


def _end_mark(r: dict):
    """Takt, po którym stoi kreska z dwiema kropkami (przy voltach – koniec pierwszej)."""
    return r["endings"][0][1] if r.get("endings") else r["end"]


def repeat_marks(piece: dict) -> tuple[set[int], set[int]]:
    """Indeksy taktów z początkiem powtórki (kreska przed taktem) i z końcem (kreska za taktem)."""
    idx = index_by_number(piece)
    starts, ends = set(), set()
    for r in repeats(piece):
        if r["start"] in idx:
            starts.add(idx[r["start"]])
        for rng in (r.get("endings") or [])[:-1]:
            if rng[1] in idx:
                ends.add(idx[rng[1]])
        if not r.get("endings") and r["end"] in idx:
            ends.add(idx[r["end"]])
    return starts, ends


def _pair_marks(piece: dict, starts: set[int], ends: set[int]) -> None:
    """Zbuduj powtórki z kresek: koniec łączy się z najbliższym wcześniejszym początkiem."""
    ms = piece["measures"]
    idx = index_by_number(piece)
    old = {idx.get(_end_mark(r)): r for r in repeats(piece) if _end_mark(r) in idx}
    out, open_starts, prev_end = [], sorted(starts), -1
    for e in sorted(ends):
        cand = [s for s in open_starts if prev_end < s <= e]
        s = cand[-1] if cand else None
        r = {"start": ms[s]["n"] if s is not None else None, "end": ms[e]["n"]}
        prev = old.get(e) or {}
        ok = [rng for rng in prev.get("endings") or [] if idx.get(rng[0], -1) >= (s or 0)]
        if prev.get("endings") and len(ok) == len(prev["endings"]):
            r["endings"], r["end"] = prev["endings"], prev["end"]
        if prev.get("times"):
            r["times"] = prev["times"]
        out.append(r)
        open_starts = [x for x in open_starts if x > e]
        prev_end = e
    out += [{"start": ms[s]["n"], "end": None} for s in open_starts]
    _store_repeats(piece, out)


def toggle_repeat_start(piece: dict, mi: int) -> None:
    starts, ends = repeat_marks(piece)
    _pair_marks(piece, starts ^ {mi}, ends)


def toggle_repeat_end(piece: dict, mi: int) -> None:
    starts, ends = repeat_marks(piece)
    _pair_marks(piece, starts, ends ^ {mi})


def set_first_volta(piece: dict, mi: int) -> None:
    """1. volta zaczyna się w tym takcie (trwa do kreski powtórki, 2. volta – następny takt)."""
    ms, idx, reps = piece["measures"], index_by_number(piece), repeats(piece)
    for r in reps:
        e, s = idx.get(_end_mark(r)), idx.get(r["start"], 0)
        if e is not None and s < mi <= e:
            if e + 1 >= len(ms):
                raise EditError("Za końcem powtórki nie ma już taktu na 2. voltę.")
            last = idx.get(r["end"], e + 1) if r.get("endings") else e + 1
            r["endings"] = [[ms[mi]["n"], ms[e]["n"]], [ms[e + 1]["n"], ms[max(last, e + 1)]["n"]]]
            r["end"] = r["endings"][-1][1]
            _store_repeats(piece, reps)
            return
    raise EditError("Najpierw oznacz koniec powtórki – 1. volta musi leżeć wewnątrz niej.")


def set_second_volta_end(piece: dict, mi: int) -> None:
    ms, idx, reps = piece["measures"], index_by_number(piece), repeats(piece)
    for r in reversed(reps):
        if r.get("endings") and len(r["endings"]) > 1 and mi >= idx.get(r["endings"][-1][0], 10 ** 6):
            r["endings"][-1][1] = r["end"] = ms[mi]["n"]
            _store_repeats(piece, reps)
            return
    raise EditError("Najpierw oznacz 1. voltę.")


def remove_voltas(piece: dict, mi: int) -> None:
    idx, reps = index_by_number(piece), repeats(piece)
    hit = False
    for r in reps:
        if r.get("endings") and idx.get(r["endings"][0][0], 0) <= mi <= idx.get(r["endings"][-1][1], 0):
            r["end"], hit = _end_mark(r), True
            r.pop("endings")
    if not hit:
        raise EditError("Ten takt nie leży w volcie.")
    _store_repeats(piece, reps)


def toggle_sign(piece: dict, mi: int, key: str) -> None:
    """Segno / Fine / Coda / D.S. / D.C. w tym takcie (ponownie – usuń). Skok może być tylko jeden."""
    form, n = piece.setdefault("form", {}), piece["measures"][mi]["n"]
    if form.get(key) == n:
        form.pop(key)
        return
    if key in JUMPS:
        for k in JUMPS:
            form.pop(k, None)
    form[key] = n


# ---------------------------------------------------------------- tekst
def get_syllable(piece: dict, mi: int, ei: int, verse: int = 1) -> str:
    if verse <= 1:
        return piece["measures"][mi]["events"][ei].get("syl") or ""
    slots = all_lyric_slots(piece)
    if (mi, ei) not in slots:
        return ""
    k = slots.index((mi, ei))
    verses = piece.get("lyrics_extra_verses") or []
    if verse - 2 >= len(verses):
        return ""
    syls = verses[verse - 2][1:]
    return syls[k] if k < len(syls) else ""


def set_syllable(piece: dict, mi: int, ei: int, text: str, verse: int = 1) -> None:
    text = text.strip()
    ev = get_ev(piece, mi, ei)
    if ev.is_rest:
        raise EditError("Pauza nie może mieć sylaby.")
    if verse <= 1:
        e = piece["measures"][mi]["events"][ei]
        if text:
            e["syl"] = text
        else:
            e.pop("syl", None)
        return
    slots = all_lyric_slots(piece)
    if (mi, ei) not in slots:
        raise EditError("Ta nuta jest przedłużeniem łuku wiązania – sylaba należy do nuty przed łukiem.")
    k = slots.index((mi, ei))
    verses = piece.setdefault("lyrics_extra_verses", [])
    while len(verses) < verse - 1:
        verses.append([f"{len(verses) + 2}."])
    v = verses[verse - 2]
    while len(v) - 1 < len(slots):
        v.append("")
    v[1 + k] = text


def paste_lyrics(piece: dict, text: str, verse: int = 1, start: tuple[int, int] | None = None) -> int:
    """Rozdziel tekst na sylaby (spacje, łączniki „-”, melizmaty „_”) i przypisz kolejnym nutom.
    „Ho-di-e Chri-stus” → Ho- di- e Chri- stus. Zwraca liczbę przypisanych sylab."""
    import re
    syls: list[str] = []
    for word in text.replace("\n", " ").split():
        if word == "_":
            syls.append("_")
            continue
        parts = [p for p in re.split(r"(?<=-)", word) if p]
        syls.extend(parts)
    slots = all_lyric_slots(piece)
    if start is not None and start in slots:
        slots = slots[slots.index(start):]
    n = 0
    for (mi, ei), s in zip(slots, syls):
        set_syllable(piece, mi, ei, s, verse)
        n += 1
    return n


# ---------------------------------------------------------------- takt
def approve_measure(piece: dict, mi: int) -> None:
    """Użytkownik potwierdza, że takt jest poprawny (zdejmuje flagi odczytu)."""
    meas = piece["measures"][mi]
    meas["checked"] = True
    meas["flags"] = []
    meas["confidence"] = "high"
    validate_piece(piece, piece.get("voice"), reset=True)
    # walidacja mogła dodać flagi rytmiczne – takie zostają (to nie jest kwestia odczytu)


def after_edit(piece: dict, mi: int) -> list[str]:
    """Po edycji: takt sprawdzony przez użytkownika, flagi odczytu zdjęte, ponowna walidacja."""
    meas = piece["measures"][mi]
    meas["checked"] = True
    meas["edited"] = True
    meas["flags"] = []
    meas["confidence"] = "high"
    return validate_piece(piece, piece.get("voice"), reset=True)


def measure_sum_ok(piece: dict, mi: int) -> bool:
    from .model import time_to_quarters
    mc = measure_ctx(piece, mi)
    total = sum((e.dur for e in mc.events), Fraction(0))
    if any(e.kind == "mrest" for e in mc.events):
        return True
    return total == time_to_quarters(mc.time) or bool(mc.meas.get("partial"))
