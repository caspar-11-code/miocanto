"""Przegrupowanie wyniku OMR, w którym pięciolinie nie zostały połączone w systemy.

homr na zdjęciach z wygiętą kartką często nie rozpoznaje klamry systemu i zwraca jedną partię,
w której kolejne pięciolinie (SA, TB, SA, TB, …) są sklejone jedna po drugiej i rozdzielone
znacznikiem <print new-system="yes"/> (czasem dwie partie „Piano”, z których druga jest w
większości pusta). Ten moduł:
  1. spłaszcza wszystkie niepuste wiersze (pięciolinie) w kolejności z góry na dół,
  2. grupuje je w systemy według kluczy (nowy system zaczyna się po pięciolinii w kluczu F);
     fragment bez klucza F dzieli na systemy o typowej liczbie pięciolinii i poprawia w ostatniej
     pięciolinii klucz G odczytany zamiast F,
  3. nadaje pięcioliniom systemu role (Solo / Sopran Alt / Tenor Bass albo S/A/T/B) na podstawie
     liczby wiarygodnych pięciolinii, scalając rozcięte i pomijając nadmiarowe wiersze,
  4. składa nazwane partie z równą liczbą taktów (brakujące takty = pauzy).
Systemy, w których coś się nie zgadzało, są zwracane jako zakresy taktów do oznaczenia flagą
(nie twierdzimy, że odczyt jest pewny).
"""
from __future__ import annotations

import copy
from collections import Counter
from dataclasses import dataclass, field

from music21 import clef as m21clef
from music21 import layout, note, stream

ROLE_ORDER = ["solo", "S", "A", "SA", "T", "TB", "B"]
ROLE_NAMES = {"solo": "Solo", "S": "Sopran", "A": "Alt", "SA": "Sopran Alt", "T": "Tenor",
              "TB": "Tenor Bass", "B": "Bass"}


@dataclass
class Line:
    sign: str                       # 'G', 'F', 'C'
    measures: list = field(default_factory=list)
    clef: object = None
    key: object = None              # tonacja obowiązująca na początku wiersza
    time: object = None             # metrum obowiązujące na początku wiersza
    fixed_clef: bool = False        # klucz poprawiony (G odczytany zamiast F)

    @property
    def n(self) -> int:
        return len(self.measures)

    def has_content(self) -> bool:
        return any(len(m.recurse().notesAndRests) for m in self.measures)


@dataclass
class RegroupResult:
    score: stream.Score
    changed: bool
    uncertain: list[tuple[int, int, str]]   # (pierwszy, ostatni indeks taktu, opis)
    warnings: list[str]
    systems: list[list[str]] = field(default_factory=list)   # role pięciolinii w kolejnych systemach


def _sign(c) -> str:
    s = getattr(c, "sign", None) or "G"
    return "F" if s == "F" else ("C" if s == "C" else "G")


def split_lines(part: stream.Part) -> list[Line]:
    lines: list[Line] = []
    cur_clef, cur_key, cur_time = m21clef.TrebleClef(), None, None
    for m in part.getElementsByClass(stream.Measure):
        new = any(getattr(sl, "isNew", False) for sl in m.getElementsByClass(layout.SystemLayout))
        if m.clef is not None:
            cur_clef = m.clef
        if not lines or new:
            lines.append(Line(_sign(cur_clef), clef=cur_clef, key=cur_key, time=cur_time))
        if m.keySignature is not None:
            cur_key = m.keySignature
            if not lines[-1].measures:
                lines[-1].key = cur_key
        if m.timeSignature is not None:
            cur_time = m.timeSignature
            if not lines[-1].measures:
                lines[-1].time = cur_time
        lines[-1].measures.append(m)
    return lines


def flat_lines(score: stream.Score) -> tuple[list[Line], bool]:
    """Wszystkie niepuste pięciolinie z góry na dół. Zwraca (wiersze, czy_wynik_wymaga_przegrupowania)."""
    per_part = [split_lines(p) for p in score.parts]
    if not per_part:
        return [], False
    if len(per_part) == 1:
        lines = [ln for ln in per_part[0] if ln.has_content()]
        signs = {ln.sign for ln in lines}
        return lines, len(lines) >= 2 and "F" in signs and signs != {"F"}
    # wiele partii: przegrupowanie potrzebne tylko, gdy w którejś partii są puste wiersze systemów
    n_sys = max(len(x) for x in per_part)
    if any(len(x) != n_sys for x in per_part):
        return [], False
    empty = sum(1 for x in per_part for ln in x if not ln.has_content())
    if empty == 0:
        return [], False
    lines = []
    for i in range(n_sys):
        for x in per_part:
            if x[i].has_content():
                lines.append(x[i])
    return lines, True


