"""Krok D: walidacja odczytu i automatyczne poprawki; każda podejrzana nuta/takt dostaje flagę "do sprawdzenia".

Sprawdzane: suma wartości w takcie vs metrum, zakres głosu, duże skoki, łuki wiązania między różnymi
wysokościami, takty przesunięte o oktawę (błędnie odczytany klucz – poprawka automatyczna z flagą),
fragmenty powtarzające się z różnymi odczytami, niezgodność z drugim silnikiem (tryb konsensus).
"""
from __future__ import annotations

from fractions import Fraction
from statistics import median

from .model import Ev, iter_measures, midi_to_pitch, parse_events, pitch_to_midi, time_to_quarters, ev_to_token

RANGES = {"S": (60, 81), "A": (55, 76), "T": (48, 69), "B": (40, 62)}   # p. 2D: alt zwykle G3–E5
LOW = "low"
DOUBT = "Odczyt: program nie był pewny tego taktu – sprawdź"      # wahanie czytnika, bez wskazania błędu


def _flag(meas: dict, text: str, level: str = LOW) -> None:
    flags = meas.setdefault("flags", [])
    if text not in flags:
        flags.append(text)
    if level == LOW or meas.get("confidence") in (None, "high"):
        meas["confidence"] = level


def _length(events: list[Ev], sig: Fraction) -> Fraction:
    return sum((sig if (e.kind == "mrest" and not e.mul) else e.dur for e in events), Fraction(0))


def autocorrect_octaves(piece: dict, voice: str | None = None, unison: set[int] | None = None) -> list[int]:
    """Ciągi taktów wyraźnie przesunięte o oktawę względem reszty głosu (typowy błąd OMR: zły klucz
    w jednym systemie) – przesuń o oktawę i oznacz. Zwraca indeksy poprawionych taktów."""
    voice = voice or piece.get("voice", "A")
    lo, hi = RANGES.get(voice, (40, 84))
    ctxs = list(iter_measures(piece))
    meds = []
    allnotes = []
    for mc in ctxs:
        ns = [m for e in mc.events if not e.is_rest for m in e.midis]
        allnotes += ns
        meds.append(median(ns) if ns else None)
    if len(allnotes) < 8:
        return []
    P = median(allnotes)
    changed: list[int] = []
    for direction in (+1, -1):
        i = 0
        while i < len(ctxs):
            m = meds[i]
            if m is None or (m - P) * direction < 6:
                i += 1
                continue
            j = i
            while j + 1 < len(ctxs) and (meds[j + 1] is None or (meds[j + 1] - P) * direction >= 6):
                j += 1
            group = [k for k in range(i, j + 1) if meds[k] is not None]
            notes = [n for k in group for e in ctxs[k].events if not e.is_rest for n in e.midis]
            out_of_range = any(n > hi + 1 for n in notes) if direction > 0 else any(n < lo - 1 for n in notes)
            shifted_ok = all(lo - 3 <= n - 12 * direction <= hi + 3 for n in notes)
            if len(group) <= 2 and unison and set(group) <= unison:
                shifted_ok = False           # krótkie unisono z sąsiednim głosem: zakres sprawdzi validate_piece
            if out_of_range and shifted_ok:
                for k in group:
                    meas = ctxs[k].meas
                    new_events = []
                    for e_json, ev in zip(meas["events"], ctxs[k].events):
                        if not ev.is_rest:
                            ev.pitches = [_shift_octave(p, -direction) for p in ev.pitches]
                            e_json = dict(e_json, lily=ev_to_token(ev, with_fermata="\\fermata" in e_json["lily"]))
                        new_events.append(e_json)
                    meas["events"] = new_events
                    _flag(meas, "przesunięto o oktawę " + ("w dół" if direction > 0 else "w górę")
                          + " (prawdopodobnie źle odczytany klucz) – sprawdź", "medium")
                    changed.append(k)
            i = j + 1
    return sorted(changed)


def _shift_octave(p: str, d: int) -> str:
    """Przesuń nazwę LilyPond o oktawę (d=+1 w górę, -1 w dół)."""
    base = p.rstrip("',")
    marks = p[len(base):]
    octv = marks.count("'") - marks.count(",") + d
    return base + ("'" * octv if octv > 0 else "," * (-octv))


def _beats(q, time: str) -> str:
    """Długość w jednostkach metrum: w 6/8 „5/8 zamiast 6/8”, nie „5/8 zamiast 3/4”."""
    den = str(time).partition("/")[2]
    if den.isdigit():
        x = q * int(den) / 4
        if x == int(x):
            return f"{int(x)}/{den}"
    return _fmt(q)


