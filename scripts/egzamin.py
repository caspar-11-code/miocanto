"""Egzamin programu na nutach sprawdzonych przez człowieka (kartoteka: altextractor/core/verified.py).

  .venv\\Scripts\\python.exe scripts\\egzamin.py                     wszystkie sprawdzone utwory z tego komputera
  .venv\\Scripts\\python.exe scripts\\egzamin.py <folder utworu>…    tylko te
  … --krotko                                                       bez drugiego odczytu z wyłączoną naprawą rytmu

Czyta te same zdjęcia obecną wersją programu, dwa razy: z naprawą rytmu i bez niej. Liczy takty dobre, złe z ostrzeżeniem,
złe BEZ ostrzeżenia i dobre oznaczone niepotrzebnie. Nie korzysta z zapamiętanych poprawek i niczego nie zmienia w utworach."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def show(name: str, rows: list[dict]) -> None:
    good, bad = [r for r in rows if r["ok"]], [r for r in rows if not r["ok"]]
    silent = [r for r in bad if not r["warned"]]
    print(f"    {name:<22} dobre {len(good)}/{len(rows)} | złe bez ostrzeżenia {len(silent)} z {len(bad)}"
          f" | dobre oznaczone {sum(r['warned'] for r in good)}"
          + (f" | takty: {', '.join(str(r['measure'] + 1) for r in silent[:12])}" if silent else ""), flush=True)


def main() -> int:
    from altextractor.core.verified import WHOLE, records, score_reading
    from altextractor.omr.pipeline import run_omr
    folders = [a for a in sys.argv[1:] if not a.startswith("--")]
    todo = records(folders or None)
    if not todo:
        print("Brak sprawdzonych stron. Zatwierdź w programie każdy takt strony albo rozstrzygnij wszystkie oznaczenia i zrób nagranie.")
        return 1
    modes = [("teraz", "1")] + ([] if "--krotko" in sys.argv else [("bez naprawy rytmu", "0")])
    total: dict[str, list[dict]] = {}
    for folder, rec in todo:
        whole = sum(g == WHOLE for g in rec["pages"].values())
        print(f"{rec['title']} ({rec['voice']}), sprawdzone strony: {len(rec['pages'])}, w tym takt po takcie: {whole}", flush=True)
        got = {"wtedy, wersja " + rec["program"]: score_reading(rec["approved"], rec["pages"], rec["read"])}
        for name, repair in modes:
            os.environ["MIOCANTO_REPAIR"] = repair
            with tempfile.TemporaryDirectory(prefix="egzamin_", ignore_cleanup_errors=True) as tmp:
                read = run_omr([folder / "projekt" / "wejscie" / s for s in rec["sources"]], Path(tmp), rec["voice"],
                               rec["engine"] or "auto", rec["title"]).piece
            got[name] = score_reading(rec["approved"], rec["pages"], read)
        for name, rows in got.items():
            show(name, rows)
            total.setdefault("wtedy" if name.startswith("wtedy") else name, []).extend(rows)
    print("RAZEM")
    for name, rows in total.items():
        show(name, rows)
    if len(modes) == 2:
        a, b = total["bez naprawy rytmu"], total["teraz"]
        up, down = sum(y["ok"] and not x["ok"] for x, y in zip(a, b)), sum(x["ok"] and not y["ok"] for x, y in zip(a, b))
        print(f"Naprawa rytmu: naprawione takty {up}, popsute {down}")
    print(f"Takty potwierdzone wprost przez człowieka: {sum(r['sure'] for r in total['teraz'])} z {len(total['teraz'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
