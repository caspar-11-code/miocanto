"""Znaki chromatyczne „wymyślone” przez silnik OMR.

homr czasem dopisuje krzyżyk, bemol albo kasownik, którego na kartce nie ma (np. przenosi znak z poprzedniego taktu).
Prawdziwy znak ma zawsze krótką pionową kreskę tuż przed nutą. Gdy na zdjęciu jej nie widać, wymyślony krzyżyk albo
bemol znika (nuta wraca do wysokości z tonacji i wcześniejszych znaków w takcie), a takt dostaje flagę do sprawdzenia.
Kasownik jest tylko oznaczany: bez niego wróciłby znak z tonacji, a tonację silnik też czasem czyta błędnie."""
from __future__ import annotations

import re
from pathlib import Path

import cv2
import numpy as np

from .preprocess import binarize, imread
from .repeats import _shift
from .rhythm_fix import add_note
from .staves import Staff, analyze_page

STEPS = "CDEFGAB"
SHARPS, FLATS = "FCGDAEB", "BEADGCF"
TOP_LINE = {"G": 5 * 7 + 3, "F": 3 * 7 + 5}          # górna linia: klucz wiolinowy f'' (F5), basowy a (A3)
NAMES = {"sharp": "krzyżyk", "flat": "bemol", "natural": "kasownik"}


def _strokes(inv: np.ndarray, x0: float, x1: float, y: float, sp: float, shortest: float, longest: float,
             off: float) -> bool:
    a, b, c, d = int(x0), int(x1), int(y - 2.6 * sp), int(y + 2.6 * sp)
    if a < 0 or c < 0 or b > inv.shape[1] or d > inv.shape[0] or b - a < 3:
        return True                                     # poza obrazem – nie ma czego sprawdzać
    v = cv2.morphologyEx(inv[c:d, a:b], cv2.MORPH_OPEN, np.ones((max(3, int(1.05 * sp)), 1), np.uint8))
    n, _lab, stat, cen = cv2.connectedComponentsWithStats(v)
    return any(shortest * sp <= stat[i][3] < longest * sp and abs(cen[i][1] + c - y) < off * sp for i in range(1, n))


def _head(inv: np.ndarray, x: float, y: float, sp: float, filled: bool) -> bool:
    """Czy w tym miejscu jest główka właściwego rodzaju (pełna albo pusta). Położenia z homr bywają o kilka nut obok."""
    c, d = int(y - 0.4 * sp), int(y + 0.4 * sp) + 1
    if c < 0 or d > inv.shape[0]:
        return False
    best = 0.0
    for hx in np.arange(x - 0.5 * sp, x + 1.9 * sp, 0.2 * sp):
        a, b = int(hx - 0.5 * sp), int(hx + 0.5 * sp) + 1
        if a >= 0 and b <= inv.shape[1]:
            best = max(best, float((inv[c:d, a:b] > 0).mean()))
    return best > 0.8 if filled else 0.35 < best <= 0.8


def sign_visible(inv: np.ndarray, st: Staff, x: float, step: str, octave: int, clef: str,
                 filled: bool = True) -> bool:
    """Czy przed nutą widać znak. `x` z homr wskazuje zwykle główkę, a czasem sam znak – sprawdzane są oba miejsca."""
    sp = st.space
    pos = (TOP_LINE.get(clef, TOP_LINE["G"]) - (octave * 7 + STEPS.index(step))) / 2
    y = st.y_at(st.top, x) + _shift(inv, st, x) + pos * sp
    if not _head(inv, x, y, sp, filled):
        return True                                     # nie wiadomo, gdzie jest ta nuta – nie podważaj odczytu
    return (_strokes(inv, x - 3.0 * sp, x - 0.55 * sp, y, sp, 1.0, 3.6, 1.3)
            or _strokes(inv, x - 0.7 * sp, x + 1.0 * sp, y, sp, 2.3, 3.1, 1.2))      # główka jest krótsza, laska ma środek dalej


def _tag(xml: str, name: str, default: str = "") -> str:
    m = re.search(rf"<{name}\b[^>]*>\s*([^<]*?)\s*</{name}>", xml)
    return m.group(1) if m else default


