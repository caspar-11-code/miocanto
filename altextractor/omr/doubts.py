"""Co czytnik homr sądzi o własnym odczycie. `reader/homr_reader.py` zapisuje obok MusicXML plik .json: dla każdego taktu szansę,
że jest odczytany źle, i zmiany wartości nut zrobione po to, żeby rytm zgadzał się z metrum. Tu trafia to do taktów utworu:
- zmieniony rytm → `editorial.altxRepair`, czyli zawsze ostrzeżenie w głosie, którego zmiana dotyczy;
- niepewność → `editorial.altxDoubt` → `measure["doubt"]`, a gdy program nie ma do taktu innych uwag, ostrzeżenie (`flag_doubts`).
Odczyt bez pliku .json (starszy projekt, inny czytnik) działa jak dawniej."""
from __future__ import annotations

import json
import logging
from fractions import Fraction
from pathlib import Path

from ..core.validate import DOUBT, _flag
from .accidentals import parts_by_xml
from .rhythm_fix import NAMES

log = logging.getLogger(__name__)
STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
LIFTS = {"#": 1, "##": 2, "b": -1, "bb": -2}
LIMIT = 0.5                      # od takiej szansy błędu takt jest do sprawdzenia
REPAIRED = "Odczyt: poprawiono rytm, żeby takt zgadzał się z metrum – sprawdź"


def sidecar(musicxml: str | Path) -> Path:
    return Path(musicxml).with_suffix(".json")


def _name(token: str) -> str | None:
    """note_4. → „ćwierćnuta z kropką”; None dla pauz i rzadkich wartości."""
    kind, _, value = token.partition("_")
    digits = value.rstrip(".")
    if kind != "note" or not digits.isdigit() or digits == "0":
        return None
    dots = len(value) - len(digits)
    return NAMES.get(Fraction(4, int(digits)) * (2 - Fraction(1, 2 ** dots)))


def repair_text(fixed: list) -> str:
    kinds = {tuple(x) for x in fixed}
    if len(kinds) == 1:
        old, new = map(_name, next(iter(kinds)))
        if old and new:
            return f"Odczyt: poprawiono wartość nuty ({old} → {new}), żeby takt zgadzał się z metrum – sprawdź"
    return REPAIRED


def _moved(rows: list[list]) -> list[tuple]:
    """[początek, długość, „F4”, „#”] w 1/768 całej nuty → (początek, długość w ćwierćnutach, klasa wysokości albo None)."""
    out = []
    for start, length, pitch, lift in rows:
        pc = STEPS.get(pitch[:1])
        out.append((Fraction(start, 192), Fraction(length, 192), None if pc is None else (pc + LIFTS.get(lift, 0)) % 12))
    return out


def tag_doubts(score, musicxml: str | Path) -> int:
    """Dopisz do taktów (przed regroup) to, co wie o nich czytnik. Zwraca liczbę opisanych taktów."""
    from music21 import stream
    f = sidecar(musicxml)
    if not f.exists():
        return 0
    try:
        parts = json.loads(f.read_text(encoding="utf-8"))["parts"]
    except (OSError, ValueError, KeyError, TypeError):
        log.warning("Nie da się odczytać %s", f, exc_info=True)
        return 0
    groups = parts_by_xml(score)
    pairs = []
    for k, rows in enumerate(parts):
        for p in groups.get(k, []):
            ms = list(p.getElementsByClass(stream.Measure))
            if len(ms) != len(rows):             # nie wiadomo, który takt jest który: lepiej nic nie mówić
                log.warning("%s: część %s ma %s taktów, a opis %s", f.name, k, len(ms), len(rows))
                return 0
            pairs += zip(ms, rows)
    for m, row in pairs:
        if row:
            m.editorial.altxDoubt = float(row["doubt"])
            if row["fixed"]:
                m.editorial.altxRepair = (repair_text(row["fixed"]), _moved(row["moved"]))
    return sum(bool(row) for _m, row in pairs)


def flag_doubts(piece: dict) -> int:
    """Takty, przy których czytnik się wahał, a program nie ma do nich innych uwag."""
    n = 0
    for m in piece["measures"]:
        if m.get("doubt", 0) > LIMIT and not m.get("flags") and not m.get("checked"):
            _flag(m, DOUBT, "medium")
            n += 1
    return n
