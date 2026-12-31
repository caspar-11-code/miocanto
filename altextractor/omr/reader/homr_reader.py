# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 MioCanto
#
# This file runs inside homr (https://github.com/liebharc/homr, AGPL-3.0) and is licensed under the GNU Affero General Public
# License version 3. The rest of MioCanto starts it as a separate program and keeps its own licence. The text of the AGPL is in
# licenses/reader/homr-LICENSE. There is no warranty.
"""Uruchamia czytnik homr i dokłada do niego dwie rzeczy, z których sam homr nie korzysta:

1. Przy każdym znaku sieć podaje, jak bardzo jest pewna i co jeszcze brała pod uwagę. Gdy rytm taktu nie zgadza się z metrum,
   próbujemy jej dalszych propozycji (najtańszej zmiany, po której każdy głos wypełnia takt). Takt, który się zgadza, zostaje
   nietknięty. Każda zmiana jest zapisana, żeby program oznaczył takt do sprawdzenia.
2. Dla każdego taktu liczymy szansę, że jest odczytany źle. Wagi (WEIGHTS) są jedne dla wszystkich i pochodzą tylko z naszych
   sztucznych stron, nie z nut użytkownika.

Wynik: <obraz>.musicxml jak w homr oraz <obraz>.json: {"parts": [[takt, …], …]}, takt = {"doubt", "fixed", "moved", "f"} albo null.
Uruchamiać Pythonem czytnika:  python homr_reader.py --no-title strona.png      (MIOCANTO_REPAIR=0 wyłącza zmiany rytmu)
Rachunki poniżej potrzebują tylko numpy; homr jest wczytywany dopiero przy uruchomieniu."""
from __future__ import annotations

import itertools
import json
import os
import re
import sys
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

import numpy as np

WHOLE = 768                                     # cała nuta w jednostkach czasu
HEADS = ("rhythm", "pitch", "lift", "position")
NOTE, REST = 1, 2
PRICE, STEP, TOP, MOST = 4.0, 0.5, 14, 4        # ile może „kosztować” zmiana, dopłata za każdą, ile propozycji, ile zmian naraz

# szansa błędu w takcie: regresja logistyczna na 70 sztucznych stronach. Kolejność jak w features(): stała, najgorszy rytm, wysokość,
# znak i położenie, średnia, czy suma taktu się nie zgadza, czy jest dziura w głosie, ile jest znaków
MEAN = (0.0, -1.99725, -6.65407, -7.72162, -7.75417, -5.50621, 0.06925, 0.17159, 1.89128)
SCALE = (1.0, 0.50419, 2.55777, 2.80838, 2.67371, 0.92528, 0.25387, 0.37702, 0.38203)
WEIGHTS = (-2.8351, 0.37911, 1.11356, 0.63723, -0.22303, 0.2124, 0.23814, 2.34681, 0.02777)


def duration(token: str) -> int:
    """Długość znaku rytmu (note_4., rest_8, note_12…); 0 dla przednutek, pauz wielotaktowych i znaków bez czasu."""
    m = re.fullmatch(r"(?:note|rest)_(\d+)(\.*)", token)
    if not m or (m[1] == "0" and not m[2]):     # note_0/rest_0: „cały takt”, bez własnej długości
        return 0
    n, dots = int(m[1]), len(m[2])
    return int((Fraction(1, n) if n else Fraction(1)) * (2 - Fraction(1, 2 ** dots)) * WHOLE)


class Tokens:
    """Znaki rytmu czytnika: numer wyjścia sieci, długość, rodzaj."""

    def __init__(self, vocab: dict[str, int]):
        self.index = vocab
        self.name = {i: t for t, i in vocab.items()}
        n = max(vocab.values()) + 1
        self.dur, self.kind = np.zeros(n, int), np.zeros(n, int)
        for t, i in vocab.items():
            self.dur[i] = duration(t)
            if self.dur[i]:
                self.kind[i] = NOTE if t.startswith("note") else REST


