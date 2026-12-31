"""Uruchomienie: `python -m altextractor [pliki…]` albo MioCanto.exe (pliki przeciągnięte na ikonę = argumenty)."""
from __future__ import annotations

import logging
import logging.handlers
import os
import subprocess
import sys

from .appinfo import APP_NAME, VERSION
from .app.qt_language import install_qt_translation
from .core.i18n import tr


def setup_logging() -> None:
    from .core.paths import logs_dir
    log = logging.getLogger("altextractor")
    log.setLevel(logging.INFO)
    h = logging.handlers.RotatingFileHandler(logs_dir() / "altextractor.log", maxBytes=2_000_000, backupCount=3,
                                             encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(h)

    def hook(exc_type, exc, tb):
        log.error("Nieobsłużony błąd", exc_info=(exc_type, exc, tb))
        sys.__excepthook__(exc_type, exc, tb)
    sys.excepthook = hook


def missing_tools() -> list[str]:
    from .core.paths import soundfont, tool
    out = []
    for name, label in (("lilypond", tr("LilyPond (składanie PDF)")), ("fluidsynth", tr("FluidSynth (dźwięk)")),
                        ("ffmpeg", tr("ffmpeg (MP3)"))):
        try:
            if not tool(name).exists():
                out.append(label)
        except Exception:  # noqa: BLE001
            out.append(label)
    try:
        if not soundfont().exists():
            out.append(tr("SoundFont (brzmienia)"))
    except Exception:  # noqa: BLE001
        out.append(tr("SoundFont (brzmienia)"))
    return out


def first_run_check(parent) -> None:
    from PySide6.QtWidgets import QMessageBox
    from .core.paths import app_root
    from .app.engine_dialog import engine_missing, offer_engine
    from .omr.engine_setup import can_install
    miss = missing_tools()
    if not miss and can_install():
        offer_engine(parent)
        return
    if engine_missing():
        miss.append(tr("dodatek do czytania zdjęć (homr) – bez niego otworzysz tylko pliki MusicXML i MIDI"))
    if not miss:
        return
    build = app_root() / "build.ps1"
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Warning)
    box.setWindowTitle(tr("Brakuje narzędzi"))
    box.setText(tr("Nie znaleziono:\n• ") + "\n• ".join(miss))
    box.setInformativeText(
        tr("Narzędzia pobiera skrypt instalacyjny (jedyny moment, gdy potrzebny jest internet).") if build.exists()
        else tr("Zainstaluj program ponownie. Twoje utwory i ustawienia zostaną."))
    run = box.addButton(tr("Pobierz teraz"), QMessageBox.AcceptRole) if build.exists() else None
    box.addButton(tr("Później"), QMessageBox.RejectRole)
    box.exec()
    if run is not None and box.clickedButton() == run:
        subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(build), "-SkipExe"],
                         cwd=str(app_root()), creationflags=subprocess.CREATE_NEW_CONSOLE)
        QMessageBox.information(parent, tr("Instalacja"), tr("W osobnym oknie trwa pobieranie narzędzi. Po zakończeniu "
                                "uruchom program ponownie."))


SELFTEST_PIECE = {
    "title": "Test pakietu", "voice": "A", "clef": "treble",
    "measures": [
        {"n": 1, "key": "f major", "time": "3/4", "tempo": {"text": "Moderato", "bpm": 96},
         "events": [{"lily": "f'2", "syl": "No-"}, {"lily": "e'4", "syl": "cnej"}]},
        {"n": 2, "events": [{"lily": "f'2", "syl": "chwi-"}, {"lily": "g'4", "syl": "li"}]},
        {"n": 3, "events": [{"lily": "a'2.", "syl": "w_", "fermata": True}]},
    ],
}


