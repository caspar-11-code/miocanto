"""Krok B: wstępna obróbka zdjęć / skanów nut (OpenCV).

obrót wg EXIF -> wykrycie kartki + korekta perspektywy -> wyrównanie oświetlenia -> prostowanie
(pochylenie + wygięcie pięciolinii, lokalnie) -> upscaling do ~300 DPI (odstęp linii ~20 px) -> progowanie.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

TARGET_SPACE = 20.0     # docelowy odstęp między liniami pięciolinii [px] (~300 DPI)


@dataclass
class PreResult:
    gray: np.ndarray                    # wyrównany obraz w skali szarości (do OMR)
    binary: np.ndarray                  # obraz binarny (czarne = 0)
    staff_space: float                  # odstęp linii po skalowaniu
    scale: float                        # współczynnik skalowania względem obrazu po perspektywie
    quality: dict = field(default_factory=dict)
    steps: list[str] = field(default_factory=list)
    homography: np.ndarray | None = None


# ------------------------------------------------------------------ wczytywanie
def imwrite(path: str | Path, img: np.ndarray) -> Path:
    """cv2.imwrite odporny na polskie litery w ścieżce (cv2 na Windows po cichu nie zapisuje takich plików)."""
    p = Path(path)
    ok, buf = cv2.imencode(p.suffix or ".png", img)
    if not ok:
        raise OSError(f"Nie udało się zakodować obrazu {p.name}")
    p.write_bytes(buf.tobytes())
    return p


def imread(path: str | Path, flags: int = cv2.IMREAD_COLOR) -> np.ndarray | None:
    """cv2.imread odporny na polskie litery w ścieżce."""
    data = np.fromfile(str(path), dtype=np.uint8)
    return cv2.imdecode(data, flags) if data.size else None


def load_pages(path: str | Path, dpi: int = 300) -> list[np.ndarray]:
    """Plik -> lista obrazów BGR (zdjęcie/skan: 1 strona, PDF: wszystkie strony)."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".pdf":
        from ..core.pdfpages import render_pdf
        return render_pdf(p, dpi=dpi)
    from ..core.images import open_image
    return [cv2.cvtColor(np.asarray(open_image(p)), cv2.COLOR_RGB2BGR)]


# ------------------------------------------------------------------ kartka
def _order_quad(pts: np.ndarray) -> np.ndarray:
    pts = pts.reshape(4, 2).astype(np.float32)
    s, d = pts.sum(1), np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]], np.float32)


def find_page(gray: np.ndarray) -> np.ndarray | None:
    """Czworokąt kartki (jasny obszar) – albo None, jeśli kartka wypełnia kadr / nie wykryto."""
    h, w = gray.shape
    k = 800.0 / max(h, w)
    small = cv2.resize(gray, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA)
    blur = cv2.GaussianBlur(small, (7, 7), 0)
    _, th = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    th = cv2.morphologyEx(th, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
    cnts, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return None
    c = max(cnts, key=cv2.contourArea)
    area = cv2.contourArea(c)
    if area < 0.25 * small.shape[0] * small.shape[1]:
        return None
    peri = cv2.arcLength(c, True)
    for eps in (0.02, 0.03, 0.04, 0.06):
        approx = cv2.approxPolyDP(c, eps * peri, True)
        if len(approx) == 4 and cv2.isContourConvex(approx):
            quad = _order_quad(approx) / k
            # kartka prawie na cały kadr – perspektywa niepotrzebna
            if area > 0.97 * small.shape[0] * small.shape[1]:
                return None
            return quad
    return None


def warp_page(img: np.ndarray, quad: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    tl, tr, br, bl = quad
    wdt = int(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl)))
    hgt = int(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr)))
    dst = np.array([[0, 0], [wdt - 1, 0], [wdt - 1, hgt - 1], [0, hgt - 1]], np.float32)
    H = cv2.getPerspectiveTransform(quad, dst)
    return cv2.warpPerspective(img, H, (wdt, hgt), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE), H


