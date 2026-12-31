# -*- mode: python ; coding: utf-8 -*-
# PyInstaller (onedir): bin\<nazwa>\<nazwa>.exe (nazwa z altextractor/appinfo.py). Narzędzia (tools\) zostają obok, w katalogu projektu –
# program znajduje je przez paths.app_root(). Budowa: build.ps1 (albo build.ps1 -OnlyExe).
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH)
PKG = ROOT / "altextractor"
info = {}
exec((PKG / "appinfo.py").read_text(encoding="utf-8"), info)
APP = info["APP_NAME"]

datas = [
    (str(PKG / "config"), "altextractor/config"),
    (str(PKG / "omr" / "reader"), "altextractor/omr/reader"),       # uruchamia go Python czytnika, nie program
    (str(PKG / "app" / "theme" / "icon.ico"), "altextractor/app/theme"),
    (str(PKG / "app" / "theme" / "*.png"), "altextractor/app/theme"),
]
# music21: pliki danych bez korpusu utworów (58 MB, nieużywany)
datas += [d for d in collect_data_files("music21") if "corpus" not in d[0].replace("\\", "/").split("/")]

excludes = [
    "tkinter", "matplotlib", "IPython", "jedi", "pytest", "_pytest", "pandas", "scipy", "torch", "PyQt5", "PyQt6",
    "pymupdf", "fitz", "mutagen", "pillow_heif", "networkx", "joblib",
    "music21.corpus.coreCorpus", "notebook", "jupyter_client", "onnxruntime",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.Qt3DCore",
    "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtPdf", "PySide6.QtDesigner",
]

a = Analysis(
    [str(ROOT / "scripts" / "altextractor_app.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=["keyring.backends.Windows", "PySide6.QtMultimedia", "pi_heif", "pypdfium2"],
    excludes=excludes,
    noarchive=False,
)
# niepotrzebne w programie okienkowym: wideo w OpenCV, Qt Quick/QML, czytnik PDF z Qt, programowy OpenGL
DROP = ("opencv_videoio_ffmpeg", "qt6quick", "qt6qml", "qt6pdf", "opengl32sw", "qt6virtualkeyboard")
a.binaries = [b for b in a.binaries if not Path(b[0]).name.lower().startswith(DROP)]
a.datas = [d for d in a.datas if "/qml/" not in d[0].replace("\\", "/").lower()]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP,
    icon=str(PKG / "app" / "theme" / "icon.ico"),
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name=APP)
