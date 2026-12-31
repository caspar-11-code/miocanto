"""Krok C: interfejs silników OMR (obraz -> MusicXML) i wspólne uruchamianie w osobnych procesach.

Każdy silnik działa we własnym środowisku (tools\\omr\\<silnik>, tools\\audiveris) – decyzja D4.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ..core.paths import ascii_temp_dir, tools_dir
from ..core.safe_file import copy

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def full_speed(proc: subprocess.Popen) -> bool:
    """Windows 11 uznaje program bez okna za pracę w tle i go spowalnia (EcoQoS). Odczyt strony na procesorze trwał przez to
    40 s zamiast 15 s. Wyłączamy to tylko dla procesu czytnika. Starszy Windows odmawia, wtedy czyta jak dotąd."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    state = (wintypes.ULONG * 3)(1, 1, 0)      # PROCESS_POWER_THROTTLING_STATE: wersja, EXECUTION_SPEED, wyłączone
    fn = ctypes.WinDLL("kernel32").SetProcessInformation
    fn.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    return bool(fn(int(proc._handle), 4, state, ctypes.sizeof(state)))      # 4 = ProcessPowerThrottling


@dataclass
class OMRResult:
    engine: str
    musicxml: list[Path] = field(default_factory=list)   # jeden plik na stronę
    seconds: float = 0.0
    log: str = ""
    ok: bool = False
    error: str = ""
    broken: bool = False         # program do czytania w ogóle nie ruszył (to nie jest wina zdjęcia)


class OMREngine:
    name = "base"
    label = "?"
    hint = ""                    # do czego najlepiej się nadaje (zdanie pod listą w ustawieniach)

    def available(self) -> bool:
        raise NotImplementedError

    def recognize(self, image: Path, out_dir: Path, device: str = "auto",
                  cancelled: Callable[[], bool] | None = None) -> OMRResult:
        raise NotImplementedError

    # --- pomocnicze
    @staticmethod
    def _run(args: list, cwd: Path, timeout: int, env: dict | None = None,
             cancelled: Callable[[], bool] | None = None) -> tuple[int, str]:
        e = os.environ.copy()
        for k in ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP", "VIRTUAL_ENV"):   # cudze ustawienia Pythona w systemie
            e.pop(k, None)
        e.update(env or {})
        e.setdefault("PYTHONIOENCODING", "utf-8")
        proc = subprocess.Popen([str(a) for a in args], cwd=str(cwd), stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, env=e, creationflags=NO_WINDOW)
        full_speed(proc)
        t0 = time.time()
        out = []
        while True:
            try:
                data, _ = proc.communicate(timeout=1.0)
                out.append(data)
                break
            except subprocess.TimeoutExpired:
                if (cancelled and cancelled()) or time.time() - t0 > timeout:
                    proc.kill()
                    data, _ = proc.communicate()
                    out.append(data)
                    return -9, b"".join(x for x in out if x).decode("utf-8", "replace") + "\n[przerwano]"
        return proc.returncode, b"".join(x for x in out if x).decode("utf-8", "replace")


STARTED = re.compile(r"Processing ")      # homr zaczął czytać obraz
READER = Path(__file__).resolve().parent / "reader" / "homr_reader.py"      # uruchamia homr i zapisuje jego wahania


def bundled_python() -> Path | None:
    """Python, z którym zainstalowano homr (tools\\python, zakłada go uv)."""
    return next((p for p in sorted((tools_dir() / "python").glob("cpython-3.12*/python.exe"))), None)


def _cuda_env(device: str) -> dict:
    return {"CUDA_VISIBLE_DEVICES": "-1"} if device == "cpu" else {}


class HomrEngine(OMREngine):
    name, label = "homr", "homr – zdjęcia z telefonu, kserówki, skany i PDF"
    hint = ("Dobra do prawie wszystkiego, także gdy na jednej pięciolinii są dwa głosy. "
            "Pismo odręczne czyta słabo: wtedy lepiej poprosić asystenta AI.")

    def packages(self) -> Path:
        return tools_dir() / "omr" / "homr" / "Lib" / "site-packages"

    def available(self) -> bool:
        return (self.packages() / "homr" / "main.py").exists() and bundled_python() is not None

    def command(self) -> tuple[list, dict]:
        """homr.exe i python.exe ze środowiska homr mają na stałe wpisany folder, w którym powstały. Uruchamiamy więc
        Pythona z tools\\python i sami wskazujemy biblioteki: program można przenieść albo skopiować w inne miejsce."""
        start = [READER] if READER.exists() else ["-c", "from homr.main import main; main()"]
        return ([bundled_python(), "-s", *start],
                {"PYTHONPATH": str(self.packages()), "PYTHONUTF8": "1"})

    def recognize(self, image, out_dir, device="auto", cancelled=None):
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        work = ascii_temp_dir("altx_homr_")
        src = work / ("page" + Path(image).suffix.lower())
        shutil.copyfile(image, src)
        t = time.time()
        cmd, env = self.command()
        code, log = self._run([*cmd, "--no-title", src], work, 900, {**env, **_cuda_env(device)}, cancelled)
        res = OMRResult(self.name, seconds=time.time() - t, log=log)
        mx = work / "page.musicxml"
        if code == 0 and mx.exists():
            dst = out_dir / f"{Path(image).stem}.homr.musicxml"
            dst.with_suffix(".json").unlink(missing_ok=True)      # opis z poprzedniego odczytu nie pasuje do nowego
            if mx.with_suffix(".json").exists():
                copy(mx.with_suffix(".json"), dst.with_suffix(".json"))
            copy(mx, dst)                    # na końcu: nuty na dysku znaczą, że strona jest gotowa
            res.musicxml, res.ok = [dst], True
        else:
            res.error = f"homr zakończył się kodem {code}"
            res.broken = not STARTED.search(log)
        shutil.rmtree(work, ignore_errors=True)
        return res