class Bar:
    """Jeden takt jednej pięciolinii. groups: znaki brzmiące od tej samej chwili; r: ich znaki rytmu."""

    def __init__(self, groups: list[list], tokens: Tokens, length: int | None):
        self.t, self.length = tokens, length
        self.symbols = [s for g in groups for s in g]
        self.pos = [s.position for s in self.symbols]
        self.r = np.array([tokens.index[s.rhythm] for s in self.symbols], int)
        self.groups, k = [], 0
        for g in groups:
            if g:
                self.groups.append(list(range(k, k + len(g))))
                k += len(g)
        self.fixed: list[list[str]] = []
        self.moved: list[list] = []             # znaki, które po naprawie trwają inaczej albo leżą gdzie indziej

    def starts(self, r) -> list[int]:
        """Początek każdej grupy, liczony tak jak w homr: gdy skończy się najwcześniej kończąca się nuta, ale nie zanim
        skończą się wcześniejsze nuty tych samych głosów."""
        dur, now, sounding, free, out = self.t.dur[r], 0, [], {}, []
        for idx in self.groups:
            now = max([now] + [free.get(self.pos[i], 0) for i in idx])
            sounding = [e for e in sounding if e > now]
            out.append(now)
            for i in sorted(idx, key=lambda i: -dur[i]):
                free[self.pos[i]] = now + dur[i]
            sounding += [now + dur[i] for i in idx]
            now = min(sounding)
            sounding = [e for e in sounding if e > now]
        return out

    def spans(self, r) -> tuple[dict[str, set], set]:
        """Odcinki czasu każdego głosu i osobno pauzy (pauza zapisana raz bywa wspólna dla dwóch głosów)."""
        dur, voices, rests = self.t.dur[r], defaultdict(set), set()
        for s, idx in zip(self.starts(r), self.groups):
            for i in idx:
                e = (s, s + int(dur[i]))
                voices[self.pos[i]].add(e)
                if self.t.kind[r[i]] == REST:
                    rests.add(e)
        return voices, rests

    def total(self, r=None) -> int:
        voices, _ = self.spans(self.r if r is None else r)
        return max((e for v in voices.values() for _s, e in v), default=0)

    def fits(self, r=None) -> bool:
        """Czy każdy głos wypełnia cały takt, bez dziur i bez nakładania."""
        voices, rests = self.spans(self.r if r is None else r)
        return bool(voices) and all(_full(v, rests, self.length) for v in voices.values())

    def apply(self, r) -> None:
        """Przyjmij nowe wartości i zapamiętaj, czego dotyczą: [początek, długość, wysokość, znak chromatyczny]."""
        old, _ = self.spans(self.r)
        for start, idx in zip(map(int, self.starts(r)), self.groups):
            for i in idx:
                length = int(self.t.dur[r[i]])
                if (start, start + length) not in old[self.pos[i]]:
                    self.moved.append([start, length, self.symbols[i].pitch, self.symbols[i].lift])
        self.r = r

    def repair(self):
        """Najtańsza według czytnika zmiana 1–4 wartości, po której takt się zgadza; None, gdy takiej nie ma."""
        units = defaultdict(list)               # nuty jednego akordu zmieniają się razem
        for k, idx in enumerate(self.groups):
            for i in idx:
                units[k, self.pos[i], int(self.r[i])].append(i)
        options = []
        for u in units.values():
            old = int(self.r[u[0]])
            z = np.where(self.t.kind == self.t.kind[old], np.mean([self.symbols[i].logits["rhythm"] for i in u], 0), -1e9)
            options += [(float(z[old] - z[a]), tuple(u), int(a)) for a in np.argsort(-z)[:5] if a != old][:4]
        options = sorted(options)[:TOP]
        best = None
        for m in range(1, MOST + 1):
            limit = PRICE * (1 + 0.5 * (m - 1)) + STEP * m
            for pick in itertools.combinations(options, m):
                cost = sum(x[0] for x in pick) + STEP * m
                if cost > limit or (best and cost >= best[0]) or len({x[1] for x in pick}) < m:
                    continue
                r = self.r.copy()
                for _c, u, a in pick:
                    r[list(u)] = a
                if self.fits(r):
                    best = (cost, r)
        return best[1] if best else None


def _full(spans: set, rests: set, length: int | None) -> bool:
    if length is None:
        return False

    def rest_covers(a: int, b: int) -> bool:
        while a < b:
            ends = [y for x, y in rests if x == a and y <= b]
            if not ends:
                return False
            a = max(ends)
        return True

    now = 0
    for a, b in sorted(spans):
        if a < now or (a > now and not rest_covers(now, a)):
            return False
        now = b
    return now == length or (now < length and rest_covers(now, length))


