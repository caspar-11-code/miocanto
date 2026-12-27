"""Benchmark silników OMR na zestawie referencyjnym (p. 9) -> tests/report.html + tests/report.json.

Uruchom:  .venv\\Scripts\\python.exe tests\\benchmark_omr.py [--engines homr,audiveris,oemer] [--force]
Wyniki silników są buforowane w tests/_out/bench (ponowne uruchomienie liczy tylko metryki).
"""
from __future__ import annotations

import argparse
import html
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from altextractor.core.compare import compare_pieces  # noqa: E402
from altextractor.core.model import load_piece  # noqa: E402
from altextractor.omr.base import ENGINES  # noqa: E402
from altextractor.omr.pipeline import PageInfo, prepare_images, run_omr  # noqa: E402

REF = ROOT / "tests" / "reference"
OUT = ROOT / "tests" / "_out" / "bench"
PIECES = {
    "bracia": ("Bracia patrzcie jeno", "druk"),
    "nocnej": ("Nocnej chwili", "rękopis"),
    "hodie": ("Hodie Christus natus est", "druk, 4 strony"),
    # wzorce spoza specyfikacji (zdjęcia tylko lokalnie – nie publikować)
    "white": ("White Christmas", "druk; wzorzec: odczyt Claude poprawiony przez użytkownika"),
    "dzwony": ("Dzwony", "druk, 2 strony; wzorzec: odczyt programu porównany takt po takcie ze zdjęciem"),
    "chrystus": ("Chrystus króluje", "druk, chór i organy; wzorzec: odczyt programu porównany ze zdjęciem"),
}


def cached_pages(piece: str, variant: str, engine: str) -> list[PageInfo] | None:
    d = OUT / piece / variant / engine
    marker = d / "done.json"
    if not marker.exists():
        return None
    info = json.loads(marker.read_text(encoding="utf-8"))
    return info


