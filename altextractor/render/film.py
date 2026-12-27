"""Partia na telefon: jeden plik MP4 z nutami głosu i nagraniem, do wysłania komunikatorem.

Film, bo odtwarza się od razu w rozmowie (Telegram, WhatsApp, Messenger) na każdym telefonie, bez instalowania czegokolwiek.
LilyPond składa nuty na wąskiej kartce bez podziału na strony i zostawia w PDF odnośniki od nut do wierszy pliku .ly, stąd
wiadomo, gdzie leży każda nuta. Obraz zmienia się tylko z kolejną nutą: podświetlony takt i nuta, a widok przesuwa się tak,
żeby następny wiersz był zawsze widoczny.
"""
from __future__ import annotations

import ctypes
import re
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from ..core.i18n import tr
from ..core.model import VOICE_NAMES_PL, file_word, iter_measures, output_basename, time_to_quarters
from ..core.paths import tool
from ..core.pdfpages import PDFIUM, render_pdf
from ..core.performance import Performance, build_performance
from .audio import ToolError, run_tool
from .lilypond_writer import compile_pdf, piece_to_ly

WIDTH, HEIGHT, FPS, BAR = 1080, 1920, 12, 14            # BAR = wysokość paska postępu na dole [px]
MEASURE_TINT, NOTE_TINT, BAR_COLOR = (214, 243, 255), (92, 200, 255), (60, 150, 235)       # BGR


@dataclass
class Sheet:
    """Nuty jako jeden długi obraz i położenie każdego zdarzenia: (takt, nuta) → (wiersz, x lewej, x prawej)."""
    image: np.ndarray
    at: dict[tuple[int, int], tuple[int, int, int]]
    rows: list[tuple[int, int]]                             # góra i dół każdego wiersza nut [px]
    bars: dict[int, tuple[int, int]]                        # takt → lewa i prawa krawędź w jego wierszu [px]


