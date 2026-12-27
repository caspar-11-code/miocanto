"""Pobiera czytnik zdjęć (homr na procesor, z modelami) do osobnego folderu, z którego bierze go pełny instalator.

    python scripts/czytnik.py <folder na dysku lokalnym>     potem: zbuduj_instalator.ps1 -Reader <folder>\\tools
"""
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
dst = Path(sys.argv[1]).resolve()
(dst / "tools" / "uv").mkdir(parents=True, exist_ok=True)
shutil.copyfile(ROOT / "tools" / "uv" / "uv.exe", dst / "tools" / "uv" / "uv.exe")
os.environ["ALTEXTRACTOR_ROOT"] = str(dst)
sys.path.insert(0, str(ROOT))
from altextractor.omr.engine_setup import install_homr  # noqa: E402

print(install_homr(lambda p, t: print(f"{p}% {t}", flush=True)))
