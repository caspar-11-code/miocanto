"""Powrót do pracy po nagłym wyłączeniu (brak prądu, zawieszony komputer, restart po aktualizacji Windows).

Poprawki w nutach i tak zapisują się same w folderze utworu. Tutaj jest reszta: który utwór był otwarty i w którym miejscu, jakie
zdjęcia czekały na odczyt, co było na liście utworów i czy program właśnie coś czytał. Plik znika przy zwykłym zamknięciu okna,
więc jeśli jest przy starcie, poprzednia praca została przerwana. Pilnuje go tylko pierwsze otwarte okno programu."""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QLockFile

from ..core.paths import state_dir
from ..core.safe_file import read_json, write_json

log = logging.getLogger("altextractor")
MAX_TRIES = 2               # tyle razy z rzędu wracamy do tej samej pracy; jeśli to ona wyłącza program, start jest zwykły


class Session:
    def __init__(self, folder: Path | None = None):
        folder = folder or state_dir()
        self.path = folder / "przerwana_praca.json"
        lock = folder / "przerwana_praca.lock"
        self._lock = QLockFile(str(lock))
        self._lock.setStaleLockTime(0)          # blokada po wyłączonym programie wygasa razem z nim, a nie z czasem
        self.owner = self._lock.tryLock(0)
        if not self.owner and not self._lock.getLockInfo()[1]:      # zanik prądu zostawił pusty plik blokady
            try:
                lock.unlink()                   # pliku działającego programu Windows nie pozwoli usunąć
                self.owner = self._lock.tryLock(0)
            except OSError:
                log.debug("Blokada %s jest zajęta", lock, exc_info=True)
        self.tries = 0
        self.previous: dict | None = None
        if self.owner:
            self._read()

    def _read(self) -> None:
        if not self.path.exists():
            return
        try:
            data = read_json(self.path)
            self.tries = int(data.get("tries", 0)) + 1
            self.previous = data if self.tries <= MAX_TRIES else None
            if self.previous is None:
                log.warning("Przerwana praca nie wróciła %s razy, start od nowa", MAX_TRIES)
                self.tries = 0
                self.path.unlink()
            else:
                write_json(self.path, {**data, "tries": self.tries})
        except (OSError, ValueError, AttributeError, TypeError):
            log.warning("Nie da się odczytać przerwanej pracy", exc_info=True)
            self.previous, self.tries = None, 0

    def settled(self) -> None:
        """Praca wróciła i program działa dalej: następna przerwa liczy się od nowa."""
        self.tries = 0

    def save(self, state: dict) -> None:
        if not self.owner:
            return
        try:
            write_json(self.path, {**state, "tries": self.tries})
        except OSError:                         # to tylko pomoc; praca nad nutami jest ważniejsza
            log.warning("Nie udało się zapisać stanu okna", exc_info=True)

    def close(self, keep: bool = False) -> None:
        """Zwykłe zamknięcie okna: nie ma do czego wracać. keep: to Windows się zamyka, wróć tu po ponownym włączeniu."""
        if self.owner:
            try:
                if not keep:
                    self.path.unlink(missing_ok=True)
            except OSError:
                log.warning("Nie udało się usunąć %s", self.path, exc_info=True)
            self._lock.unlock()
            self.owner = False