def _links(pdf: bytes) -> tuple[list[tuple[int, int, float, float, float, float]], float, float]:
    """Odnośniki z PDF: (wiersz pliku .ly, kolumna, lewa, góra, prawa, dół) w punktach od lewego górnego rogu."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    doc = pdfium.PdfDocument(pdf)
    try:
        page = doc[0]
        w, h = page.get_size()
        out, pos, link = [], ctypes.c_int(0), raw.FPDF_LINK()
        while raw.FPDFLink_Enumerate(page.raw, ctypes.byref(pos), ctypes.byref(link)):
            rect = raw.FS_RECTF()
            raw.FPDFLink_GetAnnotRect(link, ctypes.byref(rect))
            action = raw.FPDFLink_GetAction(link)
            size = raw.FPDFAction_GetURIPath(doc.raw, action, None, 0)
            buf = ctypes.create_string_buffer(size)
            raw.FPDFAction_GetURIPath(doc.raw, action, buf, size)
            m = re.search(rb":(\d+):(\d+):\d+\0*$", buf.raw)
            if m:
                top, bottom = max(rect.top, rect.bottom), min(rect.top, rect.bottom)
                out.append((int(m[1]), int(m[2]), rect.left, h - top, rect.right, h - bottom))
        page.close()
        return out, w, h
    finally:
        doc.close()


def make_sheet(piece: dict, settings: dict, subtitle: str, work: Path) -> Sheet:
    ly = piece_to_ly(piece, settings, phone=subtitle)
    pdf = work / "telefon.pdf"
    res = compile_pdf(ly, pdf, keep_ly=False, links=True)
    if not res["ok"]:
        raise ToolError("Nie udało się złożyć nut na telefon: " + "; ".join(res["errors"][:3]))
    with PDFIUM:
        links, w, _h = _links(pdf.read_bytes())
    k = WIDTH / w
    image = render_pdf(pdf, dpi=k * 72, pages=1)[0]
    if image.shape[1] != WIDTH:                             # zaokrąglenie przy rysowaniu strony
        image = image[:, :WIDTH] if image.shape[1] > WIDTH else np.pad(
            image, ((0, 0), (0, WIDTH - image.shape[1]), (0, 0)), constant_values=255)
    tags = {n: (int(m[1]), int(m[2]), m.start()) for n, line in enumerate(ly.splitlines(), 1)
            if (m := re.search(r"%@(\d+),(\d+)$", line))}
    heads: dict[tuple[int, int], list] = {}
    for ln, col, x0, y0, x1, y1 in links:
        if ln in tags:
            mi, ei, end = tags[ln]
            token = ly.splitlines()[ln - 1][:end]
            if col <= (token.find(">") if token.startswith("<") else 0):        # główka albo pauza, nie łuk i nie dynamika
                heads.setdefault((mi, ei), []).append((x0 * k, y0 * k, x1 * k, y1 * k))
    if not heads:
        raise ToolError("Nie udało się znaleźć nut na obrazie dla telefonu.")
    boxes = {key: (min(b[0] for b in v), min(b[1] for b in v), max(b[2] for b in v), max(b[3] for b in v))
             for key, v in heads.items()}
    order, row, prev_x = sorted(boxes), 0, -1.0
    row_of, bands = {}, []
    for key in order:
        x0, y0, _x1, y1 = boxes[key]
        if x0 < prev_x - 1:
            row += 1
        prev_x = x0
        row_of[key] = row
        if row == len(bands):
            bands.append([y0, y1])
        bands[row] = [min(bands[row][0], y0), max(bands[row][1], y1)]
    # całe pięciolinie (wiersz z samymi pauzami sięgałby tylko do połowy pięciolinii)
    solid = np.flatnonzero((image.max(axis=2) < 110).mean(axis=1) > 0.6)
    staves = np.split(solid, np.flatnonzero(np.diff(solid) > 10 * k) + 1) if len(solid) else []
    if len(staves) == len(bands):
        bands = [[min(b[0], float(s[0])), max(b[1], float(s[-1]))] for b, s in zip(bands, staves)]
    words = next((n for n, line in enumerate(ly.splitlines(), 1) if "\\new Lyrics" in line), 10 ** 9)
    for ln, _col, _x0, y0, _x1, y1 in links:                # sylaby: pod najbliższym wierszem nut powyżej
        r = max((r for r, b in enumerate(bands) if b[0] <= y0 * k), default=None)
        if ln >= words and r is not None:
            bands[r][1] = max(bands[r][1], y1 * k)
    for ln, _col, _x0, y0, _x1, y1 in links:                # tempo, dynamika, znaki: nad swoim wierszem
        r = next((r for r, b in enumerate(bands) if b[1] >= y1 * k), None)
        if ln < words and r is not None:
            bands[r][0] = min(bands[r][0], y0 * k)
    ink = (image.min(axis=(1, 2)) < 128)
    cuts = [max(0, int(bands[0][0] - 16 * k))]
    for a, b in zip(bands, bands[1:]):                      # granica w najdłuższym pustym pasie między wierszami
        lo, hi = int(a[1]), int(b[0])
        best, start = (0, (lo + hi) // 2), None
        for y in range(lo, hi + 1):
            if y < hi and not ink[y]:
                start = y if start is None else start
            elif start is not None:
                best = max(best, (y - start, (y + start) // 2))
                start = None
        cuts.append(best[1])
    cuts.append(min(image.shape[0], int(bands[-1][1] + 14 * k)))
    rows = list(zip(cuts, cuts[1:]))
    return Sheet(image, {key: (row_of[key], int(b[0]), int(b[2])) for key, b in boxes.items()}, rows,
                 _bars(image, boxes, row_of, rows, staff=20 * k))


def _bars(image: np.ndarray, boxes: dict, row_of: dict, rows: list, staff: float) -> dict[int, tuple[int, int]]:
    """Krawędzie taktów: kreska taktowa to najwyższa pionowa linia między ostatnią nutą taktu a pierwszą następnego."""
    first, last = {}, {}
    for key in sorted(boxes):
        first.setdefault(key[0], key)
        last[key[0]] = key
    left, right = {}, {}
    for m, n in zip(sorted(first), sorted(first)[1:]):
        r = row_of[last[m]]
        if row_of[first[n]] != r:
            continue
        a, b = int(boxes[last[m]][2]) + 4, int(boxes[first[n]][0]) - 2
        x = (a + b) // 2
        if b > a:
            dark = (image[rows[r][0]:rows[r][1], a:b].max(axis=2) < 110).sum(axis=0)
            if dark.max() >= 0.9 * staff:
                x = a + int(dark.argmax())
        right[m] = left[n] = x
    return {m: (left.get(m, int(boxes[key][0]) - 26), right.get(m, WIDTH - 20)) for m, key in first.items()}


def timeline(piece: dict, perf: Performance, fermata: float = 1.8) -> list[tuple[float, int, int]]:
    """(sekunda, takt, nuta albo pauza) w kolejności wykonania, z powtórkami i fermatami.
    Nuta -1 = odliczanie: podświetlony jest sam takt, od którego się zaczyna."""
    ctxs = list(iter_measures(piece))
    sung: dict[tuple[int, int], list[float]] = {}
    for n in perf.notes:
        if n.channel == "voice":
            sung.setdefault((n.measure_index, n.event_index), []).append(n.start)
    out = [(0.0, perf.measure_starts[0][1], -1)] if perf.count_in_beats else []
    ends = [b for b, _i in perf.measure_starts[1:]] + [perf.end_beat]
    for (beat, mi), end in zip(perf.measure_starts, ends):
        sig, t = float(time_to_quarters(ctxs[mi].time)), beat
        for ei, ev in enumerate(ctxs[mi].events or [None]):
            hit = next((s for s in sung.get((mi, ei), []) if beat - 1e-6 <= s < end - 1e-6), None)
            t = min(end, t if hit is None else hit)
            out.append((perf.seconds_at(t), mi, ei))
            if ev is not None:
                d = float(sig if (ev.kind == "mrest" and not ev.mul) else ev.dur)
                t += d * ((ev.fermata_factor or fermata) if ev.fermata else 1.0)
    return out


def _frame(sheet: Sheet, top: int, mi: int, ei: int) -> np.ndarray:
    view = HEIGHT - BAR
    img = sheet.image[top:top + view].copy()
    if len(img) < view:
        img = np.concatenate([img, np.full((view - len(img), WIDTH, 3), 255, np.uint8)])
    here = sheet.at.get((mi, ei)) or sheet.at.get((mi, 0))
    if here:
        row, x0, x1 = here
        y0, y1 = (max(0, y - top) for y in sheet.rows[row])

        def tint(a: int, b: int, color) -> None:
            part = img[y0:y1, max(0, a):min(WIDTH, b)]
            part[:] = (part.astype(np.uint16) * np.array(color, np.uint16) // 255).astype(np.uint8)
        tint(*sheet.bars[mi], MEASURE_TINT)
        if ei >= 0:
            tint(x0 - 10, x1 + 10, NOTE_TINT)
    return img


def make_film(piece: dict, sound: Path, out: Path, settings: dict, factor: float, subtitle: str) -> Path:
    """sound: gotowe nagranie MP3 z tym samym tempem (`factor`), z odliczaniem i wskazówkami."""
    perf = build_performance(piece, settings, factor)
    total = perf.total_seconds
    work = Path(tempfile.mkdtemp(prefix="altx_film_"))
    try:
        with ThreadPoolExecutor(6) as pool:
            sheet = make_sheet(piece, settings, subtitle, work)
            steps = timeline(piece, perf, float(settings.get("fermata_factor", 1.8)))
            view, top, shown, lines, writes = HEIGHT - BAR, 0, 0, [], []
            last = len(sheet.rows) - 1
            lowest = max(0, sheet.rows[last][1] - view)     # niżej widok nie schodzi: ostatnia strona jest pełna
            frames = round(total * FPS)
            starts = [0] + [round(t * FPS) for t, _m, _e in steps[1:]] + [frames]
            made: dict[tuple, str] = {}
            for (_t, mi, ei), a, b in zip(steps, starts, starts[1:]):
                if b <= a:
                    continue
                here = sheet.at.get((mi, ei)) or sheet.at.get((mi, 0))
                if here:
                    row = here[0]
                    if sheet.rows[row][0] < top or sheet.rows[min(row + 1, last)][1] > top + view:
                        top = 0 if row == 0 else min(sheet.rows[row][0], lowest)
                progress = int(WIDTH * a / frames / 8) * 8
                key = (top, mi, ei, progress)
                if key not in made:
                    made[key] = f"{shown:05d}.jpg"
                    shown += 1

                    def save(name=made[key], args=(top, mi, ei), done=progress) -> None:
                        img = np.concatenate([_frame(sheet, *args), np.full((BAR, WIDTH, 3), 235, np.uint8)])
                        img[-BAR:, :done] = BAR_COLOR
                        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 96])
                        if not ok:
                            raise ToolError("Nie udało się zapisać obrazu filmu.")
                        (work / name).write_bytes(buf.tobytes())
                    writes.append(pool.submit(save))
                lines.append(f"file '{made[key]}'\nduration {(b - a) / FPS:.4f}")
            for f in writes:
                f.result()
            lines.append(lines[-1].split("\n")[0])          # ostatni obraz trzeba podać drugi raz (tak czyta to ffmpeg)
            (work / "lista.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        tmp = work / "film.mp4"
        cp = run_tool([tool("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
                       "-i", "lista.txt", "-i", sound.resolve(), "-map", "0:v", "-map", "1:a",
                       "-vf", f"scale=out_range=tv,format=yuv420p,fps={FPS}", "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage",
                       "-crf", "27", "-profile:v", "main", "-g", str(FPS * 10),
                       "-ar", "44100", "-ac", "2", "-c:a", "aac", "-aac_coder", "fast", "-b:a", "128k", "-t", f"{total:.3f}",
                       "-metadata", f"title={piece.get('title', '')}", "-movflags", "+faststart", tmp], cwd=work)
        if cp.returncode != 0 or not tmp.exists():
            raise ToolError(f"Film nie powstał:\n{cp.stderr_text[-2000:]}")
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(tmp, out)
        return out
    finally:
        shutil.rmtree(work, ignore_errors=True)


def generate_films(piece: dict, out_dir: str | Path, settings: dict, sounds: dict[str, Path]) -> dict[str, Path]:
    """Dwa filmy naraz: w tempie i wolny. sounds: gotowe nagrania {„tempo”: plik, „wolno”: plik}."""
    base, slow = output_basename(piece), float(settings.get("slow_factor", 0.7))
    voice = tr(VOICE_NAMES_PL.get(piece.get("voice", "A"), "Alt"))
    jobs = {"film": ("tempo", 1.0, tr("w tempie")), "film_wolno": ("wolno", slow, tr("wolno"))}
    with ThreadPoolExecutor(2) as pool:
        futs = {k: pool.submit(make_film, piece, Path(sounds[snd]), Path(out_dir) / f"{base}_{file_word(k)}.mp4", settings,
                               f, f"{voice}, {sub}") for k, (snd, f, sub) in jobs.items()}
        return {k: f.result() for k, f in futs.items()}
