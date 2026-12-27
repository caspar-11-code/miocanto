"""Wszystkie testy w niezależnych częściach naraz (szybciej niż jeden pytest).

  .venv\\Scripts\\python.exe scripts\\run_tests.py            całość
  .venv\\Scripts\\python.exe scripts\\run_tests.py --no-photo bez testu ze zdjęciem (karta graficzna)
  .venv\\Scripts\\python.exe scripts\\run_tests.py --public   tak, jak u kogoś, kto pobrał kod (bez tests/reference)
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GROUPS = {
    "zdjęcie": ["tests/test_gui.py", "-k", "photo"],
    "utwór publiczny": ["tests/test_public_piece.py"],
    "wzorzec Hodie": ["tests/test_reference_outputs.py", "-k", "hodie"],
    "wzorce pozostałe": ["tests/test_reference_outputs.py", "-k", "not hodie"],
    "okno: przepływ": ["tests/test_gui.py", "-k", "full_flow"],
    "okno: reszta": ["tests/test_gui.py", "-k", "not photo and not full_flow"],
    "okno: dla muzyków": ["tests/test_gui_easy.py"],
    "import": ["tests/test_extract.py", "tests/test_hybrid.py", "tests/test_model.py", "tests/test_form.py",
               "tests/test_repeats.py", "tests/test_accidentals.py", "tests/test_reading_fixes.py"],
    "edycja": ["tests/test_edit.py", "tests/test_v2_edit.py"],
    "angielski": ["tests/test_i18n.py"],
    "HEIC i uczenie": ["tests/test_heic.py", "tests/test_learning.py"],
    "silnik i ramki": ["tests/test_engine_setup.py", "tests/test_boxes.py"],
    "film na telefon": ["tests/test_film.py"],
}


def main() -> int:
    groups = {k: v for k, v in GROUPS.items() if not (k == "zdjęcie" and "--no-photo" in sys.argv)}
    known = {Path(a).name for v in GROUPS.values() for a in v if a.endswith(".py")}
    rest = [str(p.relative_to(ROOT)) for p in sorted((ROOT / "tests").glob("test_*.py")) if p.name not in known]
    if rest:                       # nowy plik testów nie może zostać po cichu pominięty
        groups["pozostałe"] = rest
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "ALTEXTRACTOR_LANG": "pl"}
    if "--public" in sys.argv:
        env["ALTEXTRACTOR_PUBLIC_TESTS"] = "1"
    t0, code = time.time(), 0
    with tempfile.TemporaryDirectory(prefix="altx_testy_", ignore_cleanup_errors=True) as tmp:
        def run(job):
            i, (name, args) = job
            cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--basetemp={tmp}/{i}", *args]
            t = time.time()
            p = subprocess.run(cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace")
            return name, p.returncode, p.stdout.strip().splitlines(), time.time() - t

        # najwyżej połowa rdzeni – komputer ma dać się używać w trakcie
        with ThreadPoolExecutor(max(2, min(6, (os.cpu_count() or 4) // 2))) as pool:
            for name, rc, out, sec in pool.map(run, enumerate(groups.items())):
                print(f"[{'OK' if rc == 0 else f'BŁĄD, kod {rc & 0xFFFFFFFF:#x}'}] {name}: {out[-1] if out else ''} ({sec:.0f} s)")
                if rc:
                    code = 1
                    print("\n".join(out[-60:]))
    print(f"Razem: {time.time() - t0:.0f} s")
    return code


if __name__ == "__main__":
    sys.exit(main())