def split_bars(groups: list, tokens: Tokens) -> list[Bar]:
    """Takty jednej pięciolinii. groups: grupy znaków z homr (mają .symbols i .is_barline()). Długość taktu bierzemy z metrum,
    a gdy go nie ma, z najczęstszej sumy taktów."""
    out, cur, length = [], [], None
    for g in groups:
        for s in g.symbols:
            m = re.fullmatch(r"timeSignature/?(\d*)/(\d+)", s.rhythm)
            if m:
                length = int(m[1]) * WHOLE // int(m[2]) if m[1] else None
        if g.is_barline():
            out.append(Bar(cur, tokens, length))
            cur = []
        else:
            cur.append([s for s in g.symbols if duration(s.rhythm) and getattr(s, "logits", None) is not None])
    if any(cur):
        out.append(Bar(cur, tokens, length))
    totals = Counter(b.total() for b in out if len(b.r))
    usual = totals.most_common(1)[0][0] if totals else None
    for b in out:
        b.length = b.length or usual
    return out


def repair_page(parts: list[list[Bar]]) -> list[tuple[Bar, np.ndarray]]:
    """Takty do zmiany na całej stronie: (takt, nowe znaki rytmu). Takt, który się zgadza, i przedtakt zostają w spokoju."""
    out = []
    even = len({len(p) for p in parts}) == 1
    for k in range(max(map(len, parts), default=0)):
        column = [p[k] for p in parts if k < len(p) and len(p[k].r)]
        # wszystkie pięciolinie mają tę samą, nietypową długość: to przedtakt albo zmiana metrum, nie pomyłka
        same = len(column) > 1 and even and len({b.total() for b in column}) == 1
        for b in column:
            if not b.length or b.fits() or (b.total() < b.length and (same or k in (0, len(parts[0]) - 1))):
                continue
            r = b.repair()
            if r is not None:
                out.append((b, r))
    return out


def features(bar: Bar) -> np.ndarray:
    """Jak pewny był czytnik w tym takcie i czy zgadza się rytm."""
    miss = {h: [] for h in HEADS}
    for s in bar.symbols:
        for h in HEADS:
            z = np.asarray(s.logits[h], np.float64)
            p = np.exp(z - z.max())
            miss[h].append(np.log(max(1e-6, 1 - p.max() / p.sum())))
    worst = [max(miss[h], default=np.log(1e-6)) for h in HEADS]
    mean = float(np.mean([x for h in ("rhythm", "pitch") for x in miss[h]] or [0.0]))
    voices, rests = bar.spans(bar.r)
    length = bar.length or WHOLE
    return np.array([1.0, *worst, mean, float(bar.total() != length),
                     float(any(not _full(v, rests, length) for v in voices.values())), np.log(1 + len(bar.symbols))])


def doubt(f) -> float:
    """Szansa (0–1), że takt o takich cechach jest odczytany źle."""
    x = float(((np.asarray(f, float) - MEAN) / SCALE) @ np.asarray(WEIGHTS))
    return float(1 / (1 + np.exp(-np.clip(x, -30, 30))))


# ---------------------------------------------------------------- część działająca wewnątrz homr
class _Array:
    def __init__(self, a):
        self.a = a

    def numpy(self):
        return self.a


class _Listener:
    """Stoi między homr a siecią: podaje te same liczby dalej i zapamiętuje je dla każdego znaku."""

    def __init__(self, inner, tape: list):
        self.inner, self.tape = inner, tape

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def get_outputs(self):
        out = list(self.inner.get_outputs())
        row = {}
        for i, h in enumerate(HEADS):
            z = out[i].numpy()
            row[h] = z[0, -1].astype(np.float32)
            out[i] = _Array(z)
        self.tape.append(row)
        return out


class _Network:
    def __init__(self, net):
        self.net = net

    def __getattr__(self, name):
        return getattr(self.net, name)

    def run_with_iobinding(self, iobinding):
        return self.net.run_with_iobinding(iobinding.inner)