def validate_piece(piece: dict, voice: str | None = None, reset: bool = True) -> list[str]:
    """Ustawia meas['flags'] i meas['confidence']; zwraca listę komunikatów (po polsku)."""
    voice = voice or piece.get("voice", "A")
    lo, hi = RANGES.get(voice, (36, 90))
    msgs: list[str] = []
    ctxs = list(iter_measures(piece))
    n_meas = len(ctxs)
    prev_note = None
    prev_tie_pitch = None
    sigs: dict[tuple, list[int]] = {}
    for mc in ctxs:
        meas = mc.meas
        if reset:
            keep = [] if meas.get("checked") else [
                f for f in meas.get("flags", []) if "oktaw" in f or "unisono" in f or "laseczki" in f
                or "solista" in f or f.startswith("Odczyt:")]
            meas["flags"] = keep
            if meas.get("checked"):
                meas["confidence"] = "high"
            elif not keep and meas.get("confidence") == LOW:
                meas["confidence"] = "medium"
        label = meas.get("n")
        sig = time_to_quarters(mc.time)
        length = _length(mc.events, sig)
        has, need = _beats(length, mc.time), _beats(sig, mc.time)
        first_or_last = mc.index in (0, n_meas - 1)
        if not mc.events:
            _flag(meas, "pusty takt")
        elif length != sig and not meas.get("partial"):
            if length < sig and first_or_last:
                _flag(meas, f"takt niepełny ({has} z {need}) – przedtakt/zakończenie?", "medium")
            else:
                _flag(meas, f"suma wartości w takcie {has} zamiast {need}")
                msgs.append(f"T. {label}: zła suma wartości rytmicznych ({has} zamiast {need}).")
        elif meas.get("partial"):
            _flag(meas, "takt niepełny (oznaczony) – sprawdź przy zmianie sekcji", "medium")
        for e in mc.events:
            if e.is_rest:
                prev_tie_pitch = None
                continue
            ms = e.midis
            checked = meas.get("checked")   # zatwierdzony przez użytkownika: bez „miękkich” flag
            if not checked and any(m < lo - 2 or m > hi + 2 for m in ms):
                _flag(meas, f"nuta poza typowym zakresem głosu ({midi_to_pitch(min(ms) if min(ms) < lo else max(ms))})")
            if not checked and prev_note is not None and abs(ms[0] - prev_note) > 12:
                _flag(meas, "skok większy niż oktawa", "medium")
            if prev_tie_pitch is not None and prev_tie_pitch != ms:
                _flag(meas, "łuk wiązania między różnymi dźwiękami")
            prev_tie_pitch = ms if e.tie else None
            prev_note = ms[0]
        # do porównania powtórzeń: rytm + sylaby
        syls = tuple(e.syl for e in mc.events if e.syl and e.syl != "_")
        if len(syls) >= 2:
            sigs.setdefault(syls, []).append(mc.index)
    # fragmenty powtarzające się (ten sam tekst) z różnymi wysokościami/rytmem – oznacz do sprawdzenia
    for syls, idxs in sigs.items():
        if len(idxs) < 2:
            continue
        variants = {}
        for i in idxs:
            key = tuple((tuple(e.midis), e.dur) for e in ctxs[i].events)
            variants.setdefault(key, []).append(i)
        if len(variants) > 1:
            groups = sorted(variants.values(), key=len)
            if len(groups[-1]) >= 2:   # większość zgodna – mniejszość podejrzana
                for g in groups[:-1]:
                    for i in g:
                        if not ctxs[i].meas.get("checked"):
                            _flag(ctxs[i].meas, "powtarzający się fragment odczytany inaczej niż pozostałe",
                                  "medium")
    return msgs


def flag_disagreements(piece: dict, other: dict, alignment: list[tuple[int, int | None]]) -> int:
    """Tryb konsensus: oznacz takty, w których drugi silnik odczytał coś innego."""
    from .compare import measure_sig
    n = 0
    a = list(iter_measures(piece))
    b = list(iter_measures(other))
    for i, j in alignment:
        if j is None or measure_sig(a[i]) != measure_sig(b[j]):
            _flag(a[i].meas, "Odczyt: drugi odczyt różni się w tym takcie", "medium")
            n += 1
    return n


# flagi mówiące, że takt na pewno odczytano źle albo nie w całości (nie: „sprawdź na wszelki wypadek”)
BROKEN = ("suma wartości w takcie", "pusty takt", "Odczyt: w części taktu nie ma", "Odczyt: program widział tu więcej nut",
          "nuta poza typowym zakresem")


def is_broken(meas: dict) -> bool:
    return not meas.get("checked") and any(f.startswith(BROKEN) for f in meas.get("flags", []))


def adopt_clean(piece: dict, other: dict, alignment: list[tuple[int, int | None]]) -> int:
    """Takt odczytany źle zastąp tym samym taktem z drugiego odczytu, jeśli tam wszystko się zgadza. Zawsze z flagą."""
    a, b = list(iter_measures(piece)), list(iter_measures(other))
    n = 0
    for i, j in alignment:
        if j is None or not is_broken(a[i].meas) or set(b[j].meas.get("flags") or []) - {DOUBT} or a[i].time != b[j].time or \
                b[j].meas.get("partial") or _length(b[j].events, time_to_quarters(b[j].time)) != time_to_quarters(b[j].time):
            continue
        meas = a[i].meas
        for key in ("events", "cues", "note", "doubt"):
            meas.pop(key, None)
            if key in b[j].meas:
                meas[key] = b[j].meas[key]
        meas["flags"], meas["confidence"] = [], "medium"
        _flag(meas, "Odczyt: takt wzięty z drugiego odczytu tego samego zdjęcia – sprawdź", "medium")
        n += 1
    return n


def _fmt(q: Fraction) -> str:
    q = Fraction(q) / 4
    return f"{q.numerator}/{q.denominator}"


def summary(piece: dict) -> dict:
    total = len(piece["measures"])
    low = sum(1 for m in piece["measures"] if m.get("confidence") == LOW)
    med = sum(1 for m in piece["measures"] if m.get("confidence") == "medium")
    return {"measures": total, "low": low, "medium": med, "high": total - low - med,
            "score": (total - low - 0.5 * med) / total if total else 0.0}
