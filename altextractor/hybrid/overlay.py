"""Tryb hybrydowy (spec p. 4a): obrazy do odczytu przez asystenta AI.

Strona po obróbce (krok B) → przycięcie do systemów nutowych → numery taktów na czerwono + delikatne linie
pomocnicze (staves.draw_overlay) → rozmiar, którego asystent nie będzie już sam zmniejszał (zmniejszony obraz gubi
kropki i chorągiewki). Claude: 2576 px na dłuższym boku i 4784 pola 28×28 na obraz (pole = token). Pozostali: 2048 px
i 2500 pól 32×32, czyli limit ChatGPT dla dokładnego oglądania obrazu (grudzień 2026).
Gdy po zmniejszeniu odstęp linii byłby za mały do odczytu, strona jest dzielona na kilka obrazów (po systemach).
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from ..omr.preprocess import imread, imwrite

MIN_SPACE = 14.0          # minimalny odstęp linii pięciolinii po zmniejszeniu [px]
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp", ".heic", ".heif", ".hif", ".pdf"}


@dataclass(frozen=True)
class Limits:
    edge: int = 2576            # najdłuższy bok [px]
    fields: int = 4784          # najwięcej pól na obraz
    field: int = 28             # bok pola [px]


CLAUDE, OTHERS = Limits(), Limits(2048, 2500, 32)


def image_tokens(w: int, h: int, field: int = 28) -> int:
    return math.ceil(w / field) * math.ceil(h / field)


def fit_scale(w: int, h: int, lim: Limits = CLAUDE) -> float:
    """Największa skala ≤ 1, przy której obraz mieści się w limitach (asystent sam go już nie zmniejszy)."""
    s = min(1.0, lim.edge / max(w, h), math.sqrt(lim.fields * lim.field ** 2 / (w * h)))
    while s > 0.05 and image_tokens(int(w * s), int(h * s), lim.field) > lim.fields:
        s *= 0.98
    return s


@dataclass
class ClaudeImage:
    path: Path
    page: int
    part: int
    first_measure: int | None      # numery taktów dorysowane na obrazie (None = nie wykryto kresek)
    last_measure: int | None
    systems: int
    width: int
    height: int
    parts: int = 1                 # na ile obrazów podzielono stronę

    @property
    def tokens(self) -> int:
        return image_tokens(self.width, self.height)

    @property
    def label(self) -> str:
        t = f"Strona {self.page}" + (f", część {self.part} z {self.parts}" if self.parts > 1 else "")
        if self.first_measure is not None:
            t += f" – takty {self.first_measure}–{self.last_measure}"
        return t


def page_images(proj, progress: Callable | None = None) -> list[Path]:
    """Strony po obróbce z odczytu (projekt/obrazy) – albo obróbka plików wejściowych teraz."""
    import re
    d = proj.work / "obrazy"
    imgs = sorted(p for p in d.glob("strona_*.png") if re.fullmatch(r"strona_\d+\.png", p.name)) if d.exists() else []
    if imgs:
        return imgs
    from ..omr.pipeline import prepare_images
    srcs = sorted(p for p in proj.input_dir.iterdir() if p.suffix.lower() in IMAGE_EXT) if proj.input_dir.exists() \
        else []
    if not srcs:
        raise FileNotFoundError("Ten utwór nie ma zdjęć ani skanów, a asystent AI czyta tylko obrazy.")
    return [p.image for p in prepare_images(srcs, d, True, progress)]


def _ink(gray: np.ndarray) -> np.ndarray:
    thr = min(160, int(np.percentile(gray, 5)) + 60)
    return gray < thr


def _ink_bbox(ink: np.ndarray) -> tuple[int, int, int, int]:
    """Obszar zadruku strony (bez pustych marginesów i pojedynczych plamek)."""
    H, W = ink.shape
    rows = np.where(ink.mean(1) > 0.004)[0]
    cols = np.where(ink.mean(0) > 0.004)[0]
    if len(rows) < 10 or len(cols) < 10:
        return 0, 0, W, H
    m = int(0.01 * max(W, H))
    return max(0, cols[0] - m), max(0, rows[0] - m), min(W, cols[-1] + m), min(H, rows[-1] + m)


def _read_counts(proj) -> dict[int, int]:
    """Ile taktów na każdej stronie przeczytał program (puste, gdy nie było odczytu ze zdjęć)."""
    try:
        from ..core.model import load_piece
        return dict(Counter(m["page"] for m in load_piece(proj.omr_piece_path)["measures"]))
    except (OSError, KeyError, ValueError):
        return {}


def _counted(systems: list, read: int | None) -> bool:
    """Zły numer przy takcie szkodzi bardziej niż brak numeru: kresek musi być tyle, ile taktów w odczycie programu,
    a bez odczytu tyle samo na górnej pięciolinii i na co najmniej połowie wszystkich, liczonych osobno."""
    return sum(len(s.measure_boxes()) for s in systems) == read if read else all(s.agree for s in systems)


def _reliable(systems: list, ink: np.ndarray) -> bool:
    """Numery taktów rysujemy tylko przy pewnym wykryciu: systemy o tym samym układzie, każdy z kreskami
    taktowymi, a każda długa pozioma linia na stronie należy do wykrytej pięciolinii (żadnej nie pominięto;
    tekst zwrotek i tytuł nie mają długich linii, więc nie przeszkadzają)."""
    if not systems or len({len(s.staves) for s in systems}) != 1:
        return False
    if any(not s.measure_boxes() for s in systems):
        return False
    k = max(30, int(ink.shape[1] * 0.25))
    hl = cv2.morphologyEx(ink.astype(np.uint8) * 255, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, 1)))
    rows = np.where(hl.max(1) > 0)[0]
    if len(rows) == 0:
        return False
    covered = np.zeros(len(rows), bool)
    for s in systems:
        for st in s.staves:
            covered |= (rows >= st.top - st.space) & (rows <= st.bottom + st.space)
    if covered.mean() < 0.95:
        return False
    # pochylone pięciolinie (zdjęcie) nie dają długich linii – drugi test: zadruk poza wykrytymi systemami
    x0, y0, x1, y1 = _ink_bbox(ink)
    prof = ink[y0:y1, x0:x1].mean(1)
    ink_rows = np.where(prof > 0.01)[0] + y0
    if len(ink_rows) == 0:
        return False
    inside = np.zeros(len(ink_rows), bool)
    for s in systems:
        sp = s.staves[0].space
        inside |= (ink_rows >= s.top - 6 * sp) & (ink_rows <= s.bottom + 9 * sp)
    return inside.mean() >= 0.85


def _cuts(ink_rows: np.ndarray, y0: int, y1: int, parts: int) -> list[int]:
    """Granice pasów: w najjaśniejszych wierszach w pobliżu równych podziałów (nie tniemy przez nuty/tekst)."""
    cuts = [y0]
    h = y1 - y0
    for k in range(1, parts):
        c = y0 + k * h // parts
        lo, hi = max(cuts[-1] + h // (4 * parts), c - h // (4 * parts)), min(y1 - 1, c + h // (4 * parts))
        seg = ink_rows[lo:hi]
        cuts.append(lo + int(np.argmin(seg)) if len(seg) else c)
    cuts.append(y1)
    return cuts


def build_images(proj, out_dir: Path | None = None, progress: Callable | None = None,
                 cancelled: Callable | None = None, limits: Limits = CLAUDE) -> list[ClaudeImage]:
    from ..omr.staves import analyze_page, draw_overlay
    out = Path(out_dir or proj.work / "claude")
    out.mkdir(parents=True, exist_ok=True)
    for old in (*out.glob("claude_s*.png"), *out.glob("nuty_s*.png")):      # obrazy z poprzedniego przygotowania
        old.unlink()
    pages = page_images(proj, progress)
    result: list[ClaudeImage] = []
    read = _read_counts(proj)
    n: int | None = 1          # następny numer taktu (None = numeracja przerwana na stronie bez numerów)
    for k, img_path in enumerate(pages, 1):
        if cancelled and cancelled():
            raise RuntimeError("Anulowano.")
        if progress:
            progress(int(100 * (k - 1) / len(pages)), f"Przygotowanie obrazu strony {k}…")
        gray = imread(img_path, cv2.IMREAD_GRAYSCALE)
        if gray is None:
            continue
        try:
            systems = analyze_page(gray)
        except Exception:  # noqa: BLE001 – rękopis / nietypowy układ
            systems = []
        H, W = gray.shape
        ink = _ink(gray)
        x0, y0, x1, y1 = _ink_bbox(ink)
        sp = float(np.median([st.space for s_ in systems for st in s_.staves])) if systems else 20.0
        numbered = n is not None and _reliable(systems, ink) and _counted(systems, read.get(k))
        if numbered:
            overlay, n_next = draw_overlay(gray, systems, n)
            # z marginesem na oznaczenia nad pierwszym systemem i tekst pod ostatnim
            y0 = max(0, min(y0, int(systems[0].top - 6 * sp)))
            y1 = min(H, max(y1, int(systems[-1].bottom + 7 * sp)))
        else:
            overlay, n_next = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR), None
        width = x1 - x0
        # podział na pasy: po systemach (gdy numerowane), inaczej w jasnych wierszach
        parts = 1   # dzielenie pomaga tylko do granicy wyznaczonej szerokością obrazu
        target = min(MIN_SPACE, sp * min(1.0, limits.edge / max(width, 1)) * 0.97)
        while parts < 6 and sp * fit_scale(width, (y1 - y0) // parts, limits) < target:
            parts += 1
        if numbered:
            parts = min(parts, len(systems))
            size = math.ceil(len(systems) / parts)
            groups = [systems[i:i + size] for i in range(0, len(systems), size)]
            cuts = [y0]
            for a, b in zip(groups, groups[1:]):
                cuts.append(int((a[-1].bottom + b[0].top) / 2 + 2 * sp))   # tekst pod systemem zostaje wyżej
            cuts.append(y1)
        else:
            groups = [[] for _ in range(parts)]
            cuts = _cuts(ink[:, x0:x1].mean(1), y0, y1, parts)
        meas_no = n
        page_imgs = []
        for j, grp in enumerate(groups, 1):
            crop = overlay[cuts[j - 1]:cuts[j], x0:x1]
            s = fit_scale(crop.shape[1], crop.shape[0], limits)
            img = cv2.resize(crop, (int(crop.shape[1] * s), int(crop.shape[0] * s)),
                             interpolation=cv2.INTER_AREA) if s < 1 else crop
            count = sum(len(sy.measure_boxes()) for sy in grp)
            p = imwrite(out / f"nuty_s{k:02d}_{j}.png", img)
            first = meas_no if numbered and count else None
            page_imgs.append(ClaudeImage(p, k, j, first, first + count - 1 if first else None, len(grp),
                                         img.shape[1], img.shape[0]))
            if numbered:
                meas_no += count
        for im in page_imgs:
            im.parts = len(page_imgs)
        result += page_imgs
        n = n_next
    if progress:
        progress(100, f"Gotowe: {len(result)} obrazów")
    return result
