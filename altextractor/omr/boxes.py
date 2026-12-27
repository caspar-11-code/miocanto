"""Ramki taktów na zdjęciu z położenia nut podanego przez homr: zawsze tyle ramek, ile odczytanych taktów.
Analiza obrazu (pięciolinie, kreski) tylko doprecyzowuje granice – w nutach chóralnych kreski nie łączą pięciolinii,
a długie laseczki łatwo z nimi pomylić."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median

import cv2
import numpy as np

from .repeats import _positions, tag_positions
from .staves import System, analyze_page

Box = tuple[int, int, int, int]


@dataclass
class Row:
    """Jeden rząd partytury (wszystkie pięciolinie grane razem)."""
    ks: list[int]
    ys: list[float]                              # środek nut każdej pięciolinii
    x0: float = 0
    x1: float = 0
    y0: float = 0
    y1: float = 0
    bars: list[int] = field(default_factory=list)


def boxes_file(image: str | Path) -> Path:
    return Path(image).with_suffix(".ramki.json")


def _spans(pos: list[list[tuple | None]]) -> list[tuple[float, float] | None]:
    """Od–do nut każdego taktu; mediana po pięcioliniach, bo pojedyncze położenia bywają niedokładne."""
    out: list[tuple[float, float] | None] = []
    for k in range(max((len(p) for p in pos), default=0)):
        here = [p[k] for p in pos if k < len(p) and p[k]]
        out.append((median(h[0] for h in here), median(h[1] for h in here)) if here else None)
    return out


def _rows(pos, spans) -> list[Row]:
    """Nowy rząd zaczyna się tam, gdzie takt leży na lewo od poprzedniego."""
    rows: list[Row] = []
    last = None
    for k, s in enumerate(spans):
        if not s:
            continue
        if last is None or s[0] <= last:
            rows.append(Row([], []))
        rows[-1].ks.append(k)
        last = s[0]
    for r in rows:
        for p in pos:
            ys = [p[k][2] for k in r.ks if k < len(p) and p[k]]
            if ys:
                r.ys.append(median(ys))
    return rows


def _fit(rows: list[Row], spans, systems: list[System], sp: float) -> None:
    """Brzegi rzędu z pięciolinii znalezionych na obrazie, a gdy ich brak – z samych nut."""
    for r in rows:
        n0, n1 = spans[r.ks[0]][0], spans[r.ks[-1]][1]
        lefts, rights, tops, bottoms = [], [], [], []
        for y in r.ys:
            near = [(sy, st) for sy in systems for st in sy.staves if st.top - 3 * sp <= y <= st.bottom + 3 * sp]
            if not near:
                tops.append(y - 3 * sp)
                bottoms.append(y + 3 * sp)
                continue
            sy, st = min(near, key=lambda q: abs((q[1].top + q[1].bottom) / 2 - y))
            tops.append(st.top)
            bottoms.append(st.bottom)
            lefts.append(st.x0)
            rights.append(st.x1)
            r.bars += [b for b in sy.barlines if b not in r.bars]
        r.x0 = min(median(lefts), n0 - sp) if lefts else n0 - 3 * sp
        r.x1 = max(median(rights), n1 + sp) if rights else n1 + 1.5 * sp
        r.y0, r.y1 = min(tops) - 3 * sp, max(bottoms) + 3 * sp
        r.bars.sort()


def _fill(spans, rows: list[Row]) -> None:
    """Takty bez położenia nut: miejsce między sąsiadami w tym samym rzędzie albo na jego brzegu."""
    k, n = 0, len(spans)
    row_of = {k: r for r in rows for k in r.ks}
    while k < n:
        if spans[k]:
            k += 1
            continue
        j = k
        while j < n and not spans[j]:
            j += 1
        a, b = row_of.get(k - 1), row_of.get(j)
        if a is b:
            r, x0, x1 = a, spans[k - 1][1], spans[j][0]
        elif a and (not b or a.x1 - spans[k - 1][1] >= spans[j][0] - b.x0):
            r, x0, x1 = a, spans[k - 1][1], a.x1
        else:
            r, x0, x1 = b, b.x0, spans[j][0]
        step = (x1 - x0) / (j - k)
        for i in range(k, j):
            spans[i] = (x0 + step * (i - k + 0.3), x0 + step * (i - k + 0.7))
            r.ks.append(i)
        r.ks.sort()
        k = j


def boxes_from_positions(pos: list[list[tuple | None]], systems: list[System], sp: float | None = None) -> list[Box]:
    """pos: pięciolinie × takty → (x od, x do, y środek) albo None. Pusta lista, gdy położenia nie układają się w całość."""
    spans = _spans(pos)
    rows = _rows(pos, spans)
    if not rows or any(min(b.ys) <= min(a.ys) for a, b in zip(rows, rows[1:])):
        return []                                # nie po kolei: odczyt pomieszał rzędy
    sp = sp or (median(st.space for sy in systems for st in sy.staves) if systems else 20.0)
    _fit(rows, spans, systems, sp)
    _fill(spans, rows)
    out: list[Box] = []
    for r in rows:
        edges = [r.x0]
        for k, j in zip(r.ks, r.ks[1:]):
            a, b = spans[k][1], spans[j][0]
            bars = [x for x in r.bars if a + 0.4 * sp < x < b - 0.4 * sp]
            edges.append(bars[-1] if bars else max((a + b) / 2, b - 1.8 * sp))
        edges.append(max(r.x1, edges[-1] + sp))
        out += [(int(a), int(r.y0), int(b), int(r.y1)) for a, b in zip(edges, edges[1:])]
    return out if all(b[2] > b[0] for b in out) else []


def merged_rows(pos: list[list[tuple | None]], systems: list[System]) -> list[int]:
    """Numery rzędów odczytu, w których silnik skleił dwa rzędy z kartki (gęsty druk: rzędy bliżej siebie niż
    pięciolinie jednego rzędu). Liczą się tylko rzędy, które obraz pokazuje jako co najmniej dwie połączone pięciolinie."""
    full = [s for s in systems if len(s.staves) >= 2]
    out = []
    for k, r in enumerate(_rows(pos, _spans(pos))):
        hit = {i for y in r.ys for i, s in enumerate(full) if s.top - 2 * s.staves[0].space <= y <= s.bottom + 2 * s.staves[0].space}
        if len(hit) >= 2:
            out.append(k)
    return out


def spread_file(image: str | Path) -> Path:
    return Path(image).with_name(Path(image).stem + ".rzedy.png")


def read_merged(musicxml: str | Path, image: str | Path) -> bool:
    """Czy silnik skleił rzędy na tej stronie?"""
    from music21 import converter
    score = converter.parse(str(musicxml))
    tag_positions(score, musicxml)
    gray = cv2.imdecode(np.fromfile(str(image), np.uint8), cv2.IMREAD_GRAYSCALE)
    return bool(merged_rows(_positions(score), [s for s in analyze_page(gray) if s.staves]))


def spread_rows(image: str | Path, dst: str | Path) -> bool:
    """Zapisz stronę z rozsuniętymi rzędami: w najczystszym miejscu między nimi dochodzi pas pustego papieru."""
    img = cv2.imdecode(np.fromfile(str(image), np.uint8), cv2.IMREAD_COLOR)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    systems = [s for s in analyze_page(gray) if s.staves]
    if len(systems) < 2:
        return False
    sp = median(st.space for s in systems for st in s.staves)
    paper = int(np.percentile(gray, 90))
    ink = (gray < paper - 70).sum(axis=1)
    parts, y0 = [], 0
    for a, b in zip(systems, systems[1:]):
        lo, hi = int(a.bottom + 0.8 * sp), int(b.top - 0.8 * sp)
        if hi <= lo:
            return False
        best = np.flatnonzero(ink[lo:hi] == ink[lo:hi].min())
        cut = lo + int(best[len(best) // 2])
        parts += [img[y0:cut], np.full((int(9 * sp), img.shape[1], 3), paper, np.uint8)]
        y0 = cut
    ok, buf = cv2.imencode(".png", cv2.vconcat(parts + [img[y0:]]))
    if ok:
        buf.tofile(str(dst))
    return bool(ok)


def save_boxes(score, image: str | Path) -> int:
    """Zapisz ramki obok obrazu strony (czyta je podgląd zdjęcia w kroku „Sprawdź”). Zwraca liczbę ramek."""
    gray = cv2.imdecode(np.fromfile(str(image), np.uint8), cv2.IMREAD_GRAYSCALE)
    boxes = boxes_from_positions(_positions(score), [s for s in analyze_page(gray) if s.staves])
    f = boxes_file(image)
    if boxes:
        f.write_text(json.dumps(boxes), encoding="utf-8")
    else:
        f.unlink(missing_ok=True)
    return len(boxes)
