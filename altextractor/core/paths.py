"""Ścieżki: narzędzia (tools\\), dane użytkownika (Dokumenty\\MioCanto, a przy przejściu z wersji 1 dalej Dokumenty\\AltExtractor), ustawienia."""
from __future__ import annotations

import ctypes
import json
import os
import sys
from functools import lru_cache
from pathlib import Path

from ..appinfo import APP_NAME, LEGACY_NAME
from .safe_file import write_json

PKG_DIR = Path(__file__).resolve().parent.parent          # .../altextractor
CONFIG_DIR = PKG_DIR / "config"


@lru_cache
def app_root() -> Path:
    """Katalog główny instalacji (zawiera tools\\). Działa z kodu źródłowego i z .exe (PyInstaller)."""
    env = os.environ.get("ALTEXTRACTOR_ROOT")
    if env:
        return Path(env)
    starts = [Path(sys.executable).resolve().parent, PKG_DIR]
    for start in starts:
        for cand in [start, *start.parents][:5]:
            if (cand / "tools").is_dir():
                return cand
    return PKG_DIR.parent


def tools_dir() -> Path:
    return app_root() / "tools"


def tool(name: str) -> Path:
    t = tools_dir()
    table = {
        "lilypond": t / "lilypond" / "bin" / "lilypond.exe",
        "fluidsynth": t / "fluidsynth" / "bin" / "fluidsynth.exe",
        "ffmpeg": t / "ffmpeg" / "bin" / "ffmpeg.exe",
    }
    return table[name]


def soundfont(name: str | None = None) -> Path:
    d = tools_dir() / "soundfonts"
    if name:
        p = Path(name)
        if p.is_absolute() and p.exists():
            return p
        if (d / name).exists():
            return d / name
    for cand in ("GeneralUser-GS.sf2", "MuseScore_General.sf3"):
        if (d / cand).exists():
            return d / cand
    found = sorted(d.glob("*.sf[23]")) if d.exists() else []
    if not found:
        raise FileNotFoundError("Brak pliku z brzmieniami (tools\\soundfonts) – zainstaluj program ponownie.")
    return found[0]


def documents_dir() -> Path:
    if sys.platform == "win32":
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:
            return Path(buf.value)
    return Path.home() / "Documents"


def user_dir() -> Path:
    env = os.environ.get("ALTEXTRACTOR_USERDIR")
    d = Path(env) if env else documents_dir() / APP_NAME
    old = documents_dir() / LEGACY_NAME            # projekty z poprzedniej nazwy zostają na swoim miejscu
    if not env and not d.exists() and old.is_dir():
        d = old
    d.mkdir(parents=True, exist_ok=True)
    return d


def projects_dir() -> Path:
    d = user_dir() / "Projekty"
    d.mkdir(parents=True, exist_ok=True)
    return d


def logs_dir() -> Path:
    d = user_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def ascii_temp_dir(prefix: str = "altx_") -> Path:
    """Katalog tymczasowy o ścieżce wyłącznie ASCII (narzędzia zewnętrzne, OpenCV, Java i LilyPond
    potrafią nie obsłużyć polskich liter w ścieżce, np. gdy nazwa użytkownika Windows to „Łukasz”)."""
    import tempfile
    cands = [Path(tempfile.gettempdir()), tools_dir() / "_tmp", Path(os.environ.get("SystemDrive", "C:") + "\\")
             / "MioCantoTmp"]
    for base in cands:
        if not str(base).isascii():
            continue
        try:
            base.mkdir(parents=True, exist_ok=True)
            return Path(tempfile.mkdtemp(prefix=prefix, dir=base))
        except OSError:
            continue
    return Path(tempfile.mkdtemp(prefix=prefix))


def load_json_config(name: str) -> dict:
    with open(CONFIG_DIR / name, encoding="utf-8") as f:
        return json.load(f)


def state_dir() -> Path:
    """Stan otwartego okna (co wrócić po nagłym wyłączeniu). Dotyczy tylko tego komputera, więc nie leży w Dokumentach,
    które bywają wspólne dla kilku komputerów (OneDrive)."""
    env, local = os.environ.get("ALTEXTRACTOR_USERDIR"), os.environ.get("LOCALAPPDATA")
    d = Path(env) if env else Path(local) / APP_NAME if local else user_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d


def settings_path() -> Path:
    return user_dir() / "settings.json"


def load_settings() -> dict:
    s = load_json_config("defaults.json")
    p = settings_path()
    if p.exists():
        try:
            with open(p, encoding="utf-8") as f:
                s.update(json.load(f))
        except (OSError, json.JSONDecodeError):
            pass
    return s


def save_settings(settings: dict) -> None:
    defaults = load_json_config("defaults.json")
    diff = {k: v for k, v in settings.items() if defaults.get(k) != v}
    write_json(settings_path(), diff)


def default_settings() -> dict:
    return load_json_config("defaults.json")
