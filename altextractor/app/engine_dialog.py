"""Okno pobierania dodatku do czytania zdjęć (silnik homr) – jedyny moment, w którym program sam korzysta z internetu,
i tylko po kliknięciu „Pobierz”."""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

from ..core.i18n import tr
from ..omr.engine_setup import DISK_MB, DOWNLOAD_MB, can_install, install_homr
from .worker import Runner, Task


def engine_missing() -> bool:
    from ..omr.base import available_engines
    return not available_engines()


def offer_engine(parent) -> bool:
    """True, jeśli silnik jest (albo właśnie został zainstalowany)."""
    if not engine_missing():
        return True
    if not can_install():
        return False
    return EngineDialog(parent).exec() == QDialog.Accepted


class EngineDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Czytanie zdjęć"))
        self.setMinimumWidth(520)
        self.runner = Runner(self)
        info = QLabel(tr("Żeby program czytał zdjęcia i pliki PDF, trzeba raz pobrać z internetu dodatek "
                         f"(około {DOWNLOAD_MB} MB, na dysku zajmie około {DISK_MB} MB). "
                         "Potem wszystko działa bez internetu, a zdjęcia nie opuszczają Twojego komputera."))
        info.setWordWrap(True)
        note = QLabel(tr("Dodatek nazywa się homr. To osobny, bezpłatny program (licencja AGPL-3.0), pobierany prosto od jego autorów. "
                         "Pliki MusicXML i MIDI otworzysz także bez niego."))
        note.setWordWrap(True)
        note.setProperty("muted", True)
        self.gpu = QCheckBox(tr("Pobierz szybszą wersję dla karty graficznej NVIDIA (około 2 GB)"))
        from ..omr.base import gpu_info
        self.gpu.setVisible("NVIDIA GeForce" in gpu_info() or "RTX" in gpu_info())
        self.bar = QProgressBar()
        self.bar.hide()
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.go = QPushButton(tr("Pobierz"))
        self.go.setObjectName("primary")
        self.go.clicked.connect(self.start)
        self.no = QPushButton(tr("Później"))
        self.no.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.no)
        row.addWidget(self.go)
        lay = QVBoxLayout(self)
        for w in (info, note, self.gpu, self.bar, self.status):
            lay.addWidget(w)
        lay.addLayout(row)

    def start(self) -> None:
        self.go.setEnabled(False)
        self.gpu.setEnabled(False)
        self.no.setText(tr("Przerwij"))
        self.bar.show()
        self.runner.start(Task(install_homr, gpu=self.gpu.isChecked()), lambda _r: self.accept(), self._failed,
                          self._progress)

    def _progress(self, pct: int, text: str) -> None:
        self.bar.setValue(pct)
        self.status.setText(tr(text))

    def _failed(self, msg: str, _detail: str) -> None:
        self.bar.hide()
        self.go.setEnabled(True)
        self.gpu.setEnabled(True)
        self.no.setText(tr("Później"))
        self.status.setText(tr("Przerwano.") if msg == "Anulowano." else tr(msg))

    def reject(self) -> None:
        if self.runner.busy():
            self.status.setText(tr("Przerywanie…"))
            self.runner.cancel()
            return
        super().reject()
