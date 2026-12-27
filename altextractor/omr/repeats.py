"""Powtórki na zdjęciu: kreski z dwiema kropkami i nawiasy volt.

Silnik homr podaje część powtórek (czasem zmyśla), a volt nie podaje wcale. Tu szukamy ich na obrazie i łączymy oba
źródła: znak potwierdzony przez oba jest pewny, znak z jednego źródła oznacza takt do sprawdzenia."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from ..core import edit
from .preprocess import binarize, imread
from .staves import Staff, System, analyze_page


@dataclass
class Mark:
    kind: str                                  # "start" | "end"
    x: float
    y0: float                                  # pas systemu
    y1: float
    volta: tuple[float, float] | None = None   # (początek 1. volty, koniec 2. volty) w pikselach


# ---------------------------------------------------------------- obraz
def _shift(inv: np.ndarray, st: Staff, x: float) -> float:
    """O ile (px) pięciolinia leży tu niżej niż wynika z prostej – kartka na zdjęciu bywa wygięta."""
    sp = st.space
    a, b = int(max(0, x - 2.5 * sp)), int(min(inv.shape[1], x + 2.5 * sp))
    lim = int(1.4 * sp)
    y0 = int(st.y_at(st.top, x)) - lim - 2
    y1 = int(st.y_at(st.bottom, x)) + lim + 3
    if y0 < 0 or y1 > inv.shape[0] or b - a < sp:
        return 0.0
    rows = (inv[y0:y1, a:b] > 0).mean(1)
    rows = np.convolve(rows, np.ones(3) / 3, "same")
    best, where = -1.0, 0
    for d in range(-lim, lim + 1):
        ys = [int(round(st.y_at(y, x))) + d - y0 for y in st.lines_y]
        v = float(np.mean([rows[y] for y in ys])) - 0.004 * abs(d) / sp
        if v > best:
            best, where = v, d
    return float(where)


def _bar_groups(vmask: np.ndarray, inv: np.ndarray, st: Staff, x0: int, x1: int) -> list[tuple[int, int]]:
    """Grupy kolumn, w których pionowa kreska zajmuje całą wysokość pięciolinii: [(lewa, prawa krawędź)]."""
    sp = st.space
    xs = np.arange(max(0, x0), min(vmask.shape[1], x1))
    if not len(xs):
        return []
    cover = np.zeros(len(xs))
    step = max(1, int(2 * sp))
    for a in range(0, len(xs), step):                         # wąskimi pasami – pięciolinia bywa pochylona i wygięta
        b = min(len(xs), a + step)
        mid = xs[min((a + b) // 2, len(xs) - 1)]
        dy = _shift(inv, st, mid)
        t, d = int(st.y_at(st.top, mid) + dy) + 1, int(st.y_at(st.bottom, mid) + dy) - 1
        band = vmask[max(0, t):max(1, d), xs[a]:xs[b - 1] + 1] > 0
        if band.size:
            cover[a:b] = band.mean(0)
    hit = xs[cover > 0.85]
    groups: list[list[int]] = []
    for x in hit:
        if groups and x - groups[-1][1] <= 0.9 * sp:          # cienka + gruba kreska to jeden znak
            groups[-1][1] = int(x)
        else:
            groups.append([int(x), int(x)])
    return [(a, b) for a, b in groups if b - a <= 2.2 * sp]


def _dots(inv: np.ndarray, st: Staff, edge: float, side: int) -> bool:
    """Dwie okrągłe kropki w 2. i 3. polu pięciolinii, po stronie `side` (-1 lewa, 1 prawa) od krawędzi kreski."""
    sp, found = st.space, []
    dy = _shift(inv, st, edge + side * sp)
    for k in (1.5, 2.5):
        cy = st.y_at(st.top + k * sp, edge) + dy
        xa, xb = sorted((edge + side * 0.12 * sp, edge + side * 1.7 * sp))
        y0, y1, x0, x1 = int(cy - 0.42 * sp), int(cy + 0.42 * sp) + 1, int(xa), int(xb) + 1
        if x0 < 0 or y0 < 0 or x1 > inv.shape[1] or y1 > inv.shape[0]:
            return False
        n, _lab, stat, cen = cv2.connectedComponentsWithStats(inv[y0:y1, x0:x1])
        best = None
        for i in range(1, n):
            bx, _by, w, h, area = stat[i]
            if 0.18 * sp <= w <= 0.75 * sp and 0.18 * sp <= h <= 0.8 * sp and area >= 0.5 * w * h \
                    and bx > 0 and bx + w < x1 - x0:
                best = (x0 + cen[i][0], float(area))
        if best is None:
            return False
        found.append(best)
    (xa, sa), (xb, sb) = found
    return abs(xa - xb) < 0.4 * sp and 0.5 < sa / sb < 2


def _volta(inv: np.ndarray, sysm: System, bar: float) -> tuple[float, float] | None:
    """Nawias 1. volty kończący się przy kresce `bar` i 2. volty za nią."""
    st = sysm.staves[0]
    sp = st.space
    y0, y1 = int(st.top - 6.5 * sp), int(st.top - 0.8 * sp)
    if y0 < 0:
        y0 = 0
    if y1 - y0 < sp:
        return None
    band = inv[y0:y1, :]
    lines = cv2.morphologyEx(band, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (int(3.5 * sp), 1)))
    lines = cv2.dilate(lines, np.ones((3, int(1.2 * sp)), np.uint8))          # drobne przerwy w druku i na zdjęciu
    n, lab, stat, _c = cv2.connectedComponentsWithStats(lines)
    left = right = None
    for i in range(1, n):
        x, y, w, h, _a = stat[i]
        if w < 5 * sp or h > max(1.4 * sp, 0.03 * w + 0.8 * sp):
            continue
        if x < bar - 4 * sp and x + w > bar - 1.5 * sp and _tick(inv, x, y0 + _edge_y(lab, i, x, w), sp):
            if left is None or x > left:
                left = float(x)
        if x + w > bar + 4 * sp and x < bar + 3 * sp:
            right = max(right or 0.0, float(x + w))
    if left is None:
        return None
    return left, right if right is not None else bar + sp


def _edge_y(lab: np.ndarray, i: int, x: int, w: int) -> float:
    cols = lab[:, x:x + max(3, w // 20)] == i
    ys = np.where(cols.any(1))[0]
    return float(ys.mean()) if len(ys) else 0.0


def _tick(inv: np.ndarray, x: float, y: float, sp: float) -> bool:
    """Pionowy ząbek w dół na początku nawiasu (odróżnia voltę od łuku i od kreski w tekście)."""
    a, b = int(max(0, x - 0.4 * sp)), int(x + 1.6 * sp)
    c, d = int(max(0, y)), int(y + 1.6 * sp)
    part = inv[c:d, a:b]
    if not part.size:
        return False
    need = int(0.8 * sp)
    v = cv2.morphologyEx(part, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(3, need))))
    return bool((v > 0).any())


def find_marks(image: str | Path | np.ndarray) -> list[Mark]:
    gray = image if isinstance(image, np.ndarray) else imread(image, cv2.IMREAD_GRAYSCALE)
    if gray is None:
        return []
    systems = analyze_page(gray)
    out: list[Mark] = []
    if not systems:
        return out
    sp0 = systems[0].staves[0].space
    inv = 255 - binarize(gray, sp0)
    vmask = cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, int(sp0 * 2))))
    for s in systems:
        sp = s.staves[0].space
        per = [_bar_groups(vmask, inv, st, s.x0 - int(sp), s.x1 + int(sp)) for st in s.staves]
        for a, b in per[0]:
            hits = {-1: 0, 1: 0}
            for st, groups in zip(s.staves, per):
                near = [g for g in groups if abs(g[0] - a) < 1.6 * sp or abs(g[1] - b) < 1.6 * sp]
                if near:
                    ga, gb = min(near, key=lambda g: abs(g[0] - a))
                    hits[-1] += _dots(inv, st, ga, -1)
                    hits[1] += _dots(inv, st, gb, 1)
            # kropki muszą być na każdej pięciolinii systemu; pojedyncza pięciolinia to za słaby dowód
            if len(s.staves) < 2:
                continue
            band = (s.top - 4 * sp, s.bottom + 4 * sp)
            if hits[-1] == len(s.staves):
                out.append(Mark("end", (a + b) / 2, *band, _volta(inv, s, (a + b) / 2)))
            if hits[1] == len(s.staves):
                out.append(Mark("start", (a + b) / 2, *band))
    return out


# ---------------------------------------------------------------- położenie taktów
def tag_positions(score, musicxml: str | Path) -> None:
    """homr dopisuje położenie nut w komentarzach (<!-- imgpos: x, y -->) – zapisz przy taktach (przed regroup)."""
    from music21 import stream
    text = Path(musicxml).read_text(encoding="utf-8", errors="replace")
    parts = re.findall(r"<part id=.*?</part>", text, re.S)
    for part, xml in zip(score.parts, parts):
        blocks = re.split(r"<measure\b", xml)[1:]
        for m, block in zip(part.getElementsByClass(stream.Measure), blocks):
            pts = [(int(a), int(b)) for a, b in re.findall(r"imgpos:\s*(-?\d+),\s*(-?\d+)", block)]
            if pts:
                xs, ys = zip(*pts)
                m.editorial.altxPos = (min(xs), max(xs), float(np.median(ys)))


def _positions(score) -> list[list[tuple | None]]:
    from music21 import stream
    return [[m.editorial.get("altxPos") if m.hasEditorialInformation else None
             for m in p.getElementsByClass(stream.Measure)] for p in score.parts]


def _index(pos: list[list[tuple | None]], y0: float, y1: float, x: float, before: bool) -> int | None:
    """Takt tuż przed (before) albo tuż za miejscem x w pasie y0..y1 – zgodnie z większością pięciolinii."""
    votes = Counter()
    for part in pos:
        cand = [(k, p) for k, p in enumerate(part) if p and y0 <= p[2] <= y1]
        cand = [(k, p) for k, p in cand if (p[1] <= x if before else p[0] >= x)]
        if cand:
            votes[(max(cand, key=lambda c: c[1][1]) if before else min(cand, key=lambda c: c[1][0]))[0]] += 1
    return votes.most_common(1)[0][0] if votes else None


# ---------------------------------------------------------------- łączenie z odczytem
def _flag(piece: dict, i: int, text: str) -> None:
    from ..core.validate import _flag as flag
    flag(piece["measures"][i], text, "medium")


def refine_form(piece: dict, score, image: str | Path) -> int:
    """Uzupełnij `piece["form"]` jednej strony o powtórki i volty ze zdjęcia. Zwraca liczbę znalezionych znaków."""
    n = len(piece["measures"])
    marks = find_marks(image)
    pos = _positions(score)
    starts, ends = edit.repeat_marks(piece)
    img: dict[str, dict[int, Mark]] = {"start": {}, "end": {}}
    for mk in marks:
        i = _index(pos, mk.y0, mk.y1, mk.x, before=mk.kind == "end")
        if i is not None and i < n:
            img[mk.kind][i] = mk
    if img["start"] or img["end"]:
        edit._pair_marks(piece, starts | set(img["start"]), ends | set(img["end"]))
    for i in set(img["end"]) - ends:
        _flag(piece, i, "Odczyt: koniec powtórki znaleziony tylko na zdjęciu (dwie kropki) – sprawdź")
    for i in set(img["start"]) - starts:
        _flag(piece, i, "Odczyt: początek powtórki znaleziony tylko na zdjęciu (dwie kropki) – sprawdź")
    for i in ends - set(img["end"]):
        _flag(piece, i, "Odczyt: koniec powtórki – kropki niepotwierdzone na zdjęciu, sprawdź")
    for i, mk in img["end"].items():
        if not mk.volta or i + 1 >= n:
            continue
        a = _index(pos, mk.y0, mk.y1, mk.volta[0], before=False)
        b = _index(pos, mk.y0, mk.y1, mk.volta[1], before=True)
        try:
            if a is not None and a <= i:
                edit.set_first_volta(piece, a)
                if b is not None and b > i + 1:
                    edit.set_second_volta_end(piece, b)
                _flag(piece, a, "Odczyt: 1. i 2. volta znalezione na zdjęciu – sprawdź ich zakres")
        except edit.EditError:
            pass
    return len(marks)


def check_open_repeats(piece: dict) -> list[str]:
    """Po złączeniu stron: początek powtórki bez końca. Zostaje w nutach i jest oznaczany – w druku zdarza się końcowa
    kreska bez kropek, więc o powtórzeniu decyduje człowiek; nagranie jej nie powtarza."""
    idx = {m.get("n"): i for i, m in enumerate(piece["measures"])}
    out = []
    for r in edit.repeats(piece):
        if r["start"] in idx and r["end"] is None:
            _flag(piece, idx[r["start"]], "Odczyt: tu zaczyna się powtórka, ale nie widać jej końca – wskaż takt "
                                          "i wybierz „Koniec powtórki” (prawy przycisk myszy)")
            out.append(f"T. {r['start']}: początek powtórki bez końca – nagranie na razie jej nie powtarza.")
    return out
