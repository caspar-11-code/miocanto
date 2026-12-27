"""Rozwinięcie formy utworu (repetycje, volty, segno, D.S./D.C. al Fine / al Coda) do kolejności wykonania.

Pole "form" w JSON (wszystkie klucze opcjonalne, numery taktów jak w "n"):
  "repeats": [[1, 8], {"start": 19, "end": 21, "times": 2}, {"start": 1, "end": 12, "endings": [[9, 10], [11, 12]]}]
      [s, e] – repetycja taktów s..e; s = null -> od początku; e = null -> brak znaku końca (ostrzeżenie)
      "endings" – volty: zakresy taktów kolejnych zakończeń (ciało repetycji kończy się przed pierwszą voltą)
  "segno": 9, "fine": 18, "coda": 30, "to_coda": 24
  "ds_al_fine_at": 27 | "dc_al_fine_at" | "ds_al_coda_at" | "dc_al_coda_at" | "ds_at" | "dc_at"
      – na końcu którego taktu stoi skok
  "repeats_on_ds": false – czy po skoku D.S./D.C. grać repetycje (domyślnie nie, zgodnie z tradycją)
Zwraca (lista indeksów taktów w kolejności wykonania, lista ostrzeżeń po polsku).
"""
from __future__ import annotations

from dataclasses import dataclass

from .model import index_by_number, measure_label


@dataclass
class _Repeat:
    start: int
    body_end: int
    endings: list[tuple[int, int]]
    times: int
    rid: int

    @property
    def last_index(self) -> int:
        return self.endings[-1][1] if self.endings else self.body_end


def _resolve(idx: dict, n, what: str, warnings: list[str]):
    if n is None:
        return None
    if n in idx:
        return idx[n]
    warnings.append(f"{what}: nie ma taktu {measure_label(n)} – pominięto.")
    return None


def _build_repeats(piece: dict, idx: dict, warnings: list[str]) -> list[_Repeat]:
    form = piece.get("form") or {}
    n_meas = len(piece["measures"])
    out = []
    for k, r in enumerate(form.get("repeats") or []):
        if isinstance(r, dict):
            s, e, endings, times = r.get("start"), r.get("end"), r.get("endings") or [], r.get("times")
        else:
            s, e, endings, times = (list(r) + [None, None])[0], (list(r) + [None, None])[1], [], None
        si = 0 if s is None else _resolve(idx, s, "Repetycja", warnings)
        if s is None and e is not None:
            warnings.append(f"Repetycja kończąca się w t. {measure_label(e)} nie ma znaku początku – "
                            f"przyjęto powtórzenie od początku utworu.")
        if si is None:
            continue
        end_ranges = []
        for rng in endings:
            a = _resolve(idx, rng[0], "Volta", warnings)
            b = _resolve(idx, rng[1] if len(rng) > 1 else rng[0], "Volta", warnings)
            if a is not None and b is not None:
                end_ranges.append((a, b))
        if e is None and not end_ranges:
            warnings.append(f"Repetycja od t. {measure_label(piece['measures'][si].get('n'))} nie ma znaku końca – "
                            f"przyjęto powtórzenie do końca utworu. Sprawdź!")
            ei = n_meas - 1
        else:
            ei = _resolve(idx, e, "Repetycja", warnings) if e is not None else end_ranges[-1][1]
            if ei is None:
                continue
        body_end = end_ranges[0][0] - 1 if end_ranges else ei
        if body_end < si:
            warnings.append(f"Repetycja {k + 1}: koniec przed początkiem – pominięto.")
            continue
        t = int(times) if times else max(2, len(end_ranges))
        out.append(_Repeat(si, body_end, end_ranges, t, k))
    return out


def expand(piece: dict, repeats_on_ds: bool | None = None) -> tuple[list[int], list[str]]:
    warnings: list[str] = []
    measures = piece["measures"]
    n_meas = len(measures)
    if n_meas == 0:
        return [], ["Utwór nie ma taktów."]
    form = piece.get("form") or {}
    idx = index_by_number(piece)
    repeats = _build_repeats(piece, idx, warnings)
    if repeats_on_ds is None:
        repeats_on_ds = bool(form.get("repeats_on_ds", False))

    segno = _resolve(idx, form.get("segno"), "Segno", warnings)
    fine = _resolve(idx, form.get("fine"), "Fine", warnings)
    coda = _resolve(idx, form.get("coda"), "Coda", warnings)
    to_coda = _resolve(idx, form.get("to_coda"), "To Coda", warnings)

    jump_kind, jump_at = None, None
    for key in ("ds_al_fine_at", "dc_al_fine_at", "ds_al_coda_at", "dc_al_coda_at", "ds_at", "dc_at"):
        if form.get(key) is not None:
            jump_kind = key
            jump_at = _resolve(idx, form[key], key.split("_")[0].upper().replace("DS", "D.S.").replace("DC", "D.C."),
                               warnings)
            break

    first_endings = {r.endings[0][0]: r for r in repeats if r.endings}

    def play(start: int, take_repeats: bool, stop_at: int | None, stop_at_fine: bool, use_coda: bool) -> list[int]:
        seq: list[int] = []
        passes: dict[int, int] = {}
        pos = start
        guard = 0
        while 0 <= pos < n_meas:
            guard += 1
            if guard > 20 * n_meas + 100:
                warnings.append("Forma utworu tworzy pętlę – przerwano rozwijanie.")
                break
            r = first_endings.get(pos)
            if r is not None:
                p = passes.get(r.rid, 1) if take_repeats else len(r.endings)
                pos = r.endings[min(p, len(r.endings)) - 1][0]
            seq.append(pos)
            if stop_at_fine and fine is not None and pos == fine:
                break
            jumped = False
            if take_repeats:
                for r in repeats:
                    p = passes.get(r.rid, 1)
                    end_here = (r.endings[min(p, len(r.endings)) - 1][1] if r.endings else r.body_end)
                    if pos == end_here and p < r.times:
                        passes[r.rid] = p + 1
                        pos = r.start
                        jumped = True
                        break
                    if pos == r.last_index and p >= r.times:
                        passes.pop(r.rid, None)
            if jumped:
                continue
            if stop_at is not None and pos == stop_at:
                break
            if use_coda and to_coda is not None and pos == to_coda and coda is not None:
                pos = coda
                continue
            pos += 1
        return seq

    if jump_kind is None:
        order = play(0, True, None, False, False)
        if fine is not None and fine != n_meas - 1:
            warnings.append(f"Jest Fine w t. {measure_label(measures[fine].get('n'))}, ale brak D.S./D.C. – "
                            f"zagrano do końca utworu.")
        return order, warnings

    order = play(0, True, jump_at, False, False)
    if jump_at is None:
        return order, warnings
    is_ds = jump_kind.startswith("ds")
    target = segno if is_ds else 0
    if is_ds and segno is None:
        warnings.append("Jest D.S., ale nie znaleziono znaku segno – skok pominięty. Wskaż segno.")
        return order, warnings
    al_fine = "fine" in jump_kind or (jump_kind in ("ds_at", "dc_at") and fine is not None)
    al_coda = "coda" in jump_kind
    if al_fine and fine is None:
        warnings.append("D.S./D.C. al Fine bez oznaczenia Fine – po skoku grano do końca utworu. Wskaż Fine.")
    if al_coda and (to_coda is None or coda is None):
        warnings.append("D.S./D.C. al Coda bez znaku coda – po skoku grano do końca utworu.")
    order += play(target, repeats_on_ds, None, al_fine, al_coda)
    return order, warnings