def install(report: dict, repair: bool = True) -> None:
    """Podłącza podsłuch i naprawę do homr. report["parts"] dostaje opis taktów w kolejności z pliku MusicXML."""
    import homr.main as homr_main
    import homr.music_xml_generator as generator
    from homr.music_xml.builder import PartBuilder
    from homr.music_xml.tokens import group_into_chords
    from homr.transformer.decoder_inference import ScoreDecoder
    from homr.transformer.vocabulary import EncodedSymbol, Vocabulary

    tokens = Tokens(Vocabulary().rhythm)
    plain_generate, plain_xml = ScoreDecoder.generate, homr_main.generate_xml
    plain_notes, plain_write = PartBuilder.on_notes, generator.write_part

    def generate(self, *args, **kwargs):
        if not isinstance(self.io_binding, _Listener):
            self.io_binding, self.net = _Listener(self.io_binding, []), _Network(self.net)
        tape = self.io_binding.tape
        tape.clear()
        symbols = plain_generate(self, *args, **kwargs)
        for s, row in zip(symbols, tape):
            s.logits = row
        return symbols

    def study(staffs) -> None:
        parts = [split_bars(group_into_chords([s for s in staff if s.rhythm != "newline"]), tokens) for staff in staffs]
        for bar, r in repair_page(parts) if repair else []:
            for s, new, old in zip(bar.symbols, r, bar.r):
                if new != old:
                    bar.fixed.append([s.rhythm, tokens.name[int(new)]])
                    # nowy znak w miejsce starego: stary pamięta już policzoną długość
                    s.__dict__.update(EncodedSymbol(tokens.name[int(new)], s.pitch, s.lift, s.articulation, s.slur,
                                                    s.position, s.coordinates).__dict__)
            bar.apply(r)
        for part in parts:
            for bar in part:
                f = features(bar) if len(bar.r) else None
                for s in bar.symbols:
                    s.mio = (bar, f)

    def generate_xml(args, staffs, *rest):
        report["parts"] = []
        before = [(s, dict(s.__dict__)) for staff in staffs for s in staff]
        try:
            study(staffs)
        except Exception as exc:  # noqa: BLE001 – bez dodatków zostaje zwykły odczyt homr, bez połowicznych zmian
            print("MioCanto: study failed:", repr(exc), file=sys.stderr)
            for s, state in before:
                s.__dict__.clear()
                s.__dict__.update(state)
        return plain_xml(args, staffs, *rest)

    def on_notes(self, group, index):           # homr sam mówi, do którego taktu w pliku trafia dany znak
        self.measure.__dict__.setdefault("mio", []).extend(s.mio for s in group.symbols if hasattr(s, "mio"))
        return plain_notes(self, group, index)

    def describe(part) -> list:
        rows = []
        for m in part.measures:
            bars = {id(b): (b, f) for b, f in getattr(m, "mio", [])}.values()
            if not bars:
                rows.append(None)
                continue
            worst = max((f for _b, f in bars), key=doubt)
            rows.append({"doubt": round(doubt(worst), 3), "fixed": [x for b, _f in bars for x in b.fixed],
                         "moved": [x for b, _f in bars for x in b.moved],
                         "f": [round(float(x), 3) for x in worst]})
        return rows

    def write_part(part):
        try:
            report["parts"].append(describe(part))
        except Exception as exc:  # noqa: BLE001 – opis to dodatek; bez niego program nie zaznaczy wahań tej partii
            print("MioCanto: no description:", repr(exc), file=sys.stderr)
            report["parts"].append([])
        return plain_write(part)

    ScoreDecoder.generate, homr_main.generate_xml = generate, generate_xml
    PartBuilder.on_notes, generator.write_part = on_notes, write_part


def main() -> None:
    report: dict = {}
    try:
        install(report, os.environ.get("MIOCANTO_REPAIR") != "0")
    except Exception as exc:  # noqa: BLE001 – inna wersja homr: czytaj bez dodatków
        print("MioCanto: running plain homr:", repr(exc), file=sys.stderr)
    from homr.main import main as run_homr
    run_homr()
    if any(row for part in report.get("parts") or [] for row in part):
        image = Path(next(a for a in reversed(sys.argv[1:]) if not a.startswith("-")))
        try:
            image.with_suffix(".json").write_text(json.dumps(report), encoding="utf-8")
        except (OSError, TypeError, ValueError) as exc:     # nuty już są zapisane, a one są najważniejsze
            print("MioCanto: description not saved:", repr(exc), file=sys.stderr)


if __name__ == "__main__":
    main()
