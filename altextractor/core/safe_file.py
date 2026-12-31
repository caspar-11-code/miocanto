"""Zapis, który przetrwa nagłe wyłączenie komputera.

Zwykłe nadpisanie pliku najpierw go czyści, a dopiero potem wpisuje nową treść: zanik prądu w tej chwili zostawia pusty plik.
Tutaj nowa treść powstaje obok, trafia na dysk i dopiero wtedy zastępuje stary plik jednym ruchem. Na dysku zawsze jest więc
cała stara albo cała nowa wersja. Pliki z pracą użytkownika mają jeszcze kopię poprzedniej wersji (`keep=True`)."""
from __future__ import annotations

import json
import logging
import os
import shutil
import threading
import time
from pathlib import Path

log = logging.getLogger("altextractor")


def backup_of(path: str | Path) -> Path:
    path = Path(path)
    return path.with_name(f"{path.stem}.kopia{path.suffix}")


def _good(path: Path) -> bool:
    try:
        json.loads(path.read_text(encoding="utf-8"))
        return True
    except (OSError, ValueError):
        return False


def write_bytes(path: str | Path, data: bytes, keep: bool = False) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{threading.get_ident()}.nowy")      # okno i praca w tle mogą zapisywać to samo
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    if keep and _good(path):                # uszkodzony plik nie może zastąpić dobrej kopii
        try:
            backup_of(path).write_bytes(path.read_bytes())
        except OSError:                     # kopia to dodatek
            log.warning("Nie udało się zapisać kopii %s", path, exc_info=True)
    for wait in (0.05, 0.1, 0.2, 0.4, None):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:             # OneDrive albo antywirus czyta właśnie stary plik
            if wait is None:
                break
            time.sleep(wait)
    path.write_bytes(data)                  # nadal zajęty: zwykły zapis jest lepszy niż żaden
    tmp.unlink(missing_ok=True)


def write_text(path: str | Path, text: str, keep: bool = False) -> None:
    write_bytes(path, text.encode("utf-8"), keep)


def copy(src: str | Path, dst: str | Path) -> None:
    """Kopia pliku razem z datą. Jeśli `dst` istnieje, jest kompletny."""
    write_bytes(dst, Path(src).read_bytes())
    try:
        shutil.copystat(src, dst)
    except OSError:
        log.debug("Data pliku %s", dst, exc_info=True)


def write_json(path: str | Path, data, keep: bool = False, indent: int | None = 1) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False, indent=indent), keep)


def exists(path: str | Path) -> bool:
    return Path(path).exists() or backup_of(path).exists()


def read_json(path: str | Path):
    """Plik albo, gdy jest uszkodzony lub go brakuje, kopia poprzedniej wersji."""
    path = Path(path)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        old = backup_of(path)
        if not _good(old):
            raise
        log.warning("Plik %s jest uszkodzony (%s). Wczytano kopię.", path, exc)
        return json.loads(old.read_text(encoding="utf-8"))
