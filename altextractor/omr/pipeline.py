"""Potok dla zdjęć/PDF: obróbka (B) -> OMR (C) -> wyodrębnienie głosu (E) -> walidacja (D)."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ..core.extract_voice import score_to_piece
from ..core.validate import (_flag, adopt_clean, autocorrect_octaves, flag_disagreements, is_broken, summary,
                             validate_piece)
from .base import ENGINES, OMREngine, available_engines
from .boxes import read_merged, save_boxes, spread_file, spread_rows
from .preprocess import imwrite, load_pages, preprocess
from .regroup import regroup_score
from .accidentals import drop_invented, flag_score
from .doubts import flag_doubts, tag_doubts
from .repeats import check_open_repeats, refine_form, tag_positions
from .rhythm_fix import count_changed, drop_stray_time, fix_score

log = logging.getLogger(__name__)
DEFAULT_ORDER = ["homr", "audiveris", "oemer"]   # kolejność według tests/benchmark_omr.py


@dataclass
class PageInfo:
    source: Path
    image: Path                       # obraz podany do OMR
    musicxml: list[Path] = field(default_factory=list)
    seconds: float = 0.0
    measures: int = 0
    steps: list[str] = field(default_factory=list)
    quality: dict = field(default_factory=dict)
    error: str = ""
    measure_range: tuple[int, int] = (0, 0)   # indeksy taktów utworu z tej strony


@dataclass
class OMRRun:
    piece: dict
    pages: list[PageInfo]
    engine: str
    warnings: list[str]
    summary: dict
    seconds: float
    lines: list[dict] = field(default_factory=list)      # wszystkie linie partytury (score_lines) z pozycją w utworze


def pick_engine(name: str | None) -> OMREngine:
    if name and name != "auto" and name in ENGINES and ENGINES[name].available():
        return ENGINES[name]
    for n in DEFAULT_ORDER:
        if ENGINES[n].available():
            return ENGINES[n]
    raise RuntimeError("Brakuje dodatku do czytania zdjęć. Pobierz go: Ustawienia → Czytanie zdjęć.")


def prepare_images(sources: list[Path], work: Path, use_preprocess: bool = True,
                   progress: Callable[[int, str], None] | None = None) -> list[PageInfo]:
    work.mkdir(parents=True, exist_ok=True)
    pages: list[PageInfo] = []
    k = 0
    for src in sources:
        for img in load_pages(src):
            k += 1
            if progress:
                progress(0, f"Obróbka strony {k}…")
            out = work / f"strona_{k:02d}.png"
            if use_preprocess:
                r = preprocess(img, do_dewarp=False)
                imwrite(out, r.gray)
                pages.append(PageInfo(Path(src), out, steps=r.steps, quality=r.quality))
            else:
                imwrite(out, img)
                pages.append(PageInfo(Path(src), out))
    return pages


FORM_NUMBER_KEYS = ("segno", "fine", "coda", "to_coda", "ds_al_fine_at", "dc_al_fine_at", "ds_al_coda_at",
                    "dc_al_coda_at", "ds_at", "dc_at")


def _renumber_form(form: dict, nmap: dict) -> dict:
    """Numery taktów w „form” strony -> numery w całym utworze."""
    out: dict = {}
    reps = []
    for r in form.get("repeats") or []:
        r = dict(r) if isinstance(r, dict) else {"start": r[0], "end": r[1] if len(r) > 1 else None}
        for key in ("start", "end"):
            if r.get(key) is not None:
                r[key] = nmap.get(r[key], r[key])
        if r.get("endings"):
            r["endings"] = [[nmap.get(x, x) for x in rng] for rng in r["endings"]]
        reps.append(r)
    if reps:
        out["repeats"] = reps
    for key in FORM_NUMBER_KEYS:
        if form.get(key) is not None:
            out[key] = nmap.get(form[key], form[key])
    return out


def _join_repeats(reps: list[dict]) -> list:
    """Początek repetycji na jednej stronie i koniec na następnej -> jedna repetycja."""
    out: list[dict] = []
    for r in reps:
        r = {"start": r.get("start"), "end": r.get("end"), **{k: v for k, v in r.items() if k not in ("start", "end")}}
        prev = out[-1] if out else None
        if prev is not None and prev["end"] is None and r["start"] is None and r["end"] is not None:
            out[-1] = {**r, "start": prev["start"]}
        else:
            out.append(r)
    return [[r["start"], r["end"]] if set(r) == {"start", "end"} and None not in r.values() else r for r in out]


def merge_pieces(parts: list[dict], title: str, voice: str) -> dict:
    piece = {"title": title, "voice": voice, "pages": len(parts), "form": {}, "measures": []}
    n = 0
    repeats: list[dict] = []
    for k, p in enumerate(parts):
        nmap: dict = {}
        if k == 0:
            for key in ("clef", "layout"):
                if p.get(key):
                    piece[key] = p[key]
        for m in p["measures"]:
            m = dict(m)
            old_n = m.get("n")
            if m.get("partial") and not piece["measures"]:
                m["n"] = 0
            elif m.get("partial"):
                m["n"] = n + 0.5
            else:
                n += 1
                m["n"] = n
            nmap[old_n] = m["n"]
            m["page"] = p.get("page_no") or k + 1
            piece["measures"].append(m)
        form = _renumber_form(p.get("form") or {}, nmap)
        repeats += form.pop("repeats", [])
        for key, val in form.items():
            piece["form"].setdefault(key, val)
    if repeats:
        piece["form"]["repeats"] = _join_repeats(repeats)
    if piece["measures"] and "time" not in piece["measures"][0]:
        piece["measures"][0]["time"] = "4/4"
    return piece


def drop_part_names(score) -> None:
    """homr podpisuje partie „Piano” albo „Voice” na podstawie klamry, nie nut – chór w układzie SA+TB bywa
    „Piano”. Takie nazwy nie mogą decydować o roli pięciolinii."""
    for p in score.parts:
        p.partName = ""
        p.partAbbreviation = ""


def _parse_homr(mx: Path, image: Path, page: int, warnings: list[str]):
    """Odczyt homr + to, co wiadomo o tym silniku: nazwy partii, wymyślone znaki chromatyczne, położenie taktów, niepewność."""
    from music21 import converter
    changes: list[dict] = []
    try:
        text, changes = drop_invented(mx, image)
    except Exception as exc:  # noqa: BLE001 – sprawdzenie znaków to dodatek
        warnings.append(f"Strona {page}: nie udało się sprawdzić znaków chromatycznych na zdjęciu ({exc}).")
    sc = converter.parseData(text, format="musicxml") if changes else converter.parse(str(mx))
    drop_part_names(sc)
    tag_positions(sc, mx)
    try:
        tag_doubts(sc, mx)
    except Exception:  # noqa: BLE001 – opis wahań to dodatek, bez niego odczyt działa jak dawniej
        log.warning("Opis wahań czytnika, strona %s", page, exc_info=True)
    flag_score(sc, changes)
    return sc


def run_omr(sources: list[Path], work: Path, voice: str = "A", engine: str | None = None, title: str = "",
            device: str = "auto", use_preprocess: bool = True,
            progress: Callable[[int, str], None] | None = None,
            cancelled: Callable[[], bool] | None = None,
            pages: list[PageInfo] | None = None, reuse: bool = False,
            double_check: bool = False, second_look: bool = True, resume: bool = False) -> OMRRun:
    """second_look: stronę, na której wiele taktów się nie zgadza, przeczytaj jeszcze raz z nieobrobionego zdjęcia.
    double_check: czytaj tak wszystkie strony i oznacz różnice.
    reuse=True: jeśli odczyt strony tym silnikiem już istnieje w work/omr/<silnik>, nie powtarzaj OMR
    (np. zmiana głosu w gotowym projekcie).
    resume=True: odczyt został przerwany w połowie. Strony już przeczytane zostają, reszta idzie jak w zwykłym odczycie."""
    from music21 import converter

    from ..core.extract_voice import VoiceNotFound, detect_layout, score_lines, tag_slurs
    from .base import OMRResult
    t0 = time.time()
    eng = pick_engine(engine)
    pages = pages or prepare_images(sources, work / "obrazy", use_preprocess, progress)
    parts, warnings = [], []
    voice_missing: list[str] = []
    lines: list[dict] = []
    broken = False                              # czytnik w ogóle się nie uruchomił (to nie wina zdjęcia)
    last_time: str | None = None                # metrum obowiązujące na końcu poprzedniej strony
    for k, pg in enumerate(pages):
        if progress:
            progress(int(10 + 80 * k / max(1, len(pages))), f"Rozpoznawanie nut: strona {k + 1} z {len(pages)} ({eng.name})…")
        out_dir = work / "omr" / eng.name
        wide = spread_file(pg.image)
        if wide.exists():
            if reuse:
                pg.image = wide              # ta strona została odczytana z rozsuniętymi rzędami
            else:
                wide.unlink()
        old = _already_read(out_dir, pg.image, eng.name) if reuse or resume else []
        if old:
            res = OMRResult(engine=eng.name, ok=True, musicxml=old)
        else:
            res = eng.recognize(pg.image, out_dir, device, cancelled)
        if res.ok and eng.name == "homr" and not (old and reuse) and not (cancelled and cancelled()):
            res = _fix_merged_rows(eng, pg, res, out_dir, device, cancelled, k + 1, warnings)
        pg.seconds, pg.musicxml = res.seconds, res.musicxml
        broken = broken or res.broken
        if not res.ok:
            pg.error = res.error
            warnings.append(f"Strona {k + 1}: {res.error}")
            continue
        # Audiveris potrafi podzielić stronę na kilka „części” (movements) – scal je po kolei
        page_parts, page_lines = [], []
        for mx in res.musicxml:
            try:
                if eng.name == "homr":
                    sc = _parse_homr(mx, pg.image, k + 1, warnings)
                else:
                    sc = converter.parse(str(mx))
                tag_slurs(sc)                   # przed kopiowaniem taktów w regroup
                rr = regroup_score(sc, voice)   # pięciolinie niepołączone w systemy → partie
                if drop_stray_time(rr.score, last_time):
                    warnings.append(f"Strona {k + 1}: pominięto nową zmianę metrum na początku strony, bo nuty do niej "
                                    f"nie pasują (zostało {last_time}).")
                last_time = next((t.ratioString for t in reversed(list(rr.score.parts[0].recurse().getElementsByClass(
                    "TimeSignature")))), last_time)
                fix_score(rr.score, merge=not rr.changed)
                layout = detect_layout(rr.score)
                found = score_lines(rr.score, voice, layout=layout)
                off = sum(len(x["measures"]) for x in page_parts)
                n_meas = max((len(x["measures"]) for x in found), default=0)
                page_lines += [{**x, "page": k + 1, "start": off} for x in found]
                try:
                    p, w = score_to_piece(rr.score, voice, str(pg.source), layout=layout)
                except VoiceNotFound:
                    if not found:
                        raise
                    # nie wiadomo, która linia to ten głos – weź pierwszą i poproś o wskazanie właściwej
                    p, w = _first_line_piece(found[0], voice, n_meas)
                fixed = count_changed(p)
                if fixed:
                    warnings.append(f"Strona {k + 1}: w {fixed} taktach poprawiono wartość nuty według metrum – "
                                    "takty oznaczone do sprawdzenia.")
                for a, b, txt in rr.uncertain:
                    for mi in range(a, min(b, len(p["measures"]) - 1) + 1):
                        _flag(p["measures"][mi], txt)
                if eng.name == "homr" and p["measures"]:
                    if len(res.musicxml) == 1:
                        try:
                            save_boxes(rr.score, pg.image)
                        except Exception:  # noqa: BLE001 – bez tego podgląd pokaże ramki przybliżone
                            log.warning("Ramki taktów strony %s", k + 1, exc_info=True)
                    try:
                        refine_form(p, rr.score, pg.image)
                    except Exception as exc:  # noqa: BLE001 – powtórki to dodatek, nuty są ważniejsze
                        warnings.append(f"Strona {k + 1}: nie udało się poszukać powtórek na zdjęciu ({exc}).")
                page_parts.append(p)
                warnings += [f"Strona {k + 1}: {x}" for x in rr.warnings + w if not x.startswith("Układ")]
            except VoiceNotFound as exc:
                pg.error = str(exc)
                voice_missing.append(f"strona {k + 1}: {exc}")
                warnings.append(f"Strona {k + 1}: {pg.error}")
            except Exception as exc:
                pg.error = f"nie udało się wyodrębnić głosu ({mx.name}): {exc}"
                warnings.append(f"Strona {k + 1}: {pg.error}")
        if page_parts:
            p = page_parts[0] if len(page_parts) == 1 else merge_pieces(page_parts, "", voice)
            p["page_no"] = k + 1
            parts.append(p)
            base = sum(x.measures for x in pages[:k])
            lines += [{**x, "start": x["start"] + base} for x in page_lines]
            pg.measures = len(p["measures"])
    if not parts and voice_missing:
        raise RuntimeError("Nuty zostały odczytane, ale program nie rozpoznał, która linia to wybrany głos ("
                           + "; ".join(voice_missing) + ").")
    if not parts and broken:
        raise RuntimeError("Dodatek do czytania zdjęć nie uruchomił się. To nie wina zdjęcia. Otwórz „Ustawienia”, "
                           "„Czytanie zdjęć” i pobierz dodatek jeszcze raz.")
    if not parts:
        raise RuntimeError("Program nie odczytał żadnej strony. Zrób wyraźniejsze zdjęcie albo użyj "
                           "„Odczytu przez asystenta AI”.")
    title = title or Path(sources[0]).stem.replace("_", " ")
    piece = merge_pieces(parts, title, voice)
    start = 0
    for pg in pages:
        if pg.measures:
            pg.measure_range = (start, start + pg.measures - 1)
            start += pg.measures
    warnings += check_open_repeats(piece)
    piece["omr"] = {"engine": eng.name, "pages": [str(p.image) for p in pages]}
    fixed = autocorrect_octaves(piece, voice, _unison_measures(lines, voice))
    if fixed:
        warnings.append(f"Poprawiono oktawę w {len(fixed)} taktach (prawdopodobnie źle odczytany klucz).")
    warnings += validate_piece(piece, voice, reset=False)
    if second_look and use_preprocess and eng.name == "homr" and not (cancelled and cancelled()):
        _second_look(eng, sources, pages, work, piece, voice, title, device, progress, cancelled, reuse, double_check,
                     warnings, resume)
    flag_doubts(piece)
    if progress:
        progress(100, "Odczyt zakończony")
    return OMRRun(piece, pages, eng.name, warnings, summary(piece), time.time() - t0, lines)


def _already_read(out_dir: Path, image: Path, engine: str) -> list[Path]:
    """Zapisany wynik czytnika dla tego obrazu (Audiveris potrafi zapisać jedną stronę w kilku plikach)."""
    main = f"{Path(image).stem}.{engine}"
    found = [p for p in sorted(out_dir.glob(f"{main}*.*")) if p.suffix.lower() in (".mxl", ".musicxml", ".xml")]
    return found if any(p.stem == main for p in found) else []        # bez pliku głównego zapis został przerwany


def _hard_pages(pages: list[PageInfo], piece: dict) -> list[int]:
    """Strony, na których co najmniej trzy takty i co najmniej 12% taktów na pewno odczytano źle."""
    out = []
    for k, pg in enumerate(pages):
        if pg.measures and pg.measure_range:
            a, b = pg.measure_range
            bad = sum(is_broken(m) for m in piece["measures"][a:b + 1])
            if bad >= 3 and bad >= 0.12 * pg.measures:
                out.append(k)
    return out


def _second_look(eng, sources, pages: list[PageInfo], work: Path, piece: dict, voice: str, title: str, device: str,
                 progress, cancelled, reuse: bool, everything: bool, warnings: list[str], resume: bool = False) -> None:
    """Drugi odczyt z nieobrobionych zdjęć. Takt, który w pierwszym odczycie się nie zgadza, a w drugim jest poprawny,
    zostaje wzięty z drugiego (z flagą). Przy dokładnym sprawdzaniu (everything) oznacza też wszystkie różnice."""
    from ..core.compare import compare_pieces
    from ..core.model import iter_measures
    hard = [k for k, pg in enumerate(pages) if pg.measures] if everything else _hard_pages(pages, piece)
    out = work / "drugi_odczyt"
    if reuse and not everything:                # zmiana głosu w gotowym projekcie: tylko to, co już przeczytano
        hard = [k for k in hard if list((out / "omr" / eng.name).glob(f"strona_{k + 1:02d}.{eng.name}*.*"))]
    if not hard:
        return
    try:
        raw = prepare_images(sources, work / "obrazy_surowe", False)
        if len(raw) != len(pages):
            return
        times = [mc.time for mc in iter_measures(piece)]
        taken = differ = 0
        for n, k in enumerate(hard):
            if cancelled and cancelled():
                break
            if progress:
                progress(92 + 7 * n // len(hard), f"Trudna strona {k + 1}: czytam ją drugi raz…" if not everything else
                         "Dokładne sprawdzanie: drugi odczyt z nieobrobionych zdjęć…")
            try:
                second = run_omr(sources, out, voice, eng.name, title, device, True, None, cancelled, pages=[raw[k]],
                                 reuse=reuse, second_look=False, resume=resume).piece
            except Exception as exc:  # noqa: BLE001 – drugi odczyt jest tylko pomocniczy
                log.warning("Drugi odczyt strony %s: %s", k + 1, exc)
                if everything:
                    warnings.append(f"Strona {k + 1}: nie udało się przeczytać jej drugi raz do porównania.")
                continue
            a, b = pages[k].measure_range
            part = {**piece, "measures": piece["measures"][a:b + 1]}
            had = "time" in part["measures"][0]
            part["measures"][0].setdefault("time", times[a])
            al = compare_pieces(part, second)["alignment"]
            taken += adopt_clean(part, second, al)
            if everything:
                differ += flag_disagreements(part, second, al)
            if not had:
                part["measures"][0].pop("time")
        if taken:
            warnings.append(f"Drugi odczyt trudnych stron: {taken} taktów poprawiono – są oznaczone do sprawdzenia.")
        if differ:
            warnings.append(f"Dokładne sprawdzanie: {differ} taktów różni się między dwoma odczytami – oznaczone.")
    except Exception as exc:  # noqa: BLE001 – drugi odczyt jest tylko pomocniczy
        log.warning("Drugi odczyt", exc_info=True)
        if everything:
            warnings.append(f"Dokładne sprawdzanie nie powiodło się: {exc}")


def _fix_merged_rows(eng, pg: PageInfo, res, out_dir: Path, device: str, cancelled, page: int, warnings: list[str]):
    """Gęsto drukowana strona: silnik potrafi skleić dwa rzędy w jeden i zgubić takty bez śladu. Wtedy drugi odczyt
    z rozsuniętymi rzędami, a gdy i to nie pomoże – wyraźne ostrzeżenie."""
    try:
        if not read_merged(res.musicxml[0], pg.image):
            return res
        wide = spread_file(pg.image)
        if spread_rows(pg.image, wide):
            second = eng.recognize(wide, out_dir, device, cancelled)
            if second.ok and not read_merged(second.musicxml[0], wide):
                second.seconds += res.seconds
                pg.image = wide
                return second
            wide.unlink(missing_ok=True)
    except Exception:  # noqa: BLE001 – to tylko dodatkowa kontrola pierwszego odczytu
        log.warning("Kontrola rzędów, strona %s", page, exc_info=True)
        return res
    warnings.append(f"Strona {page}: może brakować taktów, bo rzędy nut leżą bardzo blisko siebie – porównaj ze zdjęciem.")
    return res


def _unison_measures(lines: list[dict], voice: str) -> set[int]:
    """Takty, w których oba głosy jednej pięciolinii śpiewają to samo (sopran nisko razem z altem to nie błąd klucza)."""
    from ..core.model import VOICES, parse_events
    out: set[int] = set()
    mine = [x for x in lines if x.get("role") == VOICES.get(voice)]
    for a in mine:
        for b in lines:
            if (a["page"], a["start"], a["staff"]) != (b["page"], b["start"], b["staff"]) or \
                    {a["position"], b["position"]} != {"upper", "lower"}:
                continue
            for k, (x, y) in enumerate(zip(a["measures"], b["measures"])):
                px, py = ([e.midis for e in parse_events(m["events"])] for m in (x, y))
                if px == py and any(px):
                    out.add(a["start"] + k)
    return out


def _first_line_piece(line: dict, voice: str, n: int) -> tuple[dict, list[str]]:
    from ..core.model import VOICE_NAMES_PL
    txt = f"Odczyt: nie rozpoznano, która linia to {VOICE_NAMES_PL.get(voice, voice).lower()} – wskaż ją w „Głos, klucz i słowa”"
    ms = [{"n": k + 1, **m, "flags": [txt], "confidence": "low"} for k, m in enumerate(line["measures"][:n])]
    return {"title": "", "voice": voice, "pages": 1, "form": {}, "measures": ms, "clef": line["clef"]}, [txt[8:]]
