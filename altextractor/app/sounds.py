"""Brzmienia głosu do wyboru (klucze jak w config/defaults.json → voice_programs)."""
from __future__ import annotations

from PySide6.QtWidgets import QComboBox

from ..core.i18n import tr

def voice_sounds() -> dict[str, str]:
    return {"upright": tr("Pianino"), "piano": tr("Fortepian"), "organ": tr("Organy"), "flute": tr("Flet"),
            "violin": tr("Skrzypce"), "choir": tr("Chór (aaa)"), "oohs": tr("Chór (uuu)")}


def sound_combo(value: str | None) -> QComboBox:
    c = QComboBox()
    for k, v in voice_sounds().items():
        c.addItem(v, k)
    set_sound(c, value)
    c.setToolTip(tr("Instrument, którym program gra Twój głos"))
    return c


def set_sound(c: QComboBox, value: str | None) -> None:
    c.blockSignals(True)
    c.setCurrentIndex(max(0, c.findData(value or "upright")))
    c.blockSignals(False)