class OemerEngine(OMREngine):
    name, label = "oemer", "oemer – sama melodia albo nuty na pianino"
    hint = "Tylko do nut na jednej albo dwóch pięcioliniach. Nut na chór nie przeczyta, a jedna strona trwa około 5 minut."

    def exe(self) -> Path:
        return tools_dir() / "omr" / "oemer" / "Scripts" / "oemer.exe"

    def available(self) -> bool:
        return self.exe().exists()

    def recognize(self, image, out_dir, device="auto", cancelled=None):
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        work = ascii_temp_dir("altx_oemer_")
        src = work / ("page" + Path(image).suffix.lower())
        shutil.copyfile(image, src)
        t = time.time()
        code, log = self._run([self.exe(), "-o", work, src], work, 1200, _cuda_env(device), cancelled)
        res = OMRResult(self.name, seconds=time.time() - t, log=log)
        mx = next(iter(work.glob("*.musicxml")), None)
        if code == 0 and mx is not None:
            dst = out_dir / f"{Path(image).stem}.oemer.musicxml"
            copy(mx, dst)
            res.musicxml, res.ok = [dst], True
        elif "track_nums" in log:
            res.error = "oemer obsługuje tylko 1–2 pięciolinie w systemie (układ fortepianowy) – wybierz homr"
        else:
            last = [ln.strip() for ln in log.splitlines() if ln.strip()][-1:] or [""]
            res.error = f"oemer zakończył się kodem {code}: {last[0][:160]}"
        shutil.rmtree(work, ignore_errors=True)
        return res


class AudiverisEngine(OMREngine):
    name, label = "audiveris", "Audiveris – tylko bardzo czysty druk"
    hint = ("Do równych skanów i plików PDF z programu do nut. "
            "Nuty na chór czyta gorzej niż homr, a zdjęć z telefonu prawie wcale.")

    def exe(self) -> Path:
        return tools_dir() / "audiveris" / "Audiveris.exe"

    def available(self) -> bool:
        return self.exe().exists()

    def recognize(self, image, out_dir, device="auto", cancelled=None):
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        work = ascii_temp_dir("altx_aud_")
        src = work / ("page" + Path(image).suffix.lower())
        shutil.copyfile(image, src)
        t = time.time()
        code, log = self._run([self.exe(), "-batch", "-export", "-output", work, "--", src], work, 900, None,
                              cancelled)
        res = OMRResult(self.name, seconds=time.time() - t, log=log)
        found = sorted(work.rglob("*.mxl")) + sorted(work.rglob("*.musicxml"))
        if found:
            for k, f in reversed(list(enumerate(found))):         # plik główny na końcu: znaczy, że są już wszystkie
                dst = out_dir / f"{Path(image).stem}.audiveris{'' if k == 0 else k}{f.suffix}"
                copy(f, dst)
                res.musicxml.insert(0, dst)
            res.ok = True
        else:
            res.error = f"Audiveris nie wyeksportował MusicXML (kod {code})"
        shutil.rmtree(work, ignore_errors=True)
        return res


ENGINES: dict[str, OMREngine] = {e.name: e for e in (HomrEngine(), OemerEngine(), AudiverisEngine())}


def available_engines() -> list[OMREngine]:
    return [e for e in ENGINES.values() if e.available()]


def gpu_info() -> str:
    """Krótki opis GPU (do GUI): 'NVIDIA GeForce RTX 2060, 6144 MiB' albo 'brak GPU NVIDIA'."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return "brak GPU NVIDIA – praca na CPU"
    try:
        cp = subprocess.run([exe, "--query-gpu=name,memory.total", "--format=csv,noheader"], capture_output=True,
                            timeout=10, creationflags=NO_WINDOW)
        return cp.stdout.decode().strip().splitlines()[0]
    except Exception:
        return "GPU NVIDIA (nie udało się odczytać szczegółów)"
