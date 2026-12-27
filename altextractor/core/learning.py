"""Uczenie się na poprawkach użytkownika. Wszystko dzieje się na tym komputerze, a źródłem są zapisane utwory:
`piece_odczyt.json` (co odczytał program) i `piece.json` (co zatwierdził człowiek). Nie ma osobnej bazy: usunięty utwór
przestaje być brany pod uwagę.

To NIE jest trenowanie sieci, która czyta nuty (homr się nie zmienia). Program korzysta z poprawek na dwa sposoby:
1. `recall` – ten sam utwór czytany drugi raz (lepsze zdjęcie, zgubiony folder): poprawione i zatwierdzone takty wracają;
2. `similar`/`fix_like` – takt odczytany tak samo jak właśnie poprawiony zostaje oznaczony i można go poprawić tak samo.
Każda taka zmiana jest oznaczona do sprawdzenia. Liczą się tylko takty zatwierdzone przez człowieka (`checked`)."""
from __future__ import annotations

import copy
import logging
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .compare import _sig_eq, align, measure_sig
from .edit import EditError, _VerseGuard, measure_sum_ok
from .model import ev_to_token, iter_measures, key_fifths, load_piece, measure_label, parse_events, save_piece
from .validate import _flag, validate_piece

log = logging.getLogger("altextractor")
MIN_SAME, SHARE = 5, 0.35       # tyle taktów (i jaka ich część) musi się zgadzać, żeby uznać dwa odczyty za ten sam utwór
REACH = 3                       # wstawiany takt leży najwyżej tyle taktów od miejsca, w którym oba odczyty się zgadzają


@dataclass
class Lesson:
    title: str
    folder: str
    voice: str
    piece: dict                  # wersja zatwierdzona przez użytkownika
    sigs: list[tuple]
    keys: list[tuple]            # (metrum, znaki przykluczowe) każdego taktu


_cache: dict[str, tuple[int, Lesson | None]] = {}


def _context(piece: dict) -> tuple[list[tuple], list[tuple]]:
    ms = list(iter_measures(piece))
    return [measure_sig(m) for m in ms], [(m.time, key_fifths(m.key)) for m in ms]


def _telling(sig: tuple) -> bool:
    """Takt, po którym można rozpoznać utwór: co najmniej dwie nuty (same pauzy są wszędzie takie same)."""
    return sum(1 for p, _d in sig if p) >= 2


def _confirmed(meas: dict) -> bool:
    return bool(meas.get("checked"))


def _count(piece: dict) -> int:
    return sum(1 for m in piece["measures"] if _confirmed(m))


def _kept(work: Path, voice: str) -> Path:
    return work / f"poprawki_{voice}.json"


def keep_corrections(work: Path) -> None:
    """Ponowny odczyt w tym samym utworze zastępuje piece.json. Zatwierdzone takty zostają obok, w poprawkach głosu."""
    try:
        old = load_piece(work / "piece.json")
        dst = _kept(work, old.get("voice", ""))
        if _count(old) and (not dst.exists() or _count(old) >= _count(load_piece(dst))):
            save_piece(old, dst)
    except FileNotFoundError:
        pass
    except Exception:  # noqa: BLE001 – poprawki to pomoc, nie mogą zatrzymać odczytu
        log.warning("Nie udało się zachować poprawek w %s", work, exc_info=True)


def load_lessons(voice: str, extra: list[str | Path] = ()) -> list[Lesson]:
    """Utwory z tym samym głosem, w których użytkownik zatwierdził choć jeden takt."""
    from .project import SUBDIR, history_load
    out, seen = [], set()
    for folder in [*map(str, extra), *(h["folder"] for h in history_load())]:
        if folder in seen:
            continue
        seen.add(folder)
        for f in (Path(folder) / SUBDIR / "piece.json", _kept(Path(folder) / SUBDIR, voice)):
            try:
                stamp = f.stat().st_mtime_ns
                if _cache.get(str(f), (None,))[0] != stamp:
                    piece = load_piece(f)
                    lesson = None
                    if _count(piece):
                        lesson = Lesson(str(piece.get("title") or Path(folder).name), folder, piece.get("voice", ""),
                                        piece, *_context(piece))
                    _cache[str(f)] = (stamp, lesson)
                if _cache[str(f)][1] and _cache[str(f)][1].voice == voice:
                    out.append(_cache[str(f)][1])
            except OSError:
                continue
            except Exception:  # noqa: BLE001 – uszkodzony stary projekt nie może przeszkodzić w nowym odczycie
                log.warning("Nie da się skorzystać z poprawek w %s", f, exc_info=True)
    return out


# ---------------------------------------------------------------- 1. ten sam utwór drugi raz
def recall(piece: dict, lessons: list[Lesson]) -> tuple[int, str]:
    """Wstaw zatwierdzone takty z wcześniejszego odczytu tego samego utworu. Zwraca (liczba taktów, tytuł)."""
    new, ctx = _context(piece)
    have = Counter(s for s in new if _telling(s))
    best: tuple | None = None
    for les in lessons:
        old = Counter(s for s in les.sigs if _telling(s))
        common, base = sum((have & old).values()), min(sum(have.values()), sum(old.values()))
        if common < MIN_SAME or common < SHARE * base:
            continue
        pairs = align(les.sigs, new)
        same = {j: i for j, i in pairs if i is not None and _sig_eq(les.sigs[j], new[i])}
        score = sum(1 for j in same if _telling(les.sigs[j]))
        if score >= max(MIN_SAME, SHARE * base) and (best is None or score > best[0]):
            best = (score, les, pairs, same)
    if best is None:
        return 0, ""
    _score, les, pairs, same = best
    done = 0
    with _VerseGuard(piece):
        for j, i in pairs:
            src = les.piece["measures"][j]
            if i is None or j in same or not _confirmed(src) or les.keys[j] != ctx[i]:
                continue
            near = [d for d in range(-REACH, REACH + 1) if d and same.get(j + d) == i + d]
            if not near:                     # bez zgodnych sąsiadów nie wiadomo, czy to na pewno ten sam takt
                continue
            _put(piece["measures"][i], src["events"])
            _flag(piece["measures"][i], f"Odczyt: wstawiono Twoją poprawkę z utworu „{les.title}” – sprawdź", "medium")
            done += 1
    return done, les.title


