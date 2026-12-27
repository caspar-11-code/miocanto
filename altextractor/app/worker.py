"""Długie zadania w wątku roboczym (GUI się nie zawiesza), z postępem i anulowaniem."""
from __future__ import annotations

import atexit
import logging
import traceback
import weakref
from typing import Any, Callable

from PySide6.QtCore import QObject, QThread, Signal, Slot

from ..core.i18n import tr

log = logging.getLogger("altextractor")


class Cancelled(Exception):
    pass


class Task(QObject):
    progress = Signal(int, str)
    finished = Signal(object)
    failed = Signal(str, str)      # komunikat dla użytkownika, szczegóły (traceback)

    def __init__(self, fn: Callable[..., Any], *args, **kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def is_cancelled(self) -> bool:
        return self._cancel

    def run(self) -> None:
        try:
            res = self.fn(*self.args, progress=self.report, cancelled=self.is_cancelled, **self.kwargs)
            if self._cancel:
                self.failed.emit("Anulowano.", "")
            else:
                self.finished.emit(res)
        except Exception as exc:  # noqa: BLE001 – każdy błąd trafia do GUI jako komunikat
            detail = traceback.format_exc()
            log.error("Błąd zadania: %s\n%s", exc, detail)
            msg = "Anulowano." if self._cancel or type(exc).__name__ == "Cancelled" else str(exc) or type(exc).__name__
            self.failed.emit(msg, detail)

    def report(self, pct: int, text: str = "") -> None:
        self.progress.emit(int(pct), text)


_runners: "weakref.WeakSet[Runner]" = weakref.WeakSet()


@atexit.register
def _finish_all() -> None:
    """Koniec programu: Qt wywraca proces, jeśli niszczony wątek jeszcze działa – poczekaj na każdy."""
    for r in list(_runners):
        try:
            r.shutdown()
        except RuntimeError:        # obiekt Qt już nie istnieje
            pass


class Runner(QObject):
    """Uruchamia Task w osobnym QThread. Wywołania zwrotne trafiają do wątku GUI
    (sygnały zadania są połączone ze slotami tego obiektu, który żyje w wątku głównym)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.thread: QThread | None = None
        self.task: Task | None = None
        self._cb: dict[str, Callable | None] = {}
        self._ended = True
        _runners.add(self)

    def shutdown(self, timeout_ms: int = 5000) -> None:
        """Przerwij zadanie i zaczekaj na koniec wątku (zamykanie okna)."""
        th = self.thread
        self.cancel()
        self._cb = {}
        if th is not None and th.isRunning():
            th.quit()
            th.wait(timeout_ms)

    def busy(self) -> bool:
        return self.thread is not None and not self._ended

    def start(self, task: Task, on_done: Callable[[Any], None] | None = None,
              on_fail: Callable[[str, str], None] | None = None,
              on_progress: Callable[[int, str], None] | None = None) -> None:
        if self.busy():
            raise RuntimeError(tr("Trwa inne zadanie – poczekaj albo je anuluj."))
        if self.thread is not None:          # poprzednie zadanie już zgłosiło koniec – domknij wątek
            self.thread.quit()
            self.thread.wait(5000)
            self._cleanup()
        self._ended = False
        self._cb = {"done": on_done, "fail": on_fail, "progress": on_progress}
        th = QThread()
        task.moveToThread(th)
        th.started.connect(task.run)
        task.progress.connect(self._on_progress)
        task.finished.connect(self._on_done)
        task.failed.connect(self._on_fail)
        task.finished.connect(th.quit)
        task.failed.connect(th.quit)
        th.finished.connect(self._cleanup)
        self.thread, self.task = th, task
        th.start()

    def cancel(self) -> None:
        if self.task:
            self.task.cancel()

    @Slot(int, str)
    def _on_progress(self, pct: int, text: str) -> None:
        cb = self._cb.get("progress")
        if cb:
            cb(pct, text)

    @Slot(object)
    def _on_done(self, res: Any) -> None:
        self._ended = True
        cb = self._cb.get("done")
        if cb:
            cb(res)

    @Slot(str, str)
    def _on_fail(self, msg: str, detail: str) -> None:
        self._ended = True
        cb = self._cb.get("fail")
        if cb:
            cb(msg, detail)

    @Slot()
    def _cleanup(self) -> None:
        th = self.thread
        if th is None or self.sender() not in (None, th):
            return
        th.wait(2000)
        th.deleteLater()
        self.thread, self.task = None, None
