"""Tryb hybrydowy: wczytanie odpowiedzi Claude (wklejonej z czatu albo z API).

extract_json  – blok JSON z dowolnego tekstu (```json …```, tekst przed/po, przecinki na końcu list)
normalize     – ujednolicenie do formatu wewnętrznego (zdarzenia jako {"lily": …}, numery taktów)
check         – schemat + sumy rytmiczne w taktach → lista problemów do promptu poprawkowego
merge_fix     – podmiana poprawionych taktów (po numerze "n")
finalize      – utwór gotowy dla aplikacji (flagi pewności z odpowiedzi + walidacja)
"""
from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from fractions import Fraction

from ..core.model import ModelError, event_from_json, time_to_quarters
from ..core.validate import _flag, _length, validate_piece


class JSONImportError(ValueError):
    pass


@dataclass
class Problem:
    n: object            # numer taktu albo None (problem ogólny)
    text: str
    hard: bool = True    # twardy błąd (zły zapis / zła suma) – do promptu poprawkowego


def _candidates(text: str) -> list[str]:
    blocks = re.findall(r"```(?:json|JSON)?\s*(.*?)```", text, re.S)
    out = sorted((b.strip() for b in blocks if "{" in b or "[" in b), key=len, reverse=True)
    i = min([x for x in (text.find("{"), text.find("[")) if x >= 0], default=-1)
    if i >= 0:
        j = max(text.rfind("}"), text.rfind("]"))
        if j > i:
            out.append(text[i:j + 1])
    return out


def _loads(s: str):
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    t = s.replace("“", '"').replace("”", '"').replace("„", '"')   # „cudzysłowy” z edytorów
    t = re.sub(r",\s*([}\]])", r"\1", t)                                        # przecinek przed } lub ]
    t = re.sub(r"//[^\n\"]*$", "", t, flags=re.M)                                # komentarze //
    return json.loads(t)


def _salvage(text: str) -> dict | None:
    """Odpowiedź urwana w połowie: weź wszystkie takty, które zdążyły się zapisać w całości."""
    i = text.find("{")
    ends = [m.start() for m in re.finditer(r"}", text)]
    for j in reversed(ends[-60:]):
        for tail in ("]}", "}]}"):
            try:
                data = _loads(text[i:j + 1] + tail)
            except (json.JSONDecodeError, ValueError):
                continue
            if isinstance(data, dict) and isinstance(data.get("measures"), list) and data["measures"] and \
                    all(isinstance(m, dict) and m.get("events") for m in data["measures"]):
                return {**data, "_cut": True}
    return None


def _join_blocks(text: str) -> dict | None:
    """Wklejona rozmowa z kilkoma blokami (odczyt, dalszy ciąg, poprawki): złóż je w kolejności."""
    parts = []
    for b in re.findall(r"```(?:json|JSON)?\s*(.*?)```", text, re.S):
        try:
            d = _loads(b.strip())
        except (json.JSONDecodeError, ValueError):
            d = _salvage(b)
        if isinstance(d, dict) and isinstance(d.get("measures"), list) and d["measures"]:
            parts.append(d)
    if len(parts) < 2:
        return None
    out = normalize(parts[0])
    for d in parts[1:]:
        out.pop("_cut", None)
        merge_fix(out, d)
        if d.get("_cut"):
            out["_cut"] = True
    return out


def extract_json(text: str) -> dict:
    text = (text or "").strip()
    if not text:
        raise JSONImportError("Pole jest puste – wklej odpowiedź z czatu (blok JSON).")
    joined = _join_blocks(text)
    if joined:
        return joined
    last_err = None
    for cand in _candidates(text):
        try:
            data = _loads(cand)
        except json.JSONDecodeError as exc:
            last_err = exc
            continue
        if isinstance(data, list):
            data = {"measures": data}
        if isinstance(data, dict):
            return data
    cut = _salvage(text)
    if cut:
        return cut
    if last_err is not None:
        raise JSONImportError(f"To nie jest poprawny JSON (wiersz {last_err.lineno}, kolumna {last_err.colno}: "
                              f"{last_err.msg}). Odpowiedź mogła zostać ucięta – poproś w czacie: "
                              "„Dokończ blok JSON od miejsca, w którym przerwałeś”.")
    raise JSONImportError("Nie znaleziono bloku JSON w wklejonym tekście.")


def _tokens(text: str) -> list[str]:
    """„r4 <f' a'>4 g'8” → nuty; akord w nawiasach ostrych ma w środku spacje."""
    return re.findall(r"<[^>]*>[^\s<]*|[^\s<]+", text)


