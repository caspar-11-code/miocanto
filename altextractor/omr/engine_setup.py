"""Pobranie silnika odczytu (homr) z okna programu: osobny Python i osobne środowisko w tools\\omr\\homr.

homr to niezależny program na licencji AGPL-3.0. Instalator ma go już w środku (wersja na procesor), więc to okno widać tylko
w programie zbudowanym bez niego: wtedy użytkownik pobiera go z oficjalnych źródeł (PyPI, GitHub autora) po kliknięciu zgody.
Wersja jest ustalona, żeby odczyt był powtarzalny."""
from __future__ import annotations

import os
import re
import shutil
import ssl
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

from ..core.paths import tools_dir

HOMR_VERSION = "1.0.0"
PYTHON_VERSION = "3.12"
DOWNLOAD_MB, DISK_MB = 300, 600
BLOCKED = ("Windows nie pozwolił utworzyć folderu, bo program otworzył się prosto z instalatora. Zamknij program, "
           "otwórz go skrótem z pulpitu lub z menu Start i spróbuj ponownie.")
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


class SetupError(RuntimeError):
    pass


def uv_exe() -> Path:
    return tools_dir() / "uv" / "uv.exe"


def can_install() -> bool:
    return uv_exe().exists() and os.access(tools_dir(), os.W_OK)


def _add_runtime(tools: Path) -> None:
    """Czytnik potrzebuje msvcp140.dll, a czysty Windows jej nie ma. Program ma tę bibliotekę Microsoftu przy oknach
    (PySide6), więc kopiujemy ją obok Pythona czytnika."""
    import PySide6
    dlls = list(Path(PySide6.__file__).parent.glob("[Mm][Ss][Vv][Cc][Pp]140*.dll"))
    for py in (tools / "python").glob("cpython-3.12*/python.exe"):
        for d in dlls:
            if not (py.parent / d.name).exists():
                shutil.copyfile(d, py.parent / d.name)


def _ca_bundle(folder: Path, site: Path) -> Path:
    """Certyfikaty zaufane w Windows razem z listą, którą ma czytnik (certifi). Antywirusy takie jak AVG i Avast przeglądają
    połączenia i podstawiają własny certyfikat: Windows mu ufa, a sam Python nie, więc pobieranie modeli by się nie udało."""
    own = site / "certifi" / "cacert.pem"
    pem = [own.read_text(encoding="utf-8")] if own.exists() else []
    pem += [ssl.DER_cert_to_PEM_cert(c) for c in ssl.create_default_context().get_ca_certs(True)]
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "certyfikaty.pem"
    out.write_text("\n".join(pem), encoding="utf-8")
    return out


def _run(args: list, env: dict, cancelled: Callable[[], bool], on_line: Callable[[str], None]) -> None:
    p = subprocess.Popen([str(a) for a in args], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         creationflags=NO_WINDOW)
    tail: list[str] = []

    def read() -> None:
        buf = b""
        while chunk := p.stdout.read1(4096):
            buf += chunk
            *lines, buf = re.split(rb"[\r\n]+|(?<=%\))", buf)      # homr dopisuje postęp w jednym wierszu
            for ln in lines:
                s = ln.decode("utf-8", "replace").strip()
                if s:
                    tail.append(s)
                    del tail[:-15]
                    on_line(s)
    t = threading.Thread(target=read, daemon=True)
    t.start()
    while p.poll() is None:
        if cancelled():
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, creationflags=NO_WINDOW)
            p.wait(10)
            raise SetupError("Anulowano.")
        time.sleep(0.1)
    t.join(5)
    if p.returncode:
        if any("os error 448" in s for s in tail):      # blokada odziedziczona po instalatorze, zob. scripts/installer.iss
            raise SetupError(BLOCKED)
        raise SetupError("Nie udało się pobrać dodatku do czytania zdjęć. Sprawdź internet i spróbuj ponownie.\n"
                         + "\n".join(tail[-4:]))


def install_homr(progress: Callable[[int, str], None] = lambda p, t: None,
                 cancelled: Callable[[], bool] = lambda: False, gpu: bool = False) -> Path:
    """Instaluje homr i jego modele. Przerwana instalacja nie zostawia niedokończonego silnika."""
    tools, uv = tools_dir(), uv_exe()
    if not uv.exists():
        raise SetupError("Brakuje programu uv.exe – zainstaluj program ponownie.")
    dst, cache = tools / "omr" / "homr", tools / "_cache" / "uv_homr"
    env = {**os.environ, "UV_CACHE_DIR": str(cache), "UV_PYTHON_INSTALL_DIR": str(tools / "python"),
           "UV_PYTHON_PREFERENCE": "only-managed", "UV_LINK_MODE": "copy", "UV_NO_MODIFY_PATH": "1",
           "UV_PYTHON_BIN_DIR": str(tools / "python" / "bin"), "UV_NO_CONFIG": "1", "UV_SYSTEM_CERTS": "1", "PYTHONUTF8": "1",
           "PYTHONIOENCODING": "utf-8"}
    for k in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "UV_INDEX_URL", "UV_EXTRA_INDEX_URL"):
        env.pop(k, None)
    py = dst / "Scripts" / "python.exe"
    existed = dst.exists()
    models = {"n": 0}

    def weights(line: str) -> None:
        if line.startswith("Downloading "):
            models["n"] += "models" not in line
        m = re.search(r"\((\d+)%\)", line)
        if m:
            k = max(1, min(6, models["n"]))
            progress(min(98, 55 + int(43 * (k - 1 + int(m.group(1)) / 100) / 6)), "Pobieranie modeli do odczytu nut…")

    try:
        progress(2, "Pobieranie dodatku (1 z 2)…")
        _run([uv, "python", "install", PYTHON_VERSION], env, cancelled, lambda s: None)
        _add_runtime(tools)
        progress(15, "Pobieranie dodatku (2 z 2)…")
        if not py.exists():
            _run([uv, "venv", dst, "--python", PYTHON_VERSION], env, cancelled, lambda s: None)
        _run([uv, "pip", "install", "--python", py, f"homr[{'cuda' if gpu else 'cpu'}]=={HOMR_VERSION}"], env,
             cancelled, lambda s: progress(25, "Pobieranie dodatku (2 z 2)…"))
        progress(55, "Pobieranie modeli do odczytu nut…")
        env["REQUESTS_CA_BUNDLE"] = str(_ca_bundle(cache, dst / "Lib" / "site-packages"))
        for left in (2, 1, 0):                 # modele już pobrane zostają, więc ponowna próba kończy resztę
            try:
                _run([dst / "Scripts" / "homr.exe", "--init"], env, cancelled, weights)
                break
            except SetupError:
                if cancelled() or not left:
                    raise
                models["n"] = 0
                time.sleep(3)
    except BaseException:
        if not existed:
            shutil.rmtree(dst, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(cache, ignore_errors=True)
    progress(100, "Dodatek do czytania zdjęć jest gotowy.")
    return dst / "Scripts" / "homr.exe"