# ------------------------------------------------------------------ oświetlenie
def flatten_illumination(gray: np.ndarray) -> np.ndarray:
    """Odjęcie tła (cienie, nierówne światło): podział przez oszacowane tło."""
    h, w = gray.shape
    k = max(15, (min(h, w) // 25) | 1)
    bg = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    bg = cv2.medianBlur(bg, 21 if k > 21 else (k | 1))
    norm = cv2.divide(gray.astype(np.float32), bg.astype(np.float32) + 1.0, scale=255.0)
    norm = np.clip(norm, 0, 255).astype(np.uint8)
    # rozciągnięcie kontrastu (ciemne nuty -> czarne, papier -> biały)
    lo, hi = np.percentile(norm, 1), np.percentile(norm, 60)
    if hi - lo > 10:
        norm = np.clip((norm.astype(np.float32) - lo) * 255.0 / (hi - lo), 0, 255).astype(np.uint8)
    return norm


def binarize(gray: np.ndarray, staff_space: float = 10.0) -> np.ndarray:
    block = int(max(15, staff_space * 3)) | 1
    return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, block, 15)


# ------------------------------------------------------------------ pięciolinie
def estimate_staff_space(binary: np.ndarray) -> tuple[float, float]:
    """(odstęp linii, grubość linii) z histogramów pionowych serii pikseli w kolumnach."""
    inv = (binary == 0).astype(np.uint8)
    h, w = inv.shape
    cols = np.linspace(w * 0.1, w * 0.9, 60).astype(int)
    black_hist = np.zeros(80, int)
    pair_hist = np.zeros(120, int)
    for x in cols:
        col = inv[:, x]
        d = np.diff(np.concatenate(([0], col, [0])))
        starts, ends = np.where(d == 1)[0], np.where(d == -1)[0]
        runs = ends - starts
        for r in runs:
            if r < 80:
                black_hist[r] += 1
        # odstęp środek-środek kolejnych cienkich serii czarnych
        thin = [(s + e) / 2 for s, e, r in zip(starts, ends, runs) if r <= 6 or r < 0.3 * (ends - starts).mean() + 4]
        gaps = np.diff(thin) if len(thin) > 1 else []
        for g in gaps:
            gi = int(round(g))
            if 3 <= gi < 120:
                pair_hist[gi] += 1
    thick = float(np.argmax(black_hist[1:]) + 1) if black_hist[1:].any() else 2.0
    if pair_hist.any():
        sm = np.convolve(pair_hist, [1, 2, 1], "same")
        space = float(np.argmax(sm[4:]) + 4)
    else:
        space = 10.0
    return space, thick


def horizontal_line_mask(binary: np.ndarray, staff_space: float) -> np.ndarray:
    inv = 255 - binary
    klen = int(max(20, staff_space * 4))
    return cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (klen, 1)))


def estimate_skew(binary: np.ndarray, staff_space: float) -> float:
    """Kąt pochylenia pięciolinii [stopnie] z odcinków linii (Hough probabilistyczny)."""
    mask = horizontal_line_mask(binary, staff_space)
    lines = cv2.HoughLinesP(mask, 1, np.pi / 720, threshold=80, minLineLength=int(staff_space * 6),
                            maxLineGap=int(staff_space))
    if lines is None:
        return 0.0
    angs, wts = [], []
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        a = np.degrees(np.arctan2(y2 - y1, x2 - x1))
        if abs(a) < 8:
            angs.append(a)
            wts.append(np.hypot(x2 - x1, y2 - y1))
    if not angs:
        return 0.0
    order = np.argsort(angs)
    angs, wts = np.array(angs)[order], np.array(wts)[order]
    cum = np.cumsum(wts)
    return float(angs[np.searchsorted(cum, cum[-1] / 2)])