def _norm_event(e) -> dict:
    if isinstance(e, str):
        e = e.strip()
        return {"lily": e[:-1], "fermata": True} if e.endswith("!") else {"lily": e}
    if isinstance(e, dict):
        e = dict(e)
        if "lily" not in e:
            for k in ("note", "token", "pitch"):
                if isinstance(e.get(k), str):
                    e["lily"] = e.pop(k)
                    break
        if isinstance(e.get("lily"), str):
            e["lily"] = e["lily"].strip()
        if e.get("syl") in ("", None):
            e.pop("syl", None)
        return e
    raise JSONImportError(f"Nieznany format zdarzenia: {e!r}")


def _spread_syllables(m: dict) -> None:
    """Zapis skrócony: sylaby całego taktu w jednym napisie → po jednej do każdej nuty (pauzy pomijamy)."""
    syl = m.pop("syl", None)
    if not syl:
        return
    syl = syl.split() if isinstance(syl, str) else [str(s) for s in syl]
    notes = [e for e in m["events"] if isinstance(e.get("lily"), str) and e["lily"][:1] not in ("r", "R", "s")]
    for e, s in zip(notes, syl):
        if s:
            e.setdefault("syl", s)
    if len(syl) != len(notes):
        m["note"] = "; ".join(x for x in (m.get("note"), "liczba sylab nie zgadza się z liczbą nut, sprawdź słowa") if x)
        if m.get("confidence") not in ("low", "medium"):
            m["confidence"] = "medium"


def normalize(data: dict) -> dict:
    """Format wewnętrzny (spec p. 4d); kopia – oryginał nietknięty."""
    piece = copy.deepcopy(data)
    meas = piece.get("measures")
    if not isinstance(meas, list) or not meas:
        raise JSONImportError("W odpowiedzi nie ma listy „measures” z taktami.")
    prev_n = 0
    for k, m in enumerate(meas):
        if not isinstance(m, dict):
            raise JSONImportError(f"Takt nr {k + 1} na liście nie jest obiektem JSON.")
        evs = m.get("events")
        if isinstance(evs, str):
            evs = _tokens(evs)
        m["events"] = [_norm_event(e) for e in (evs or [])]
        _spread_syllables(m)
        if m.get("cues"):
            cues = m["cues"] if isinstance(m["cues"], list) else _tokens(str(m["cues"]))
            m["cues"] = [_norm_event(e) for e in cues]
        n = m.get("n")
        if isinstance(n, str):
            try:
                n = float(n) if "." in n else int(n)
            except ValueError:
                n = None
        if n is None:
            n = prev_n + 1
        m["n"] = n
        prev_n = n if isinstance(n, int) else prev_n
        if m.get("confidence") not in ("high", "medium", "low"):
            m["confidence"] = "medium" if m.get("confidence") else "high"
    if isinstance(piece.get("form"), dict):
        piece["form"] = _norm_form(piece["form"])
    return piece


def _norm_form(form: dict) -> dict:
    """Volty podane osobno („voltas”: [{"number": 1, "measures": [31, 32]}, …]) -> „endings” powtórki."""
    form = {k: v for k, v in form.items() if v is not None}
    voltas = form.pop("voltas", None) or form.pop("endings", None) or []
    rngs = []
    for v in voltas:
        r = v.get("measures") if isinstance(v, dict) else v
        if isinstance(r, list) and r and all(isinstance(x, (int, float)) for x in r):
            rngs.append([r[0], r[-1]])
    rngs.sort()
    if len(rngs) < 2 or not isinstance(form.get("repeats"), list):
        return form
    out = []
    for rep in form["repeats"]:
        r = dict(rep) if isinstance(rep, dict) else {"start": rep[0], "end": rep[-1]}
        first = next((k for k, g in enumerate(rngs) if r.get("end") in (g[1], g[0] - 1)
                      or (r.get("end") or 0) >= g[0] >= (r.get("start") or 0)), None)
        if not r.get("endings") and first is not None and first + 1 < len(rngs):
            r["endings"] = [rngs[first], rngs[first + 1]]
            r["end"] = rngs[first + 1][1]
            out.append(r)
        else:
            out.append(rep)
    form["repeats"] = out
    return form