def selftest(out_dir: str, photo: str = "") -> int:
    """Sprawdzenie zbudowanego programu (bez okna na ekranie): pliki wynikowe z filmami, odczyt MusicXML przez music21,
    import bibliotek obrazu, zbudowanie okna w pamięci (<out_dir>/okno.png), opcjonalnie odczyt zdjęcia (z pobraniem dodatku,
    gdy go brakuje).
    Wynik w <out_dir>/selftest.json, kod wyjścia 0 = OK. Ustawienia i projekty użytkownika nie są używane."""
    import json
    import traceback
    from pathlib import Path
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ["ALTEXTRACTOR_USERDIR"] = str(out / "uzytkownik")
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    rep: dict = {"ok": False, "steps": {}}
    try:
        from .core.paths import app_root, load_settings
        rep["app_root"] = str(app_root())
        from .render.generate import generate_outputs
        r = generate_outputs(json.loads(json.dumps(SELFTEST_PIECE)), out, load_settings())
        rep["steps"]["generate"] = {k: bool(v and Path(v).exists()) for k, v in r["files"].items()}
        rep["warnings"] = r["warnings"]
        if not r["files"].get("film"):
            raise RuntimeError("film: " + "; ".join(r["warnings"]))
        from .core.musicxml_io import musicxml_to_piece
        back = musicxml_to_piece(r["files"]["musicxml"], "A")
        back = back[0] if isinstance(back, tuple) else back
        rep["steps"]["music21_roundtrip_measures"] = len(back["measures"])
        import cv2  # noqa: F401
        from .core.pdfpages import render_pdf
        rep["steps"]["pdf_pages"] = len(render_pdf(r["files"]["pdf"], 100))
        from PySide6 import QtMultimedia  # noqa: F401
        from .hybrid.prompt_builder import build_prompt
        rep["steps"]["prompt"] = len(build_prompt("X", "A", 1)) > 500
        from PySide6.QtWidgets import QApplication
        from .app import theme
        from .app.main_window import MainWindow
        app = QApplication.instance() or QApplication([])
        install_qt_translation(app)
        theme.apply_theme(app, "dark")
        win = MainWindow([])
        win.resize(1400, 900)
        win.show()
        app.processEvents()
        rep["steps"]["window"] = win.grab().save(str(out / "okno.png"))
        win.close()
        if photo:
            from .app.engine_dialog import engine_missing
            from .omr.engine_setup import can_install, install_homr
            from .omr.pipeline import run_omr
            if engine_missing() and can_install():           # świeża instalacja: pobiera dodatek tak samo jak okno programu
                rep["steps"]["addon"] = str(install_homr())
            run = run_omr([Path(photo)], out / "odczyt", "A")
            rep["steps"]["photo"] = {"measures": len(run.piece["measures"]), "form": run.piece["form"],
                                     "lines": len(run.lines), "warnings": run.warnings}
        rep["ok"] = (all(rep["steps"]["generate"].values()) and rep["steps"]["music21_roundtrip_measures"] == 3
                     and rep["steps"]["window"] and rep["steps"]["pdf_pages"] > 0 and (not photo or rep["steps"]["photo"]["measures"] > 0))
    except Exception:  # noqa: BLE001
        rep["error"] = traceback.format_exc()
    (out / "selftest.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if rep["ok"] else 1


def main() -> int:
    # okienkowy .exe nie ma konsoli: biblioteki piszące na stdout/stderr nie mogą się wywrócić
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    if len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
        return selftest(*sys.argv[2:4])
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    setup_logging()
    log = logging.getLogger("altextractor")
    log.info("Start %s %s, argumenty: %s", APP_NAME, VERSION, sys.argv[1:])
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QApplication
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"{APP_NAME}.App")
        except Exception:  # noqa: BLE001
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    app.setApplicationVersion(VERSION)
    from .app import theme
    from .app.main_window import MainWindow
    from .core.paths import load_settings
    install_qt_translation(app)
    theme.apply_theme(app, load_settings().get("theme", "dark"))
    app.setWindowIcon(theme.app_icon())
    files = [a for a in sys.argv[1:] if not a.startswith("-")]
    app.main_window = win = MainWindow(files)
    win.show()
    win.start_session(come_back=not files)
    app.commitDataRequest.connect(lambda _m: app.main_window.windows_ending(), Qt.DirectConnection)
    QTimer.singleShot(400, lambda: first_run_check(win))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
