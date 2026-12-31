"""Import do projektu: zdjęcia/PDF → OMR; MusicXML/MIDI/MSCZ → wyodrębnienie głosu; JSON → wczytanie.
Ocena jakości odczytu i podpowiedź trybu „Odczyt przez Claude”."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .model import load_piece
from .project import Project
from .validate import summary, validate_piece

DIGITAL = {".musicxml", ".xml", ".mxl", ".mid", ".midi", ".mscz"}
IMAGES = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".hif", ".tif", ".tiff", ".bmp", ".webp", ".pdf"}
JSONS = {".json"}
ALL_EXT = DIGITAL | IMAGES | JSONS


def classify(files: list[str | Path]) -> str:
    exts = {Path(f).suffix.lower() for f in files}
    if not exts:
        raise ValueError("Nie wybrano plików.")
    bad = exts - ALL_EXT
    if bad:
        raise ValueError(f"Nieobsługiwany typ pliku: {', '.join(sorted(bad))}")
    if exts & JSONS:
        return "json"
    if exts & DIGITAL:
        return "digital"
    return "images"


def guess_title(files: list[str | Path]) -> str:
    if not files:
        return ""
    stem = Path(files[0]).stem
    for junk in ("IMG_", "img_", "WhatsApp Image", "scan", "Scan", "page", "strona"):
        if stem.startswith(junk):
            return ""
    return stem.replace("_", " ").replace("-", " ").strip()


@dataclass
class ImportResult:
    piece: dict
    warnings: list[str] = field(default_factory=list)
    quality: dict = field(default_factory=dict)


def assess_quality(piece: dict, kind: str, pages: list[dict] | None = None, errors: int = 0) -> dict:
    """Poziom pewności odczytu: dobra / średnia / słaba (+ czy proponować tryb hybrydowy)."""
    s = summary(piece)
    total = max(1, s.get("measures") or len(piece["measures"]))
    low, med = s.get("low", 0), s.get("medium", 0)
    reasons = []
    low_frac, any_frac = low / total, (low + med) / total
    if kind != "images":
        level = "dobra" if low_frac < 0.05 else "średnia"
        return {"level": level, "low": low, "medium": med, "total": total, "suggest_hybrid": False,
                "reasons": reasons}
    small = [k + 1 for k, p in enumerate(pages or []) if p.get("quality") and not p["quality"].get("resolution_ok", True)]
    if small:
        reasons.append("niska rozdzielczość zdjęć (str. " + ", ".join(map(str, small)) +
                       ") – zrób zdjęcie bliżej lub wyślij oryginał w pełnej rozdzielczości")
    if errors:
        bad = [str(k + 1) for k, p in enumerate(pages or []) if p.get("error")]
        reasons.append("BRAKUJE NUT ze stron: " + ", ".join(bad) + f" (nieodczytane: {errors} z {len(pages or [])})"
                       if bad else f"liczba nieodczytanych stron: {errors}")
    if low_frac >= 0.25:
        reasons.append(f"{low} z {total} taktów ma poważne wątpliwości")
    elif any_frac >= 0.5:
        reasons.append(f"{low + med} z {total} taktów do sprawdzenia")
    if low_frac < 0.1 and any_frac < 0.3 and not errors:
        level = "dobra"
    elif low_frac < 0.25 and any_frac < 0.5 and not errors:
        level = "średnia"
    else:
        level = "słaba"
    return {"level": level, "low": low, "medium": med, "total": total,
            "suggest_hybrid": level == "słaba", "reasons": reasons}


def read_lines(proj: Project, settings: dict, progress: Callable[[int, str], None] | None = None,
               cancelled: Callable[[], bool] | None = None) -> list[dict]:
    """Linie partytury dla projektu odczytanego starszą wersją (bez linie.json). Nie zmienia nut ani poprawek:
    korzysta z zapisanego wyniku rozpoznawania."""
    srcs = proj.source_paths()
    kind = classify(srcs)
    if kind == "digital":
        from .extract_voice import load_score, score_lines, tag_slurs
        score, is_midi = load_score(next(p for p in srcs if p.suffix.lower() in DIGITAL), settings)
        tag_slurs(score)
        lines = [{**x, "page": 1, "start": 0} for x in score_lines(score, proj.voice, is_midi)]
    elif kind == "images":
        from ..omr.pipeline import run_omr
        lines = run_omr([p for p in srcs if p.suffix.lower() in IMAGES], proj.work, proj.voice,
                        settings.get("omr_engine", "auto"), proj.title, settings.get("device", "auto"), True,
                        progress, cancelled, reuse=True).lines
    else:
        lines = []
    proj.save_lines(lines)
    return lines


def import_project(proj: Project, settings: dict, progress: Callable[[int, str], None] | None = None,
                   cancelled: Callable[[], bool] | None = None, engine: str | None = None,
                   reuse: bool = False, resume: bool = False) -> ImportResult:
    """reuse: nie czytaj zdjęć ponownie (inny głos z tych samych nut). resume: dokończ przerwany odczyt."""
    srcs = proj.source_paths()
    kind = classify(srcs)
    proj.kind = kind
    lines: list[dict] = []
    warnings: list[str] = []
    if kind == "json":
        piece = load_piece(next(p for p in srcs if p.suffix.lower() == ".json"))
        piece.setdefault("title", proj.title)
        piece["voice"] = piece.get("voice") or proj.voice
        warnings += validate_piece(piece, piece["voice"])
        proj.engine = "json"
    elif kind == "digital":
        from .extract_voice import detect_layout, load_score, score_lines, score_to_piece, tag_slurs
        src = next(p for p in srcs if p.suffix.lower() in DIGITAL)
        if progress:
            progress(20, f"Wczytywanie {src.name}…")
        score, is_midi = load_score(src, settings)
        tag_slurs(score)
        layout = detect_layout(score)
        piece, w = score_to_piece(score, proj.voice, str(src), respell=is_midi, layout=layout)
        warnings += w
        if progress:
            progress(70, "Zapisywanie pozostałych linii partytury…")
        lines = [{**x, "page": 1, "start": 0} for x in score_lines(score, proj.voice, is_midi, layout)]
        warnings += validate_piece(piece, proj.voice, reset=False)
        proj.engine = "plik cyfrowy"
    else:
        from ..omr.pipeline import run_omr
        from .learning import after_reading, keep_corrections, load_lessons
        from .verified import keep_verified
        images = [p for p in srcs if p.suffix.lower() in IMAGES]
        if settings.get("learn", True) and not proj.unfinished():
            keep_verified(proj)             # zanim nowy odczyt zastąpi stary
        keep_corrections(proj.work)
        lessons = load_lessons(proj.voice, [proj.dir]) if settings.get("learn", True) else []
        run = run_omr(images, proj.work, proj.voice, engine or settings.get("omr_engine", "auto"), proj.title,
                      settings.get("device", "auto"), True, progress, cancelled, reuse=reuse, resume=resume,
                      double_check=bool(settings.get("omr_double_check")))
        piece = run.piece
        lines = run.lines
        warnings += after_reading(piece, proj.voice, lessons) + run.warnings
        proj.engine = run.engine
        proj.pages = []
        for pg in run.pages:
            img = Path(pg.image)
            try:
                rel = str(img.relative_to(proj.work))
            except ValueError:
                rel = str(img)
            proj.pages.append({"image": rel, "source": Path(pg.source).name, "measure_range": list(pg.measure_range),
                               "measures": pg.measures, "quality": pg.quality, "error": pg.error,
                               "seconds": round(pg.seconds, 1)})
    piece["title"] = proj.title or piece.get("title") or "Utwór"
    piece["voice"] = proj.voice
    errors = sum(1 for p in proj.pages if p.get("error")) if kind == "images" else 0
    quality = assess_quality(piece, kind, proj.pages, errors)
    proj.quality, proj.warnings, proj.status = quality, warnings, "odczytany"
    proj.save_piece(piece, original=True)
    proj.save_lines(lines)
    proj.save()
    return ImportResult(piece, warnings, quality)