def check(piece: dict) -> list[Problem]:
    """Twarde błędy: nieczytelny zapis nuty, zła suma wartości (poza przedtaktem/ostatnim taktem niepełnym),
    pusty takt, luki i powtórzenia w numeracji taktów."""
    probs: list[Problem] = []
    time = "4/4"
    meas = piece["measures"]
    seen = {}
    for k, m in enumerate(meas):
        n = m.get("n")
        if n in seen and isinstance(n, int):
            probs.append(Problem(n, "numer taktu powtórzony – połącz albo przenumeruj"))
        seen[n] = k
        time = m.get("time") or time
        try:
            sig = time_to_quarters(time)
        except Exception:  # noqa: BLE001
            probs.append(Problem(n, f"nieznane metrum „{time}”"))
            sig = Fraction(4)
        if not m["events"]:
            probs.append(Problem(n, "brak zdarzeń (pusty takt) – jeśli głos pauzuje, wpisz pauzę całotaktową R"))
            continue
        evs, prev, bad = [], None, False
        for e in m["events"]:
            if not isinstance(e.get("lily"), str):
                probs.append(Problem(n, f"zdarzenie bez pola „lily”: {json.dumps(e, ensure_ascii=False)[:60]}"))
                bad = True
                continue
            try:
                ev = event_from_json(e, prev)
            except (ModelError, ValueError, KeyError) as exc:
                probs.append(Problem(n, f"nieczytelny zapis „{e['lily']}” ({exc})"))
                bad = True
                continue
            prev = (ev.dur_text.rstrip("."), ev.dur_text[len(ev.dur_text.rstrip(".")):])
            evs.append(ev)
        if bad:
            continue
        length = _length(evs, sig)
        if length != sig:
            edge = k in (0, len(meas) - 1)
            if m.get("partial") or (edge and length < sig):
                continue
            probs.append(Problem(n, f"suma wartości {_fmt(length)} zamiast {_fmt(sig)} (metrum {time})"))
    ints = sorted(n for n in seen if isinstance(n, int) and n > 0)
    if ints:
        missing = sorted(set(range(ints[0], ints[-1] + 1)) - set(ints))
        if missing:
            probs.append(Problem(None, "brak taktów o numerach: " + _ranges(missing)))
    return probs


def _fmt(q: Fraction) -> str:
    """Wartość w ćwierćnutach → zapis jak metrum (np. 7/8, 3/4)."""
    q8 = q * 2
    if q8.denominator == 1:
        return f"{q8.numerator}/8" if q8.numerator % 2 else f"{q8.numerator // 2}/4"
    return f"{q * 4}/16" if (q * 4).denominator == 1 else str(q)


def _ranges(ns: list[int]) -> str:
    out, start, prev = [], ns[0], ns[0]
    for x in ns[1:] + [None]:
        if x is not None and x == prev + 1:
            prev = x
            continue
        out.append(f"{start}" if start == prev else f"{start}–{prev}")
        if x is not None:
            start = prev = x
    return ", ".join(out)


def merge_fix(piece: dict, fix: dict) -> list:
    """Podmień takty z odpowiedzi poprawkowej (po "n"); brakujące wstaw w kolejności numerów."""
    fixed = normalize(fix if "measures" in fix else {"measures": [fix]})
    idx = {m.get("n"): i for i, m in enumerate(piece["measures"])}
    done = []
    for m in fixed["measures"]:
        n = m.get("n")
        if n in idx:
            old = piece["measures"][idx[n]]
            for key in ("key", "time", "tempo"):     # zmiany tonacji/metrum z oryginału zostają, jeśli brak
                if key in old and key not in m:
                    m[key] = old[key]
            piece["measures"][idx[n]] = m
        else:
            pos = next((i for i, o in enumerate(piece["measures"])
                        if isinstance(o.get("n"), (int, float)) and isinstance(n, (int, float)) and o["n"] > n),
                       len(piece["measures"]))
            piece["measures"].insert(pos, m)
            idx = {mm.get("n"): i for i, mm in enumerate(piece["measures"])}
        done.append(n)
    for key in ("lyrics_extra_verses", "form", "clef"):
        if fix.get(key):
            piece[key] = fix[key]
    return done


def finalize(piece: dict, title: str, voice: str) -> tuple[dict, list[str]]:
    """Utwór dla aplikacji: tytuł/głos z projektu, notatki i niepewność z odpowiedzi jako flagi, walidacja."""
    p = copy.deepcopy(piece)
    p["title"] = title or p.get("title") or "Utwór"
    p["voice"] = voice
    for m in p["measures"]:
        conf = m.get("confidence", "high")
        note = m.pop("note", None) or m.pop("notes", None)
        m["flags"] = []
        if conf in ("low", "medium") or note:
            _flag(m, "Odczyt: asystent AI – " + (str(note) if note else "niepewny odczyt"), conf if conf != "high" else "medium")
        else:
            m["confidence"] = "high"
    msgs = validate_piece(p, voice, reset=True)
    return p, msgs
