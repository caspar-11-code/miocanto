"""Kartoteka sprawdzonych stron: co odczytał program i co zatwierdził człowiek.

Ma służyć za uczciwy egzamin: nową wersję programu można puścić na tych samych zdjęciach i policzyć, ile taktów czyta dobrze
(`scripts/egzamin.py`). Nic tu nie zmienia odczytu, nic nie wychodzi z komputera. Zapis leży w folderze utworu
(`projekt/sprawdzone_<głos>.json`), więc usunięty utwór znika razem z nim. Zdjęć nie trzeba kopiować: są w `projekt/wejscie`.

Strona może być:
- „cała”: człowiek zatwierdził albo poprawił każdy jej takt,
- „użyta”: rozstrzygnął wszystkie oznaczenia i zrobił z niej nagranie. Reszty taktów nikt nie potwierdził, więc to słabszy dowód."""
from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

from ..appinfo import VERSION
from .model import load_piece
from .safe_file import read_json, write_json

log = logging.getLogger("altextractor")
WHOLE, USED = "cała", "użyta"
RANK = {WHOLE: 2, USED: 1}


def record_path(work: Path, voice: str) -> Path:
    return work / f"sprawdzone_{voice}.json"


def pages_of(piece: dict) -> list[int]:
    """Numer strony każdego taktu. Takt dopisany przez człowieka należy do tej strony co poprzedni."""
    out, last = [], 1
    for m in piece["measures"]:
        last = m.get("page") or last
        out.append(last)
    return out


def grade_pages(piece: dict, recorded: bool) -> dict[str, str]:
    by_page: dict[int, list[dict]] = {}
    for p, m in zip(pages_of(piece), piece["measures"]):
        by_page.setdefault(p, []).append(m)
    out = {}
    for p, ms in by_page.items():
        if all(m.get("checked") for m in ms):
            out[str(p)] = WHOLE
        elif recorded and all(m.get("checked") or not m.get("flags") for m in ms):
            out[str(p)] = USED
    return out


def keep_verified(proj) -> bool:
    """Odłóż sprawdzone strony utworu, tak jak są zapisane na dysku. Słabszy zapis nie zastępuje lepszego."""
    try:
        if proj.kind != "images" or not proj.has_piece() or not proj.omr_piece_path.exists():
            return False
        piece = proj.load_piece()
        pages = grade_pages(piece, proj.status == "wygenerowany")
        if not pages:
            return False
        read, dst = load_piece(proj.omr_piece_path), record_path(proj.work, piece.get("voice") or proj.voice)
        try:
            old = read_json(dst)
        except (OSError, ValueError):
            old = None
        if old and old["read"] != read and _value(old["pages"]) > _value(pages):
            return False                    # po ponownym odczycie sprawdzono na razie mniej niż poprzednio
        if old and old["read"] == read and old["approved"] == piece and old["pages"] == pages:
            return True
        write_json(dst, {"date": date.today().isoformat(), "program": VERSION, "engine": proj.engine, "title": proj.title,
                         "voice": piece.get("voice") or proj.voice, "sources": list(proj.sources), "pages": pages,
                         "read": read, "approved": piece}, indent=None)
        return True
    except Exception:  # noqa: BLE001 – kartoteka to dodatek, nie może przeszkodzić w pracy
        log.warning("Nie udało się odłożyć sprawdzonych stron: %s", proj.dir, exc_info=True)
        return False


def _value(pages: dict[str, str]) -> int:
    return sum(RANK.get(g, 0) for g in pages.values())


def records(folders: list[str | Path] | None = None) -> list[tuple[Path, dict]]:
    """Kartoteka z podanych utworów albo ze wszystkich, które program zna: (folder utworu, zapis)."""
    from .project import SUBDIR, history_load
    out = []
    for folder in map(Path, folders if folders is not None else [h["folder"] for h in history_load()]):
        for v in "SATB":
            f = record_path(folder / SUBDIR, v)
            try:
                if f.exists():
                    out.append((folder, read_json(f)))
            except (OSError, ValueError):
                log.warning("Uszkodzony zapis %s", f, exc_info=True)
    return out


def verified_pages() -> int:
    """Ile stron czeka w kartotece – do ustawień. Ta sama strona w dwóch głosach to dwa sprawdzenia."""
    return sum(len(r.get("pages") or {}) for _f, r in records())


def score_reading(approved: dict, pages: dict[str, str], read: dict) -> list[dict]:
    """Porównanie odczytu z tym, co zatwierdził człowiek, takt po takcie i tylko na sprawdzonych stronach."""
    from .compare import compare_pieces
    where, out = pages_of(approved), []
    for row in compare_pieces(approved, read)["rows"]:
        grade = pages.get(str(where[row["ref"]]))
        if grade:
            j = row["test"]
            out.append({"measure": row["ref"], "ok": bool(row["ok"]), "lost": j is None,
                        "warned": j is not None and bool(read["measures"][j].get("flags")),
                        "sure": bool(approved["measures"][row["ref"]].get("checked"))})
    return out
