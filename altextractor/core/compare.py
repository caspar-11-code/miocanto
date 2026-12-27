"""Porównywanie odczytów takt po takcie (benchmark względem referencji, tryb konsensus 2 silników)."""
from __future__ import annotations

from fractions import Fraction

from .model import MeasureCtx, iter_measures, time_to_quarters


def measure_sig(mc: MeasureCtx) -> tuple:
    """Podpis taktu: kolejne (wysokości, wartość); pauzy scalone; pauza całotaktowa = długość metrum."""
    sig_len = time_to_quarters(mc.time)
    items: list[tuple] = []
    for e in mc.events:
        if e.kind == "mrest" and not e.mul:
            # R1 w 3/4 = cały takt; R4 w takcie niepełnym (przedtakt) = ćwierćnuta
            d = min(e.dur, sig_len) if e.dur else sig_len
        else:
            d = e.dur
        if e.is_rest:
            if items and items[-1][0] == ():
                items[-1] = ((), items[-1][1] + d)
            else:
                items.append(((), d))
        else:
            items.append((tuple(sorted(e.midis)), d))
    return tuple(items)


def _pitch_eq(ref_p: tuple, test_p: tuple) -> bool:
    """Wysokości zgodne; akord (divisi) w odczycie zgadza się z pojedynczą nutą referencji, jeśli ją zawiera
    (PDF pokazuje oba dźwięki, audio gra dolny – ustawienie divisi_audio)."""
    return ref_p == test_p or (len(ref_p) == 1 and len(test_p) > 1 and ref_p[0] in test_p)


def _item_eq(a: tuple, b: tuple) -> bool:
    return a[1] == b[1] and _pitch_eq(a[0], b[0])


def _sig_eq(a: tuple, b: tuple) -> bool:
    return len(a) == len(b) and all(_item_eq(x, y) for x, y in zip(a, b))


def _edit(a: tuple, b: tuple) -> int:
    n, m = len(a), len(b)
    dp = list(range(m + 1))
    for i in range(1, n + 1):
        prev, dp[0] = dp[0], i
        for j in range(1, m + 1):
            cur = dp[j]
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + (0 if _item_eq(a[i - 1], b[j - 1]) else 1))
            prev = cur
    return dp[m]


def similarity(a: tuple, b: tuple) -> float:
    if _sig_eq(a, b):
        return 1.0
    if not a or not b:
        return 0.0
    return 1.0 - _edit(a, b) / max(len(a), len(b))


def align(ref: list[tuple], test: list[tuple], gap: float = -0.4) -> list[tuple[int, int | None]]:
    """Dopasowanie Needlemana-Wunscha taktów referencji do taktów odczytu."""
    n, m = len(ref), len(test)
    S = [[0.0] * (m + 1) for _ in range(n + 1)]
    T = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        S[i][0], T[i][0] = S[i - 1][0] + gap, 1
    for j in range(1, m + 1):
        S[0][j], T[0][j] = S[0][j - 1] + gap, 2
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            sim = similarity(ref[i - 1], test[j - 1])
            opts = (S[i - 1][j - 1] + (sim * 2 - 0.6), S[i - 1][j] + gap, S[i][j - 1] + gap)
            k = max(range(3), key=lambda x: opts[x])
            S[i][j], T[i][j] = opts[k], k
    out = []
    i, j = n, m
    while i > 0 or j > 0:
        k = T[i][j] if i > 0 and j > 0 else (1 if i > 0 else 2)
        if k == 0:
            out.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif k == 1:
            out.append((i - 1, None))
            i -= 1
        else:
            j -= 1
    return list(reversed(out))


def compare_pieces(ref: dict, test: dict) -> dict:
    rs = [measure_sig(mc) for mc in iter_measures(ref)]
    ts = [measure_sig(mc) for mc in iter_measures(test)]
    al = align(rs, ts)
    rows = []
    correct = pitch_ok = rhythm_ok = 0
    for i, j in al:
        ok = j is not None and _sig_eq(rs[i], ts[j])
        rhy = j is not None and [d for _, d in rs[i]] == [d for _, d in ts[j]]
        pit = j is not None and len(rs[i]) == len(ts[j]) and all(
            _pitch_eq(p, q) for (p, _), (q, _) in zip(rs[i], ts[j]))
        correct += ok
        rhythm_ok += rhy
        pitch_ok += pit
        rows.append({"ref": i, "test": j, "ok": ok, "rhythm": rhy, "pitch": pit})
    n = len(rs)
    return {"rows": rows, "alignment": al, "n": n, "correct": correct,
            "accuracy": correct / n if n else 0.0, "rhythm_acc": rhythm_ok / n if n else 0.0,
            "pitch_acc": pitch_ok / n if n else 0.0, "test_measures": len(ts)}