def run_one(piece: str, variant: str, engine: str, force: bool, reextract: bool = False) -> dict:
    d = OUT / piece / variant
    srcs = sorted(p for p in (REF / piece).glob("page*.*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".heic"))
    marker = d / engine / "result.json"
    prev = json.loads(marker.read_text(encoding="utf-8")) if marker.exists() else None
    if prev and not force and not (reextract and not prev.get("error")):
        return prev
    (d / engine).mkdir(parents=True, exist_ok=True)
    reuse = bool(reextract and prev and not force)
    old_imgs = sorted((d / "obrazy").glob("strona_*.png")) if reuse else []
    if reuse and len(old_imgs) == len(srcs):
        pages = [PageInfo(Path(s), img) for s, img in zip(srcs, old_imgs)]
    else:
        pages = prepare_images(srcs, d / "obrazy", use_preprocess=(variant == "obrobka"))
    t = time.time()
    try:
        run = run_omr(srcs, d / engine, "A", engine, PIECES[piece][0], pages=pages, reuse=reuse,
                      use_preprocess=(variant == "obrobka"))
        piece_json = run.piece
        err = ""
        page_secs = [p.seconds for p in run.pages]
    except Exception as exc:
        piece_json, err, page_secs = None, str(exc), []
    secs = time.time() - t
    if reuse and prev:   # czas OMR z pierwszego przebiegu
        secs, page_secs = prev["seconds"], prev["page_seconds"]
    res = {"piece": piece, "variant": variant, "engine": engine, "error": err, "seconds": secs,
           "page_seconds": page_secs}
    if piece_json:
        (d / engine / "piece.json").write_text(json.dumps(piece_json, ensure_ascii=False, indent=1), encoding="utf-8")
    marker.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


def metrics(res: dict) -> dict:
    p = OUT / res["piece"] / res["variant"] / res["engine"] / "piece.json"
    if not p.exists():
        return {"accuracy": 0.0, "rhythm_acc": 0.0, "pitch_acc": 0.0, "flag_recall": 0.0, "n": 0, "test_measures": 0,
                "flagged_ok": 0, "errors": 0}
    test = json.loads(p.read_text(encoding="utf-8"))
    ref = load_piece(REF / res["piece"] / "reference.json")
    cmp = compare_pieces(ref, test)
    wrong = [r for r in cmp["rows"] if not r["ok"]]
    flagged = sum(1 for r in wrong if r["test"] is not None
                  and test["measures"][r["test"]].get("confidence") in ("low", "medium"))
    false_flags = sum(1 for r in cmp["rows"] if r["ok"] and test["measures"][r["test"]].get("confidence") == "low")
    return {**{k: cmp[k] for k in ("accuracy", "rhythm_acc", "pitch_acc", "n", "test_measures", "correct")},
            "errors": len(wrong), "flagged_ok": flagged, "flag_recall": flagged / len(wrong) if wrong else 1.0,
            "false_flags": false_flags,
            "wrong_measures": [ref["measures"][r["ref"]]["n"] for r in wrong]}


def write_report(rows: list[dict]) -> None:
    (ROOT / "tests" / "report.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    best = {}
    for r in rows:
        k = r["piece"]
        if r["m"]["accuracy"] > best.get(k, (-1, None))[0]:
            best[k] = (r["m"]["accuracy"], (r["engine"], r["variant"]))
    trs = []
    for r in rows:
        m = r["m"]
        isbest = best.get(r["piece"], (0, None))[1] == (r["engine"], r["variant"])
        ps = r.get("page_seconds") or []
        trs.append(
            f"<tr class='{'best' if isbest else ''}'><td>{html.escape(PIECES[r['piece']][0])}<br><small>{PIECES[r['piece']][1]}</small></td>"
            f"<td>{r['engine']}</td><td>{'po obróbce' if r['variant'] == 'obrobka' else 'surowe zdjęcie'}</td>"
            f"<td><b>{m['accuracy'] * 100:.0f}%</b></td><td>{m['pitch_acc'] * 100:.0f}%</td><td>{m['rhythm_acc'] * 100:.0f}%</td>"
            f"<td>{m.get('test_measures', 0)} / {m.get('n', 0)}</td>"
            f"<td>{m['flag_recall'] * 100:.0f}% ({m.get('flagged_ok', 0)}/{m.get('errors', 0)})</td>"
            f"<td>{(sum(ps) / len(ps)) if ps else 0:.0f} s</td>"
            f"<td><small>{html.escape(r.get('error') or ', '.join(str(x) for x in m.get('wrong_measures', [])[:25]))}</small></td></tr>")
    doc = f"""<!DOCTYPE html><html lang="pl"><head><meta charset="utf-8"><title>MioCanto – raport OMR</title>
<style>body{{font-family:Segoe UI,sans-serif;margin:2em;color:#222}}table{{border-collapse:collapse}}
td,th{{border:1px solid #ccc;padding:6px 10px;text-align:left;vertical-align:top}}th{{background:#f0f0f0}}
tr.best td{{background:#e8f6e8}}small{{color:#666}}</style></head><body>
<h1>Raport rozpoznawania nut (głos: alt)</h1>
<p>Metryka: odsetek taktów, w których wysokości <b>i</b> rytm altu zgadzają się z referencją (Załącznik A
albo wzorzec opisany przy utworze).
Takty dopasowane algorytmem Needlemana-Wunscha (brakujące/dodatkowe takty nie przesuwają wyniku).
„Flagi” = jaki odsetek błędnych taktów został oznaczony „do sprawdzenia”. Wygenerowano {time.strftime('%Y-%m-%d %H:%M')}.</p>
<table><tr><th>Utwór</th><th>Silnik</th><th>Wejście</th><th>Poprawne takty</th><th>Wysokości</th><th>Rytm</th>
<th>Takty odczytane / ref.</th><th>Błędne oznaczone</th><th>Czas / stronę</th><th>Błędne takty (nr ref.)</th></tr>
{''.join(trs)}</table></body></html>"""
    (ROOT / "tests" / "report.html").write_text(doc, encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engines", default="homr,audiveris,oemer")
    ap.add_argument("--pieces", default="bracia,white,dzwony,chrystus,hodie,nocnej")
    ap.add_argument("--variants", default="obrobka,surowe")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--reextract", action="store_true",
                    help="ponowne wyodrębnienie głosu z zapisanych wyników OMR (bez ponownego rozpoznawania)")
    ap.add_argument("--cached-only", default="",
                    help="silniki, dla których brane są tylko zapisane wyniki (bez nowych przebiegów), np. oemer")
    ap.add_argument("--jobs", type=int, default=1,
                    help="ile zapisanych odczytów przeliczać naraz (tylko z --reextract; nowe rozpoznawanie idzie po kolei)")
    a = ap.parse_args()
    cached_only = set(filter(None, a.cached_only.split(",")))
    rows = []
    if a.reextract and a.jobs > 1:                      # przeliczenie bez OMR – równolegle, wyniki w plikach
        from concurrent.futures import ProcessPoolExecutor
        todo = [(p, v, e) for p in a.pieces.split(",") for e in a.engines.split(",") for v in a.variants.split(",")
                if (OUT / p / v / e / "result.json").exists()]
        with ProcessPoolExecutor(a.jobs) as ex:
            list(ex.map(run_one, *zip(*todo), [False] * len(todo), [True] * len(todo)))
        a.reextract = False
    for piece in a.pieces.split(","):
        for engine in a.engines.split(","):
            if not ENGINES[engine].available():
                print(f"pomijam {engine} – niezainstalowany")
                continue
            for variant in a.variants.split(","):
                if engine in cached_only and not (OUT / piece / variant / engine / "result.json").exists():
                    continue
                res = run_one(piece, variant, engine, a.force, a.reextract)
                res["m"] = metrics(res)
                rows.append(res)
                print(f"{piece:7s} {engine:10s} {variant:8s} acc={res['m']['accuracy'] * 100:5.1f}% "
                      f"flags={res['m']['flag_recall'] * 100:5.1f}% t={res['seconds']:.0f}s {res['error']}", flush=True)
                write_report(rows)


if __name__ == "__main__":
    main()