def drop_invented(musicxml: str | Path, image: str | Path | np.ndarray) -> tuple[str, list[dict]]:
    """(MusicXML bez wymyślonych znaków, lista zmian: część, takt, pięciolinia, nuta, znak)."""
    text = Path(musicxml).read_text(encoding="utf-8", errors="replace")
    if "<accidental" not in text or "imgpos:" not in text:
        return text, []
    gray = image if isinstance(image, np.ndarray) else imread(image, cv2.IMREAD_GRAYSCALE)
    staves = [st for s in analyze_page(gray) for st in s.staves] if gray is not None else []
    if not staves:
        return text, []
    inv = 255 - binarize(gray, staves[0].space)
    changes: list[dict] = []

    def fix_part(pi: int, part: str) -> str:
        clefs: dict[str, str] = {}
        fifths = 0
        out = re.split(r"(?=<measure\b)", part)
        for mi, m in enumerate(out[1:]):
            for c in re.findall(r"<clef\b.*?</clef>", m, re.S):
                no = re.search(r'number="(\d+)"', c)
                clefs[no.group(1) if no else "1"] = _tag(c, "sign", "G")
            if _tag(m, "fifths"):
                fifths = int(_tag(m, "fifths"))
            seen: dict[tuple, int] = {}                  # znaki widoczne wcześniej w takcie
            gone: set[tuple] = set()

            def fix_note(mo: re.Match) -> str:
                n = mo.group(0)
                step, octave = _tag(n, "step"), _tag(n, "octave")
                if not step or not octave:
                    return n
                staff, sign = _tag(n, "staff", "1"), _tag(n, "accidental")
                key = (staff, step, octave)
                alter = int(float(_tag(n, "alter", "0")))
                base = 1 if step in SHARPS[:max(0, fifths)] else -1 if step in FLATS[:max(0, -fifths)] else 0
                p = re.search(r"imgpos:\s*(-?\d+),\s*(-?\d+)", n)
                if sign and p:
                    x, y = int(p.group(1)), int(p.group(2))
                    st = min(staves, key=lambda s: abs(s.y_at((s.top + s.bottom) / 2, x) - y))
                    if not sign_visible(inv, st, x, step, int(octave), clefs.get(staff, "G"),
                                        _tag(n, "type") not in ("half", "whole")):
                        want = alter if sign == "natural" else seen.get(key, base)
                        if want == alter == seen.get(key, base):
                            return n                     # zbędny znak niczego nie zmienia
                        if sign != "natural":
                            gone.add(key)
                        else:
                            seen[key] = alter
                        changes.append({"part": pi, "measure": mi, "staff": staff, "step": step, "octave": int(octave),
                                        "sign": sign, "changed": want != alter})
                        if want == alter:
                            return n
                        n = re.sub(r"\s*<accidental\b[^>]*>[^<]*</accidental>", "", n)
                        return _set_alter(n, want)
                if sign:
                    seen[key] = alter
                    gone.discard(key)
                elif key in gone and alter != seen.get(key, base):
                    return _set_alter(n, seen.get(key, base))    # znak „działał” dalej w takcie
                return n

            out[mi + 1] = re.sub(r"<note\b.*?</note>", fix_note, m, flags=re.S)
        return "".join(out)

    parts = re.split(r"(?=<part id=)", text)
    return "".join([parts[0]] + [fix_part(i, p) for i, p in enumerate(parts[1:])]), changes


def _set_alter(note: str, alter: int) -> str:
    note = re.sub(r"\s*<alter>[^<]*</alter>", "", note)
    return note if not alter else re.sub(r"(</step>)", rf"\1<alter>{alter}</alter>", note, count=1)


def parts_by_xml(score) -> dict[int, list]:
    """Numer części w MusicXML → pięciolinie w music21. Jedna partia na dwóch pięcioliniach to w music21 dwie „PartStaff”
    o identyfikatorach P1-Staff1, P1-Staff2."""
    out: dict[int, list] = {}
    order: list[str] = []
    for p in score.parts:
        root = re.sub(r"-Staff\d+$", "", str(p.id))
        if root not in order:
            order.append(root)
        out.setdefault(order.index(root), []).append(p)
    return out


def flag_score(score, changes: list[dict]) -> int:
    """Oznacz takty (przed regroup), w których usunięto znak – flaga trafia do głosu przez editorial.altxFix."""
    from music21 import stream
    by_part = parts_by_xml(score)
    n = 0
    for c in changes:
        group = by_part.get(c["part"]) or []
        i = int(c["staff"]) - 1 if len(group) > 1 else 0
        if i >= len(group):
            continue
        ms = list(group[i].getElementsByClass(stream.Measure))
        if c["measure"] < len(ms):
            m = ms[c["measure"]]
            note = f"Odczyt: {NAMES.get(c['sign'], 'znak')} przy {c['step'].lower()} niewidoczny na zdjęciu"
            tail = " – odczytano bez niego, sprawdź" if c["changed"] else " – sprawdź wysokość nuty"
            add_note(m, note + tail)
            n += 1
    return n
