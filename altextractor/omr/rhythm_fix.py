"""Naprawa wartości nut po OMR na podstawie sumy taktu.

Silnik czasem myli puste główki (półnuta ↔ cała nuta, zgubiona kropka, półnuta jako ćwierćnuta). Jedna taka pomyłka
przesuwa resztę taktu: pojawiają się fałszywe pauzy albo zbędna kreska taktowa. Jeżeli zmiana JEDNEJ wartości daje takt
zgodny z metrum, a pozostałe pięciolinie nie przeczą, poprawka jest wprowadzana i ZAWSZE oznaczana do sprawdzenia
(`measure.editorial.altxFix` → flaga taktu)."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

# wartość odczytana -> (wartość możliwa, koszt); w ćwierćnutach
F = Fraction
ALTERNATIVES = {
    F(4): [(F(2), 1.0), (F(3), 1.5), (F(6), 2.0)],
    F(6): [(F(3), 1.0), (F(4), 1.5)],
    F(3): [(F(2), 1.0), (F(6), 1.5)],
    F(2): [(F(4), 1.0), (F(3), 1.0), (F(1), 1.8)],
    F(1): [(F(2), 1.8), (F(3, 2), 1.5), (F(1, 2), 2.2)],
    F(3, 2): [(F(1), 1.5), (F(3), 2.0)],
    F(1, 2): [(F(1), 2.2)],
}
NAMES = {F(6): "cała z kropką", F(4): "cała nuta", F(3): "półnuta z kropką", F(2): "półnuta",
         F(3, 2): "ćwierćnuta z kropką", F(1): "ćwierćnuta", F(1, 2): "ósemka"}
NOTES = ("Odczyt: poprawiono wartość nuty", "Odczyt: poprawiono rytm", "Odczyt: połączono dwa niepełne takty",
         "Odczyt: skrócono takt", "Odczyt: dodano brakującą pauzę")       # początki uwag o zmianach rytmu
MARGIN = 0.35            # o tyle najlepsza poprawka musi wygrywać z następną


@dataclass
class _Item:
    el: object
    box: object              # Voice albo Measure, w którym leży element
    on: Fraction
    dur: Fraction
    voice: int

    @property
    def end(self) -> Fraction:
        return self.on + self.dur


def _q(x) -> Fraction:
    return Fraction(x).limit_denominator(96)


def _items(m) -> list[_Item]:
    out = []
    for k, box in enumerate(list(m.voices) or [m]):
        for e in box.notesAndRests:
            if e.duration.isGrace or (e.isRest and getattr(e.style, "hideObjectOnPrint", False)):
                continue
            out.append(_Item(e, box, _q(box.elementOffset(e)), _q(e.duration.quarterLength), k))
    return out


def _total(items: list[_Item]) -> Fraction:
    return max((i.end for i in items), default=F(0))


def _onsets(items: list[_Item]) -> set[Fraction]:
    return {i.on for i in items if not i.el.isRest}


def _overlap(items: list[_Item]) -> bool:
    by: dict[int, list[_Item]] = {}
    for i in items:
        by.setdefault(i.voice, []).append(i)
    for v in by.values():
        v.sort(key=lambda i: i.on)
        if any(a.end > b.on for a, b in zip(v, v[1:])):
            return True
    return False


def _variants(items: list[_Item]):
    """Każda zmiana jednej wartości (wszystkich nut o tej samej wartości zaczynających się razem) → nowe pozycje."""
    groups: dict[tuple, list[int]] = {}
    for k, i in enumerate(items):
        if not i.el.isRest:
            groups.setdefault((i.on, i.dur), []).append(k)
    for (on, dur), ks in groups.items():
        for new, cost in ALTERNATIVES.get(dur, []):
            delta = new - dur
            for shift in (True, False):
                out = []
                for k, i in enumerate(items):
                    if k in ks:
                        out.append(_Item(i.el, i.box, i.on, new, i.voice))
                    elif shift and i.on >= on + dur:
                        out.append(_Item(i.el, i.box, i.on + delta, i.dur, i.voice))
                    else:
                        out.append(_Item(i.el, i.box, i.on, i.dur, i.voice))
                if shift and delta < 0 and any(on + new <= i.on < on + dur for k, i in enumerate(items) if k not in ks):
                    continue            # inny głos gra w usuwanym miejscu – czasu nie wolno skrócić
                if shift and delta > 0 and any(i.end == on + dur and k not in ks for k, i in enumerate(items)):
                    continue            # inny głos kończy się tu razem z nutą – powstałaby w nim dziura
                yield out, cost, dur, new


def _lost_rest(items: list[_Item], bar: Fraction, others: list[set[Fraction]]) -> list[_Item] | None:
    """Taktowi brakuje dokładnie jednej pauzy: po jej wstawieniu wszystkie nuty zaczynają się razem z nutami innej,
    poprawnej pięciolinii. Potrzebne są co najmniej dwa wspólne początki i tylko jedno możliwe miejsce."""
    gap = bar - _total(items)
    if gap <= 0 or len(_onsets(items)) < 2:
        return None
    hits = {}
    for at in {i.on for i in items if not i.el.isRest}:
        if any(i.on < at < i.end for i in items):
            continue
        out = [_Item(i.el, i.box, i.on + gap if i.on >= at else i.on,
                     i.dur + gap if i.el.isRest and i.end == at else i.dur, i.voice) for i in items]
        if _onsets(out) in others:
            hits[at] = out
    return next(iter(hits.values())) if len(hits) == 1 else None


def _cut_hole(items: list[_Item], bar: Fraction) -> tuple[list[_Item], list[_Item]] | None:
    """Takt za długi dokładnie o dziurę: w jednym miejscu żaden głos nie ma ani nuty, ani pauzy albo najwyżej trzyma nutę,
    która zaczęła się razem z krótszą nutą drugiego głosu. Zwraca (nowe pozycje, skrócone nuty)."""
    gap = _total(items) - bar
    if gap <= 0 or _overlap(items):
        return None
    hits = []
    for a in {i.end for i in items}:
        b = a + gap
        inside = [i for i in items if i.on < b and i.end > a]
        if b >= _total(items) or not any(i.end == a and not i.el.isRest for i in items) or \
                not any(i.on == b and not i.el.isRest for i in items):
            continue
        if any(i.el.isRest or i.end != b or i.on >= a or not any(q.on == i.on and q.end == a and not q.el.isRest
                                                                  for q in items) for i in inside):
            continue
        out = [_Item(i.el, i.box, i.on - gap if i.on >= b else i.on, a - i.on if i in inside else i.dur, i.voice)
               for i in items]
        hits.append((out, inside))
    return hits[0] if len(hits) == 1 else None


def drop_stray_time(score, before: str | None) -> bool:
    """Strona zaczyna się innym metrum niż to, które obowiązywało, po najwyżej trzech taktach wraca poprzednie, a takty
    pomiędzy wcale nie mają długości tego nowego metrum: to nie zmiana metrum, tylko źle odczytany początek strony."""
    from music21 import meter
    parts = [_bars(p) for p in score.parts]
    if not before or not parts or not all(ms for ms, _b in parts):
        return False
    first = [ms[0].timeSignature for ms, _b in parts]
    if any(t is None or t.ratioString == before for t in first):
        return False
    back = [next((k for k, m in enumerate(ms[1:4], 1) if m.timeSignature is not None), None) for ms, _b in parts]
    if None in back or len(set(back)) != 1 or any(ms[k].timeSignature.ratioString != before
                                                  for (ms, _b), k in zip(parts, back)):
        return False
    lengths = [_total(_items(m)) == b for ms, bars in parts for m, b in list(zip(ms, bars))[:back[0]]]
    if all(lengths):
        return False
    for ms, _b in parts:
        ms[0].replace(ms[0].timeSignature, meter.TimeSignature(before))
        ms[back[0]].remove(ms[back[0]].timeSignature)
    return True


def _tail(items: list[_Item], silent) -> tuple[_Item, Fraction] | None:
    """Dwa głosy w tym samym rytmie, ale ostatnia nuta dolnego (albo górnego) jest dłuższa i zachodzi na pauzę, która
    stoi w nutach raz dla obu. `silent(od, do)` – czy inne pięciolinie też wtedy milczą."""
    by: dict[int, list[_Item]] = {}
    for i in items:
        by.setdefault(i.voice, []).append(i)
    if len(by) != 2:
        return None
    for a, b in (tuple(by.values()), tuple(by.values())[::-1]):
        na, nb = ([i for i in v if not i.el.isRest] for v in (a, b))
        if len(na) != len(nb) or len(na) < 2 or [(i.on, i.dur) for i in na[:-1]] != [(i.on, i.dur) for i in nb[:-1]]:
            continue
        x, y = na[-1], nb[-1]
        rest = next((i for i in a if i.el.isRest and i.on == x.end), None)
        if x.on == y.on and x.dur < y.dur and rest and rest.end >= y.end and silent(x.end, y.end):
            return y, x.dur
    return None


def _best(items: list[_Item], bar: Fraction, others: list[set[Fraction]]):
    """Najlepsza jednoznaczna poprawka albo None. `others` – początki nut w poprawnych taktach innych pięciolinii."""
    found: dict[tuple, tuple] = {}
    for out, cost, dur, new in _variants(items):
        if _total(out) != bar or _overlap(out):
            continue
        ons = _onsets(out)
        if others:
            cost -= max(len(ons & o) / len(ons | o) for o in others if o or ons)
        key = tuple((i.on, i.dur) for i in out)
        if key not in found or cost < found[key][0]:
            found[key] = (cost, out, dur, new)
    ranked = sorted(found.values(), key=lambda x: x[0])
    if not ranked or (len(ranked) > 1 and ranked[1][0] - ranked[0][0] < MARGIN):
        return None
    return ranked[0]


def _apply(m, items: list[_Item], text: str) -> None:
    for i in items:
        if _q(i.el.duration.quarterLength) != i.dur:
            i.el.duration.quarterLength = i.dur
        if _q(i.box.elementOffset(i.el)) != i.on:
            i.box.setElementOffset(i.el, i.on)
    for box in list(m.voices) or [m]:
        for e in list(box.notesAndRests):       # ukryte dopełnienia taktu nie pasują już do nowych pozycji
            if e.isRest and getattr(e.style, "hideObjectOnPrint", False):
                box.remove(e)
    m.coreElementsChanged()
    add_note(m, text)


def count_changed(piece: dict) -> int:
    """W ilu taktach tego głosu program zmienił rytm."""
    return sum(any(part.startswith(NOTES) for f in m.get("flags") or [] for part in f.split("; ")) for m in piece["measures"])


def add_note(m, text: str) -> None:
    """Uwaga do taktu, która po wyodrębnieniu głosu staje się jego ostrzeżeniem."""
    old = m.editorial.get("altxFix") if m.hasEditorialInformation else None
    if not old:
        m.editorial.altxFix = text
    elif text not in old:
        m.editorial.altxFix = f"{old}; {text}"


def _bars(part) -> tuple[list, list[Fraction]]:
    from music21 import stream
    ms, bars, cur = list(part.getElementsByClass(stream.Measure)), [], F(4)
    for m in ms:
        if m.timeSignature is not None:
            cur = _q(m.timeSignature.barDuration.quarterLength)
        bars.append(cur)
    return ms, bars


def _merge_extra(parts: list[tuple[list, list[Fraction]]], counts: list[int], score) -> int:
    """Pięciolinia ma o jeden takt więcej niż pozostałe: dwa sąsiednie takty, które razem (po jednej poprawce) dają
    pełny takt, rozdzieliła fałszywa kreska."""
    from collections import Counter
    want, n = Counter(counts).most_common(1)[0]
    done = 0
    if n < 2:
        return 0
    for pi, (ms, bars) in enumerate(parts):
        if len(ms) != want + 1:
            continue
        ref = [[_items(q[k]) for q, _b in parts if len(q) == want] for k in range(want)]
        options = []
        for k in range(len(ms) - 1):
            a, b = _items(ms[k]), _items(ms[k + 1])
            ta, tb, bar = _total(a), _total(b), bars[k]
            if not a or not b or (ta == bar and tb == bar):
                continue
            joined = a + [_Item(i.el, i.box, i.on + ta, i.dur, i.voice + 100) for i in b]
            others = [_onsets(x) for x in ref[k] if _total(x) == bar]
            if ta + tb == bar:
                options.append((0.0, k, joined, None))
            else:
                hit = _best(joined, bar, others)
                if hit:
                    options.append((hit[0] + 1.0, k, hit[1], hit))
        options.sort(key=lambda x: x[0])
        if not options or (len(options) > 1 and options[1][0] - options[0][0] < MARGIN):
            continue
        _c, k, items, _hit = options[0]
        _join(ms[k], ms[k + 1], items)
        part = list(score.parts)[pi]
        part.remove(ms[k + 1])
        for m in ms[k + 2:]:
            if m.number:
                m.number -= 1
        done += 1
    return done


def _join(a, b, items: list[_Item]) -> None:
    """Przenieś nuty taktu b do taktu a (warstwa do warstwy) i ustaw nowe pozycje."""
    from music21 import stream
    boxes_a, boxes_b = list(a.voices), list(b.voices)
    if not boxes_a and boxes_b:                       # takt a bez warstw: zrób mu warstwę
        v = stream.Voice(id="1")
        for e in list(a.notesAndRests):
            off = a.elementOffset(e)
            a.remove(e)
            v.insert(off, e)
        a.insert(0, v)
        boxes_a = [v]
    moved = []
    for i in items:
        if i.voice < 100:
            box = boxes_a[min(i.voice, len(boxes_a) - 1)] if boxes_a else a
        else:
            k = i.voice - 100
            i.box.remove(i.el)
            if boxes_a:
                while k >= len(boxes_a):
                    v = stream.Voice(id=str(len(boxes_a) + 1))
                    a.insert(0, v)
                    boxes_a.append(v)
                box = boxes_a[k]
            else:
                box = a
            box.insert(i.on, i.el)
        moved.append(_Item(i.el, box, i.on, i.dur, i.voice))
    if b.rightBarline is not None:
        a.rightBarline = b.rightBarline
    _apply(a, moved, "Odczyt: połączono dwa niepełne takty (fałszywa kreska taktowa) – sprawdź rytm")


def fix_score(score, merge: bool = True) -> int:
    """Popraw w miejscu; zwraca liczbę zmienionych taktów."""
    parts = [_bars(p) for p in score.parts]
    done = 0
    counts = [len(ms) for ms, _b in parts]
    if merge and len(set(counts)) == 2 and max(counts) - min(counts) == 1:
        done += _merge_extra(parts, counts, score)
        parts = [_bars(p) for p in score.parts]
    aligned = len({len(ms) for ms, _b in parts}) == 1
    n = max((len(ms) for ms, _b in parts), default=0)
    for k in range(n if aligned else 0):
        read = [(ms[k], bars[k], _items(ms[k])) for ms, bars in parts]
        for j, (m, bar, it) in enumerate(read):
            if not it or _total(it) != bar:
                continue
            same = [o for i, (_m, _b, o) in enumerate(read) if i != j and o and _onsets(o) == _onsets(it)]
            hit = _tail(it, lambda a, b: bool(same) and not any(
                not i.el.isRest and i.on < b and i.end > a for o in same for i in o))
            if hit:
                note, new = hit
                old = note.dur
                note.dur = new
                _apply(m, it, f"Odczyt: poprawiono wartość nuty ({NAMES.get(old, old)} → {NAMES.get(new, new)}), "
                              "bo pozostałe głosy mają tu pauzę – sprawdź")
                done += 1
    for k in range(n):
        column = [(ms[k], bars[k]) for ms, bars in parts if k < len(ms)]
        read = [(m, bar, _items(m)) for m, bar in column]
        good = [_onsets(it) for _m, bar, it in read if it and _total(it) == bar and any(not i.el.isRest for i in it)]
        for j, (m, bar, it) in enumerate(read):
            hit = _cut_hole(it, bar) if it else None
            if hit:
                out, cut = hit
                old = {i.dur for i in cut}
                _apply(m, out, "Odczyt: skrócono takt o puste miejsce, w którym nie było ani nuty, ani pauzy – sprawdź rytm"
                       if len(old) != 1 else f"Odczyt: poprawiono wartość nuty ({NAMES.get(min(old), min(old))} → krótsza), "
                                             "żeby takt zgadzał się z metrum – sprawdź")
                read[j] = (m, bar, _items(m))
                done += 1
        bad = [(m, bar, it) for m, bar, it in read if it and _total(it) != bar]
        if not bad or (k in (0, n - 1) and all(_total(it) < bar for _m, bar, it in bad)):
            continue            # przedtakt i niepełny ostatni takt są w porządku
        totals = {_total(it) for _m, _b, it in read if it}
        if len(read) > 1 and len(totals) == 1:
            continue            # wszystkie pięciolinie mają tę samą „złą” długość – raczej źle odczytane metrum
        for m, bar, it in bad:
            whole = _lost_rest(it, bar, good) if aligned else None
            if whole:
                _apply(m, whole, "Odczyt: dodano brakującą pauzę, żeby takt zgadzał się z drugą pięciolinią – sprawdź")
                done += 1
                continue
            hit = _best(it, bar, good if aligned else [])
            if hit:
                _cost, out, dur, new = hit
                _apply(m, out, f"Odczyt: poprawiono wartość nuty ({NAMES.get(dur, dur)} → {NAMES.get(new, new)}), "
                               "żeby takt zgadzał się z metrum – sprawdź")
                done += 1
    return done