def _put(meas: dict, events: list[dict], old_flags: bool = False) -> None:
    """Nuty z innego taktu; słowa zostają te, które już były, o ile pasuje liczba nut."""
    syl = [e.get("syl") for e in meas.get("events", [])]
    meas["events"] = [{k: v for k, v in copy.deepcopy(e).items() if k != "syl"} for e in events]
    if len(syl) == len(events):
        for e, s in zip(meas["events"], syl):
            if s and not parse_events([e])[0].is_rest:
                e["syl"] = s
    if not old_flags:
        meas["flags"], meas["confidence"] = [], "high"


# ---------------------------------------------------------------- 2. ta sama pomyłka w innym takcie
def similar(original: dict, piece: dict, mi: int) -> list[int]:
    """Takty jeszcze niesprawdzone, które program odczytał tak samo jak poprawiony takt `mi`, albo w tym samym rytmie,
    jeśli poprawka dotyczyła tylko rytmu."""
    a, b = original["measures"], piece["measures"]
    if len(a) != len(b) or not 0 <= mi < len(b) or not _confirmed(b[mi]) or b[mi].get("from_line"):
        return []
    (read, rk), (now, nk) = _context(original), _context(piece)
    if read[mi] == now[mi] or rk[mi] != nk[mi] or not _telling(read[mi]) or not measure_sum_ok(piece, mi):
        return []
    rhythm = lambda s: [(bool(p), d) for p, d in s]
    pitches = lambda s: [p for p, _d in s if p]
    only_rhythm = rhythm(read[mi]) != rhythm(now[mi]) and pitches(read[mi]) == pitches(now[mi])
    out = []
    for k in range(len(b)):
        if k == mi or b[k].get("checked") or read[k] != now[k] or rk[k] != nk[k] or rk[k] != rk[mi]:
            continue
        if read[k] == read[mi] or (only_rhythm and rhythm(read[k]) == rhythm(read[mi])
                                   and _fixed_rhythm(b[k], b[mi]) is not None):
            out.append(k)
    return out


def _fixed_rhythm(meas: dict, pattern: dict) -> list[dict] | None:
    """Nuty taktu `meas` w rytmie taktu `pattern` (kolejność nut bez zmian); None, gdy liczba nut się nie zgadza."""
    notes = [e for e in parse_events(meas["events"]) if not e.is_rest]
    evs = parse_events(pattern["events"])
    if len(notes) != sum(1 for e in evs if not e.is_rest):
        return None
    out, it = [], iter(notes)
    for ev, src in zip(evs, pattern["events"]):
        if ev.is_rest:
            out.append(copy.deepcopy(src))
            continue
        ev.pitches = list(next(it).pitches)
        e = {k: v for k, v in copy.deepcopy(src).items() if k != "syl"}
        e["lily"] = ev_to_token(ev, with_fermata="\\fermata" in src["lily"])
        out.append(e)
    return out


def mark_similar(piece: dict, mi: int, ks: list[int]) -> None:
    n = measure_label(piece["measures"][mi].get("n"))
    for k in ks:
        _flag(piece["measures"][k], f"Odczyt: taki sam zapis w takcie {n} trzeba było poprawić – sprawdź", "medium")


def fix_like(piece: dict, original: dict, mi: int, ks: list[int]) -> None:
    """Popraw takty `ks` tak jak takt `mi`. Zostają oznaczone do sprawdzenia."""
    read = _context(original)[0]
    src = piece["measures"][mi]
    n = measure_label(src.get("n"))
    with _VerseGuard(piece):
        for k in ks:
            m = piece["measures"][k]
            events = src["events"] if read[k] == read[mi] else _fixed_rhythm(m, src)
            if events is None:
                raise EditError("Tych taktów nie da się poprawić tak samo.")
            _put(m, events)
            m["edited"] = True
            _flag(m, f"Odczyt: poprawiono tak jak takt {n} – sprawdź", "medium")


def learned_summary() -> tuple[int, int]:
    """(ile taktów zatwierdził człowiek, w ilu utworach) – do ustawień."""
    best: dict[tuple, int] = {}
    for v in "SATB":
        for les in load_lessons(v):
            best[les.folder, v] = max(best.get((les.folder, v), 0), _count(les.piece))
    return sum(best.values()), len({f for f, _v in best})


def after_reading(piece: dict, voice: str, lessons: list[Lesson]) -> list[str]:
    """Wywoływane po każdym odczycie zdjęć."""
    n, title = recall(piece, lessons)
    if not n:
        return []
    from .extract_voice import tidy_arcs
    tidy_arcs(piece)
    validate_piece(piece, voice, reset=True)
    return [f"Ten utwór był już poprawiany („{title}”). Program wstawił Twoje poprawki w tylu taktach: {n}. "
            "Takty są oznaczone do sprawdzenia."]