def _drop_fragments(lines: list[Line]) -> tuple[list[Line], int]:
    """Usuwa jednotaktowe strzępy między pełnymi wierszami (artefakty odczytu)."""
    out, dropped = [], 0
    for i, ln in enumerate(lines):
        prev_n = lines[i - 1].n if i > 0 else 99
        next_n = lines[i + 1].n if i + 1 < len(lines) else 99
        if ln.n <= 1 and prev_n >= 3 and next_n >= 3:
            dropped += 1
            continue
        out.append(ln)
    return out, dropped


def _fix_clef_g_to_f(ln: Line) -> None:
    """Pięciolinia odczytana w kluczu G, a w rzeczywistości w kluczu F: przesunięcie o 12 stopni w dół."""
    alters = {}
    if ln.key is not None:
        for p in ln.key.alteredPitches:
            alters[p.step] = p.alter
    for m in ln.measures:
        for n in m.recurse().notes:
            for p in getattr(n, "pitches", [getattr(n, "pitch", None)]):
                if p is None:
                    continue
                implied = (p.alter == alters.get(p.step, 0.0))
                p.diatonicNoteNum = p.diatonicNoteNum - 12
                if implied:
                    a = alters.get(p.step, 0.0)
                    p.accidental = None if a == 0 else a
        for c in list(m.getElementsByClass(m21clef.Clef)):
            m.replace(c, m21clef.BassClef())
    ln.sign, ln.clef, ln.fixed_clef = "F", m21clef.BassClef(), True


def group_systems(lines: list[Line]) -> list[list[Line]]:
    """Nowy system zaczyna się, gdy po pięciolinii w kluczu F pojawia się pięciolinia G/C.
    Odcinek bez klucza F dzielony jest na systemy o typowej liczbie pięciolinii."""
    raw: list[list[Line]] = []
    for ln in lines:
        if not raw or (raw[-1][-1].sign == "F" and ln.sign != "F"):
            raw.append([ln])
        else:
            raw[-1].append(ln)
    good = [len(s) for s in raw if s[-1].sign == "F" and len(s) <= 4]
    k = Counter(good).most_common(1)[0][0] if good else 2
    out: list[list[Line]] = []
    for s in raw:
        if s[-1].sign == "F" and len(s) <= 5:
            out.append(s)
            continue
        # odcinek bez F (klucz F odczytany jako G) albo zbyt długi: dziel po k pięciolinii
        for i in range(0, len(s), k):
            sysl = s[i:i + k]
            if len(sysl) >= 2 and sysl[-1].sign != "F":
                _fix_clef_g_to_f(sysl[-1])
            out.append(sysl)
    return out


def _plausible(n: int, ref: int) -> bool:
    return abs(n - ref) <= max(1, round(ref * 0.25))


def _assign_roles(sysl: list[Line]) -> tuple[dict[str, Line], str]:
    """Role pięciolinii systemu. Zwraca ({rola: wiersz}, opis problemów)."""
    notes: list[str] = []
    g = [ln for ln in sysl if ln.sign != "F"]
    f = [ln for ln in sysl if ln.sign == "F"]
    if f:
        ref = Counter(ln.n for ln in f).most_common(1)[0][0]
    else:
        ref = Counter(ln.n for ln in g).most_common(1)[0][0]
    # rozcięta pięciolinia: dwa sąsiednie wiersze G, które razem dają właściwą liczbę taktów
    i = 0
    while i < len(g) - 1:
        if not _plausible(g[i].n, ref) and not _plausible(g[i + 1].n, ref) and g[i].n + g[i + 1].n == ref:
            g[i].measures = g[i].measures + g[i + 1].measures
            notes.append(f"scalono dwa fragmenty pięciolinii ({g[i].n - g[i + 1].n}+{g[i + 1].n} t.)")
            g.pop(i + 1)
        i += 1
    good_g = [ln for ln in g if _plausible(ln.n, ref)]
    if not good_g and g:
        good_g = [min(g, key=lambda ln: abs(ln.n - ref))]
    for ln in g:
        if ln not in good_g:
            notes.append(f"pominięto nadmiarowy wiersz ({ln.n} t.)")
    roles: dict[str, Line] = {}
    if len(f) >= 2:
        roles["T"], roles["B"] = f[0], f[1]
        if len(good_g) >= 2:
            roles["S"], roles["A"] = good_g[-2], good_g[-1]
            if len(good_g) > 2:
                roles["solo"] = good_g[0]
        elif good_g:
            roles["SA"] = good_g[0]
    else:
        if len(good_g) >= 3:
            roles["S"], roles["A"], roles["T"] = good_g[-3], good_g[-2], good_g[-1]
            if len(good_g) > 3:
                roles["solo"] = good_g[0]
            if f:
                roles["B"] = f[0]
        else:
            if len(good_g) == 2:
                roles["solo"], roles["SA"] = good_g[0], good_g[1]
            elif good_g:
                roles["SA"] = good_g[0]
            if f:
                roles["TB"] = f[0]
            else:
                notes.append("brak pięciolinii w kluczu F")
    if any(ln.fixed_clef for ln in roles.values()):
        notes.append("klucz F odczytany jako G – poprawiono")
    return roles, "; ".join(notes)