def rotate(img: np.ndarray, angle: float) -> np.ndarray:
    h, w = img.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def dewarp(gray: np.ndarray, binary: np.ndarray, staff_space: float, strips: int = 24) -> tuple[np.ndarray, float]:
    """Prostowanie wygiętych pięciolinii: lokalne przesunięcia pionowe wyznaczane w pionowych pasach
    przez korelację profili linii z pasem środkowym (pozycje linii wyznaczane lokalnie, nie jedną prostą).
    Zwraca (obraz, maksymalne wygięcie w px)."""
    h, w = gray.shape
    mask = horizontal_line_mask(binary, staff_space).astype(np.float32) / 255.0
    sw = w // strips
    if sw < staff_space * 3:
        return gray, 0.0
    profiles = [mask[:, k * sw:(k + 1) * sw].sum(1) for k in range(strips)]
    ref_k = strips // 2
    win = int(staff_space * 6)
    step = int(staff_space * 3)
    max_shift = int(staff_space * 2.5)
    anchors = list(range(win, h - win, step))
    if not anchors:
        return gray, 0.0
    shifts = np.zeros((len(anchors), strips), np.float32)
    valid = np.zeros_like(shifts, bool)

    def best_shift(a: np.ndarray, b: np.ndarray) -> tuple[int, float]:
        if a.std() < 1e-3 or b.std() < 1e-3:
            return 0, 0.0
        best, bs = 0, -1.0
        for s in range(-max_shift, max_shift + 1):
            bb = np.roll(b, s)
            c = float(np.dot(a - a.mean(), bb - bb.mean()) / (a.std() * bb.std() * len(a) + 1e-6))
            if c > bs:
                bs, best = c, s
        return best, bs

    # propagacja od środka na boki (sąsiednie pasy są podobne)
    for ai, y in enumerate(anchors):
        sl = slice(y - win, y + win)
        valid[ai, ref_k] = True
        for direction in (1, -1):
            prev = profiles[ref_k][sl]
            prev_shift = 0
            k = ref_k + direction
            while 0 <= k < strips:
                seg = profiles[k][max(0, y - win - prev_shift):y + win - prev_shift]
                if len(seg) != len(prev):
                    break
                s, c = best_shift(prev, seg)
                if c > 0.5:
                    prev_shift += s
                    shifts[ai, k] = -prev_shift
                    valid[ai, k] = True
                    prev = profiles[k][max(0, y - win - prev_shift):y + win - prev_shift]
                    if len(prev) != 2 * win:
                        break
                k += direction
    # uzupełnij brakujące, wygładź
    for ai in range(len(anchors)):
        row = shifts[ai]
        if valid[ai].sum() >= 2:
            xs = np.where(valid[ai])[0]
            shifts[ai] = np.interp(np.arange(strips), xs, row[xs])
    shifts = cv2.GaussianBlur(shifts, (5, 5), 0) if shifts.shape[0] >= 5 and shifts.shape[1] >= 5 else shifts
    amp = float(np.abs(shifts).max()) if shifts.size else 0.0
    if amp < 1.0:
        return gray, amp
    # pełna mapa przemieszczeń
    xs = (np.arange(strips) + 0.5) * sw
    field_small = shifts
    fy = cv2.resize(field_small, (w, len(anchors)), interpolation=cv2.INTER_LINEAR)
    full = np.zeros((h, w), np.float32)
    ay = np.array(anchors, np.float32)
    for x0 in range(0, w, 1):
        pass
    # interpolacja pionowa między kotwicami
    rows = np.clip(np.interp(np.arange(h), ay, np.arange(len(anchors))), 0, len(anchors) - 1)
    r0 = np.floor(rows).astype(int)
    r1 = np.minimum(r0 + 1, len(anchors) - 1)
    t = (rows - r0)[:, None]
    full = fy[r0] * (1 - t) + fy[r1] * t
    map_x = np.tile(np.arange(w, dtype=np.float32), (h, 1))
    map_y = (np.arange(h, dtype=np.float32)[:, None] - full).astype(np.float32)
    out = cv2.remap(gray, map_x, map_y, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return out, amp


def sharpness(gray: np.ndarray) -> float:
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


# ------------------------------------------------------------------ całość
def preprocess(img_bgr: np.ndarray, do_perspective: bool = True, do_dewarp: bool = True) -> PreResult:
    steps = []
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr.ndim == 3 else img_bgr.copy()
    H = None
    if do_perspective:
        quad = find_page(gray)
        if quad is not None:
            gray, H = warp_page(gray, quad)
            steps.append("korekta perspektywy (wykryto kartkę)")
    flat = flatten_illumination(gray)
    steps.append("wyrównanie oświetlenia")
    b0 = binarize(flat)
    space0, thick0 = estimate_staff_space(b0)
    angle = estimate_skew(b0, space0)
    if abs(angle) > 0.15:
        flat = rotate(flat, angle)
        steps.append(f"wyprostowanie pochylenia {angle:+.2f}°")
    # skalowanie do ~300 DPI
    scale = 1.0
    if space0 > 0 and (space0 < TARGET_SPACE * 0.8 or space0 > TARGET_SPACE * 1.6):
        scale = float(np.clip(TARGET_SPACE / space0, 0.4, 4.0))
        flat = cv2.resize(flat, None, fx=scale, fy=scale,
                          interpolation=cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA)
        steps.append(f"skalowanie ×{scale:.2f} (odstęp linii {space0:.0f} → {space0 * scale:.0f} px)")
    space = space0 * scale
    b1 = binarize(flat, space)
    bend = 0.0
    if do_dewarp:
        flat, bend = dewarp(flat, b1, space)
        if bend >= 1.0:
            steps.append(f"prostowanie wygiętych pięciolinii (do {bend:.0f} px)")
            b1 = binarize(flat, space)
    # lekkie wygładzenie szumu i doostrzenie
    flat = cv2.fastNlMeansDenoising(flat, None, 7, 7, 21) if max(flat.shape) < 5000 else flat
    q = {"staff_space_orig": space0, "line_thickness": thick0, "skew_deg": angle, "bend_px": bend,
         "sharpness": sharpness(cv2.resize(flat, None, fx=TARGET_SPACE / max(space, 1), fy=TARGET_SPACE / max(space, 1))),
         "resolution_ok": space0 >= 12}
    return PreResult(flat, binarize(flat, space), space, scale, q, steps, H)


def save_preprocessed(path_in: str | Path, out_dir: str | Path) -> list[tuple[Path, PreResult]]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    res = []
    for k, img in enumerate(load_pages(path_in)):
        r = preprocess(img)
        p = out_dir / f"{Path(path_in).stem}_p{k + 1}_pre.png"
        imwrite(p, r.gray)
        res.append((p, r))
    return res
