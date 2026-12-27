"""Wykrywanie pięciolinii, systemów i kresek taktowych na obrazie po obróbce.

Używane do: podświetlania taktu na zdjęciu (widok "Sprawdź"), dorysowania numerów taktów i linii
pomocniczych (tryb hybrydowy), przycinania obrazów do systemów. Pozycje linii wyznaczane lokalnie
w kilku pionowych pasach (pięciolinie na zdjęciach bywają pochylone/wygięte).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from .preprocess import binarize, estimate_staff_space, horizontal_line_mask


@dataclass
class Staff:
    lines_y: list[float]          # 5 linii w środku szerokości
    x0: int
    x1: int
    slope: float = 0.0            # dy/dx (pochylenie)

    @property
    def top(self) -> float:
        return self.lines_y[0]

    @property
    def bottom(self) -> float:
        return self.lines_y[-1]

    @property
    def space(self) -> float:
        return (self.bottom - self.top) / 4.0

    def y_at(self, y: float, x: float) -> float:
        cx = (self.x0 + self.x1) / 2
        return y + self.slope * (x - cx)


@dataclass
class System:
    staves: list[Staff]
    barlines: list[int] = field(default_factory=list)   # x kresek (bez lewej krawędzi systemu)
    x0: int = 0
    x1: int = 0
    agree: bool = False           # górna pięciolinia i co najmniej połowa wszystkich osobno mają tyle samo kresek

    @property
    def top(self) -> float:
        return self.staves[0].top

    @property
    def bottom(self) -> float:
        return self.staves[-1].bottom

    def measure_boxes(self) -> list[tuple[int, int, int, int]]:
        """(x0, y0, x1, y1) kolejnych taktów (od lewej krawędzi systemu)."""
        sp = self.staves[0].space
        xs = [self.x0] + [b for b in self.barlines if b > self.x0 + 2 * sp]
        if not xs or xs[-1] < self.x1 - 3 * sp:
            xs.append(self.x1)
        y0 = int(self.top - 3 * sp)
        y1 = int(self.bottom + 3 * sp)
        return [(int(a), y0, int(b), y1) for a, b in zip(xs, xs[1:]) if b - a > 2 * sp]


def _line_rows(profile: np.ndarray, thr: float) -> list[float]:
    rows = np.where(profile > thr)[0]
    if len(rows) == 0:
        return []
    groups, cur = [], [rows[0]]
    for r in rows[1:]:
        if r - cur[-1] <= 2:
            cur.append(r)
        else:
            groups.append(cur)
            cur = [r]
    groups.append(cur)
    return [float(np.mean(g)) for g in groups]


def _five_line_groups(ys: list[float], space: float) -> list[list[float]]:
    out, i = [], 0
    while i + 4 < len(ys):
        cand = ys[i:i + 5]
        gaps = np.diff(cand)
        if np.all(np.abs(gaps - space) < 0.35 * space):
            out.append(cand)
            i += 5
        else:
            i += 1
    return out


def detect_staves(gray: np.ndarray, staff_space: float | None = None) -> list[Staff]:
    binary = binarize(gray, staff_space or 20)
    if staff_space is None:
        staff_space, _ = estimate_staff_space(binary)
    mask = horizontal_line_mask(binary, staff_space)
    h, w = mask.shape
    # pozioma rozpiętość zawartości
    colsum = (mask > 0).sum(0)
    # drugi próg: strona z jednym czy dwoma systemami ma mało linii na wysokość – licz względem najgęstszych kolumn
    dense = float(np.percentile(colsum, 95)) if w else 0.0
    best: list[Staff] = []
    for thr in (0.02 * h, max(5.0, 0.35 * dense)):
        xs = np.where(colsum > thr)[0]
        if len(xs):
            found = _staves_between(mask, int(xs[0]), int(xs[-1]), staff_space)
            best = found if len(found) > len(best) else best
    return best


def _staves_between(mask: np.ndarray, cx0: int, cx1: int, staff_space: float) -> list[Staff]:
    strips = []
    for frac in (0.3, 0.5, 0.7):
        cx = int(cx0 + (cx1 - cx0) * frac)
        half = max(int((cx1 - cx0) * 0.04), int(staff_space * 3))
        prof = (mask[:, max(0, cx - half):cx + half] > 0).sum(1)
        strips.append((cx, _five_line_groups(_line_rows(prof, 0.45 * 2 * half), staff_space)))
    center = strips[1][1]
    staves = []
    for g in center:
        # dopasuj tę samą pięciolinię w pasach bocznych -> pochylenie
        mid = np.mean(g)
        pts = [(strips[1][0], mid)]
        for cx, groups in (strips[0], strips[2]):
            near = [np.mean(x) for x in groups if abs(np.mean(x) - mid) < 2.5 * staff_space]
            if near:
                pts.append((cx, min(near, key=lambda v: abs(v - mid))))
        slope = 0.0
        if len(pts) >= 2:
            px, py = zip(*pts)
            slope = float(np.polyfit(px, py, 1)[0]) if len(set(px)) > 1 else 0.0
        # zasięg poziomy linii tej pięciolinii
        band = mask[int(g[0]) - 2:int(g[-1]) + 3, :]
        cs = np.where((band > 0).sum(0) >= 3)[0]
        x0, x1 = (int(cs[0]), int(cs[-1])) if len(cs) else (cx0, cx1)
        staves.append(Staff(list(g), x0, x1, slope))
    return staves


def group_systems(gray: np.ndarray, staves: list[Staff]) -> list[System]:
    if not staves:
        return []
    binary = binarize(gray, staves[0].space)
    inv = 255 - binary
    sp = staves[0].space
    vmask = cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, int(sp * 2))))
    # klamra/linia systemu na zdjęciu bywa lekko pochylona – poszerz w poziomie
    vmask_w = cv2.dilate(vmask, cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, int(sp * 0.6)), 1)))
    systems: list[System] = []
    own_bars = [_barlines(vmask, inv, System([st], x0=int(st.x0), x1=int(st.x1))) for st in staves]
    strong: list[bool] = []
    gaps = [b.top - a.bottom for a, b in zip(staves, staves[1:])]
    for a, b in zip(staves, staves[1:]):
        y0, y1 = int(a.bottom), int(b.top)
        x_lo = max(0, min(a.x0, b.x0) - int(sp * 3))
        x_hi = min(gray.shape[1], max(a.x0, b.x0) + int(sp * 2))
        region = vmask_w[y0:y1, x_lo:x_hi] > 0
        connected = region.size > 0 and (region.mean(0) > 0.75).any()
        if not connected and region.size > 0:
            # kreski taktowe przechodzące przez cały system (typowe dla SA+TB)
            full = vmask[y0:y1, min(a.x0, b.x0):max(a.x1, b.x1)] > 0
            connected = full.size > 0 and (full.mean(0) > 0.9).sum() >= 2
        strong.append(bool(connected))
    # odstęp pięciolinii pewnie połączonych klamrą mówi, jak daleko mogą leżeć pięciolinie jednego systemu
    sure = [g for g, s in zip(gaps, strong) if s]
    limit = 1.3 * max(sure) if len(sure) * 3 >= len(gaps) and sure else 16 * sp
    cur = [staves[0]]
    for i, (a, b) in enumerate(zip(staves, staves[1:])):
        connected = strong[i]
        if not connected and gaps[i] < min(16 * sp, limit):
            # zdjęcie: klamra słabo widoczna, kreski przerwane między pięcioliniami – ale kreski taktowe
            # jednego systemu leżą w tych samych miejscach na wszystkich pięcioliniach
            ba, bb = own_bars[i], own_bars[i + 1]
            if min(len(ba), len(bb)) >= 2:
                hits = sum(1 for x in ba if any(abs(x - y) < 1.5 * sp for y in bb))
                connected = hits >= max(2, 0.6 * min(len(ba), len(bb)))
        if connected and (b.top - a.bottom) < 22 * sp:
            cur.append(b)
        else:
            systems.append(System(cur))
            cur = [b]
    systems.append(System(cur))
    for s in systems:
        s.x0 = int(min(st.x0 for st in s.staves))
        s.x1 = int(max(st.x1 for st in s.staves))
        s.barlines = _barlines(vmask, inv, s)
        same = [len(_barlines(vmask, inv, System([st], x0=s.x0, x1=s.x1))) == len(s.barlines) for st in s.staves]
        s.agree = same[0] and 2 * sum(same) >= len(same)
    return systems


def _has_head(ink: np.ndarray, x0: int, x1: int, st: Staff) -> bool:
    """Czy tuż przy pionowej linii x0..x1 jest główka nuty albo belka (wtedy to laseczka, nie kreska taktowa).
    Przy kresce są tylko cienkie linie pięciolinii i ewentualnie kropki powtórki."""
    sp = st.space
    y0, y1 = max(0, int(st.top - 1.2 * sp)), int(st.bottom + 1.2 * sp)
    for a, b in ((x0 - 0.6 * sp, x0 - 0.2 * sp), (x1 + 0.2 * sp, x1 + 0.6 * sp)):
        rows = (ink[y0:y1, max(0, int(a)):max(1, int(b) + 1)] > 0).any(1)
        run = best = 0
        for dark in rows:
            run = run + 1 if dark else 0
            best = max(best, run)
        if 0.65 * sp <= best < 3.5 * sp:                    # dłuższy ciąg to druga kreska (repetycja, koniec)
            return True
    return False


def _barlines(vmask: np.ndarray, ink: np.ndarray, system: System) -> list[int]:
    """Kreski taktowe: linia na całą wysokość pięciolinii w tym samym miejscu na wszystkich pięcioliniach systemu
    (z tolerancją, bo zdjęcie bywa lekko pochylone), a przynajmniej na jednej bez główki nuty przy linii.
    Laseczki sopranu i altu na wspólnej pięciolinii bywają razem tak wysokie jak kreska, stąd ten drugi warunek."""
    sp = system.staves[0].space
    if system.x1 <= system.x0:
        return []
    covers, clean = [], []
    win = np.ones((1, max(3, int(sp * 2.4)) | 1), np.uint8)
    for st in system.staves:
        band = vmask[int(st.top + 1):int(st.bottom - 1), system.x0:system.x1] > 0
        cover = band.mean(0) if band.size else np.zeros(system.x1 - system.x0)
        covers.append(cv2.dilate(cover.astype(np.float32).reshape(1, -1), win).ravel())
        xs = np.where(cover > 0.9)[0]
        for g in np.split(xs, np.flatnonzero(np.diff(xs) > 1) + 1) if len(xs) else []:
            x0, x1 = int(g[0]) + system.x0, int(g[-1]) + system.x0
            if len(g) <= max(4, sp * 0.8) and not _has_head(ink, x0, x1, st):
                clean.append((x0 + x1) // 2)
    need = len(covers) - (len(covers) >= 4)                 # przy 4 i więcej pięcioliniach jedna może być nieczytelna
    merged: list[int] = []
    for x in sorted(clean):
        if x <= system.x0 + sp * 1.5 or sum(c[x - system.x0] > 0.6 for c in covers) < need:
            continue
        if merged and x - merged[-1] < sp * 1.2:
            merged[-1] = x
        else:
            merged.append(x)
    return merged


def analyze_page(gray: np.ndarray, staff_space: float | None = None) -> list[System]:
    return group_systems(gray, detect_staves(gray, staff_space))


def draw_overlay(gray: np.ndarray, systems: list[System], first_measure: int = 1, helper_lines: bool = True,
                 label_systems: bool = True) -> tuple[np.ndarray, int]:
    """Numery taktów (na czerwono) i delikatne linie pomocnicze. Zwraca (obraz BGR, numer następnego taktu)."""
    img = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR) if gray.ndim == 2 else gray.copy()
    n = first_measure
    for si, s in enumerate(systems):
        sp = s.staves[0].space
        if label_systems:
            cv2.putText(img, f"S{si + 1}", (max(2, s.x0 - int(sp * 5)), int(s.top + sp * 2)),
                        cv2.FONT_HERSHEY_SIMPLEX, sp / 22, (200, 0, 0), max(1, int(sp / 10)), cv2.LINE_AA)
        if helper_lines:
            for st in s.staves:
                # linie dodane nad i pod pięciolinią (delikatne, przerywane) – ułatwiają liczenie linii dodanych
                for k in (-2, -1, 5, 6):
                    y = int(st.top + k * st.space)
                    for x in range(s.x0, s.x1, int(sp)):
                        cv2.line(img, (x, int(st.y_at(y, x))), (x + int(sp * 0.5), int(st.y_at(y, x + sp * 0.5))),
                                 (235, 200, 160), 1, cv2.LINE_AA)
        for (x0, y0, x1, y1) in s.measure_boxes():
            if helper_lines:
                cv2.line(img, (x0, int(s.top - 2 * sp)), (x0, int(s.bottom + 2 * sp)), (120, 160, 255), 1, cv2.LINE_AA)
            cv2.putText(img, str(n), (x0 + 3, int(s.top - sp * 1.2)), cv2.FONT_HERSHEY_SIMPLEX, sp / 16,
                        (0, 0, 230), max(1, int(sp / 8)), cv2.LINE_AA)
            n += 1
    return img, n