def _target_role(roles: dict[str, Line], voice: str) -> str | None:
    v = voice.upper()[:1]
    pref = {"S": ["S", "SA"], "A": ["A", "SA"], "T": ["T", "TB"], "B": ["B", "TB"]}.get(v, ["SA"])
    for r in pref:
        if r in roles:
            return r
    return None


def _rest_measure(time_sig) -> stream.Measure:
    ql = time_sig.barDuration.quarterLength if time_sig is not None else 4.0
    m = stream.Measure()
    r = note.Rest(quarterLength=ql)
    r.fullMeasure = True
    m.append(r)
    return m


def regroup_score(score: stream.Score, voice: str = "A") -> RegroupResult:
    lines, needed = flat_lines(score)
    if not needed:
        return RegroupResult(score, False, [], [])
    lines, dropped = _drop_fragments(lines)
    systems = group_systems(lines)
    assigned = [_assign_roles(s) for s in systems]
    used_roles = [r for r in ROLE_ORDER if any(r in a[0] for a in assigned)]
    if not used_roles:
        return RegroupResult(score, False, [], [])
    parts = {r: stream.Part() for r in used_roles}
    part_key = {r: None for r in used_roles}
    part_time = {r: None for r in used_roles}
    has_clef = {r: False for r in used_roles}
    uncertain: list[tuple[int, int, str]] = []
    cur_time = None
    idx = 0
    for si, (roles, note_txt) in enumerate(assigned):
        tr = _target_role(roles, voice)
        counts = {r: ln.n for r, ln in roles.items()}
        n = counts.get(tr) if tr else (max(counts.values()) if counts else 0)
        if not n:
            continue
        mismatch = len(set(counts.values())) > 1
        for r in used_roles:
            ln = roles.get(r)
            src = ln.measures[:n] if ln else []
            tsig = ln.time if ln and ln.time is not None else cur_time
            for q in range(n):
                if q < len(src):
                    m = copy.deepcopy(src[q])
                    for sl in list(m.getElementsByClass(layout.SystemLayout)):
                        m.remove(sl)
                    if ln.fixed_clef and q == 0 and m.clef is None:
                        m.insert(0, m21clef.BassClef())
                else:
                    m = _rest_measure(part_time[r] or tsig)
                m.number = idx + q + 1
                if q == 0:
                    if not has_clef[r] and m.clef is None:
                        c = copy.deepcopy(ln.clef) if ln and ln.clef is not None else (
                            m21clef.BassClef() if r in ("T", "TB", "B") else m21clef.TrebleClef())
                        m.insert(0, c)
                    if ln and ln.key is not None and m.keySignature is None and (
                            part_key[r] is None or part_key[r].sharps != ln.key.sharps):
                        m.insert(0, copy.deepcopy(ln.key))
                    if part_time[r] is None and m.timeSignature is None and tsig is not None:
                        m.insert(0, copy.deepcopy(tsig))
                if m.clef is not None:
                    has_clef[r] = True
                if m.keySignature is not None:
                    part_key[r] = m.keySignature
                if m.timeSignature is not None:
                    part_time[r] = m.timeSignature
                    cur_time = m.timeSignature
                parts[r].append(m)
        if mismatch or note_txt:
            desc = note_txt or ("pięciolinie systemu mają różną liczbę taktów ("
                                + "/".join(str(counts[r]) for r in ROLE_ORDER if r in counts) + ")")
            uncertain.append((idx, idx + n - 1, f"Odczyt: system {si + 1} – {desc}; sprawdź takty"))
        idx += n
    out = stream.Score()
    for r in used_roles:
        parts[r].partName = ROLE_NAMES[r]
        out.insert(0, parts[r])
    warnings = [f"Pięciolinie nie były połączone w systemy – przegrupowano {len(lines)} wierszy w "
                f"{len(systems)} systemów ({', '.join(ROLE_NAMES[r] for r in used_roles)})."]
    if dropped:
        warnings.append(f"Pominięto {dropped} jednotaktowych fragmentów odczytu.")
    if uncertain:
        warnings.append(f"Niepewny podział w {len(uncertain)} systemach – takty oznaczone do sprawdzenia.")
    return RegroupResult(out, True, uncertain, warnings,
                         [[r for r in ROLE_ORDER if r in a[0]] for a in assigned])
