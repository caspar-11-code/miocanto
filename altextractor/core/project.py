"""Projekt utworu = folder Dokumenty\\MioCanto\\<Tytuł>\\ z plikami wynikowymi i podfolderem `projekt\\`:

  <Tytuł>\\<Tytul>_alt_tempo.mp3, ..._wolno.mp3, ..._nuty.pdf, ....mid   (wyniki)
  <Tytuł>\\projekt\\projekt.json        – metadane (tytuł, głos, źródła, strony, ostrzeżenia, stan)
  <Tytuł>\\projekt\\wejscie\\            – kopie wrzuconych plików (oryginały użytkownika nietknięte)
  <Tytuł>\\projekt\\obrazy\\, omr\\       – obrazy po obróbce i wyniki OMR (MusicXML)
  <Tytuł>\\projekt\\piece_odczyt.json   – odczyt automatyczny (przed poprawkami)
  <Tytuł>\\projekt\\piece.json          – aktualna wersja (z poprawkami użytkownika)
  <Tytuł>\\projekt\\linie.json          – pozostałe linie partytury (do ręcznego wyboru partii głosu)

Historia: Dokumenty\\MioCanto\\historia.json (tylko lista – usunięcie z historii nie kasuje plików).
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from .model import load_piece, save_piece
from .paths import user_dir
from .safe_file import backup_of, copy, exists, read_json, write_json

PROJECT_FILE = "projekt.json"
SUBDIR = "projekt"
_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def safe_folder_name(title: str) -> str:
    name = _BAD.sub(" ", title).strip().rstrip(".")
    name = re.sub(r"\s+", " ", name)
    return name[:80] or "Utwór"


@dataclass
class Project:
    folder: str
    title: str
    voice: str = "A"
    sources: list[str] = field(default_factory=list)        # względem projekt/wejscie
    kind: str = ""                                           # images | digital | json
    engine: str = ""
    created: str = field(default_factory=_now)
    modified: str = field(default_factory=_now)
    tempo_bpm: float | None = None                           # ręczne tempo (None = z nut)
    slow_factor: float | None = None                         # None = z ustawień
    pages: list[dict] = field(default_factory=list)          # obraz, źródło, zakres taktów, jakość
    warnings: list[str] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)
    status: str = "nowy"                                     # nowy | odczytany | wygenerowany
    quality: dict = field(default_factory=dict)

    # ------------------------------------------------------------ ścieżki
    @property
    def dir(self) -> Path:
        return Path(self.folder)

    @property
    def work(self) -> Path:
        return self.dir / SUBDIR

    @property
    def input_dir(self) -> Path:
        return self.work / "wejscie"

    @property
    def piece_path(self) -> Path:
        return self.work / "piece.json"

    @property
    def omr_piece_path(self) -> Path:
        return self.work / "piece_odczyt.json"

    @property
    def lines_path(self) -> Path:
        return self.work / "linie.json"

    def save_lines(self, lines: list[dict]) -> None:
        """Wszystkie linie partytury z ostatniego odczytu – do ręcznego wskazania partii głosu."""
        write_json(self.lines_path, lines, indent=None)

    def load_lines(self) -> list[dict]:
        try:
            return json.loads(self.lines_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []

    def source_paths(self) -> list[Path]:
        return [self.input_dir / s for s in self.sources]

    def page_images(self) -> list[Path]:
        return [self.work / p["image"] for p in self.pages if p.get("image")]

    # ------------------------------------------------------------ zapis
    def save(self) -> None:
        self.modified = _now()
        self.work.mkdir(parents=True, exist_ok=True)
        data = asdict(self)
        data.pop("folder")
        write_json(self.work / PROJECT_FILE, data, keep=True)
        history_touch(self)

    def unfinished(self) -> bool:
        """Pierwszy odczyt został przerwany (zamknięcie programu, brak prądu), więc gotowe strony można wykorzystać."""
        return self.status == "nowy"

    def has_piece(self) -> bool:
        return exists(self.piece_path)

    def load_piece(self) -> dict:
        return load_piece(self.piece_path)

    def quarantine_foreign_piece(self) -> Path | None:
        """Wersje do 2026-12-22 po nieudanym odczycie potrafiły zapisać w nowym projekcie nuty POPRZEDNIEGO
        utworu. Poznać to po projekcie w stanie „nowy” (nic nie odczytano), który mimo to ma nuty.
        Plik nie jest kasowany, tylko odkładany pod inną nazwą."""
        if self.status != "nowy" or self.omr_piece_path.exists() or not self.has_piece():
            return None
        dst, k = self.work / "piece_z_innego_utworu.json", 2
        while dst.exists():
            dst = self.work / f"piece_z_innego_utworu_{k}.json"
            k += 1
        save_piece(self.load_piece(), dst)
        for p in (self.piece_path, backup_of(self.piece_path)):
            p.unlink(missing_ok=True)
        return dst

    def save_piece(self, piece: dict, original: bool = False) -> None:
        if original:                    # najpierw odczyt: po przerwie w tym miejscu utwór czyta się jeszcze raz, a nie miesza
            save_piece(piece, self.omr_piece_path)
        save_piece(piece, self.piece_path, keep=True)

    def settings_for(self, settings: dict) -> dict:
        s = dict(settings)
        if self.tempo_bpm:
            s["tempo_override_bpm"] = float(self.tempo_bpm)
        if self.slow_factor:
            s["slow_factor"] = float(self.slow_factor)
        return s

    def edited_measures(self) -> int:
        if not self.has_piece():
            return 0
        return sum(1 for m in self.load_piece()["measures"] if m.get("edited"))


def default_root(settings: dict | None = None) -> Path:
    root = (settings or {}).get("output_root") or ""
    return Path(root) if root else user_dir()


def project_folder_for(title: str, settings: dict | None = None) -> Path:
    base = default_root(settings) / safe_folder_name(title)
    if not base.exists() or not any(base.iterdir()):
        return base
    k = 2
    while True:
        cand = base.with_name(f"{base.name} ({k})")
        if not cand.exists():
            return cand
        k += 1


def create_project(title: str, voice: str, files: list[str | Path], settings: dict | None = None,
                   folder: str | Path | None = None) -> Project:
    folder = Path(folder) if folder else project_folder_for(title, settings)
    proj = Project(str(folder), title, voice)
    proj.input_dir.mkdir(parents=True, exist_ok=True)
    for f in files:
        src = Path(f)
        dst = proj.input_dir / src.name
        k = 2
        while dst.exists():
            dst = proj.input_dir / f"{src.stem}_{k}{src.suffix}"
            k += 1
        copy(src, dst)
        proj.sources.append(dst.name)
    proj.save()
    return proj


def load_project(folder: str | Path) -> Project:
    folder = Path(folder)
    p = folder / SUBDIR / PROJECT_FILE
    if not exists(p):
        raise FileNotFoundError(f"W tym folderze nie ma utworu z tego programu: {folder}")
    data = read_json(p)
    fields = Project.__dataclass_fields__
    return Project(str(folder), **{k: v for k, v in data.items() if k in fields and k != "folder"})


# ---------------------------------------------------------------- historia
def history_path() -> Path:
    return user_dir() / "historia.json"


def history_load() -> list[dict]:
    try:
        items = read_json(history_path())
    except (OSError, ValueError):
        return []
    out, seen = [], set()
    for it in items:
        if not (isinstance(it, dict) and it.get("folder")):
            continue
        folder = Path(it["folder"])
        if not folder.exists():                    # dane skopiowane z innego komputera: ten sam utwór w tutejszym folderze
            here = user_dir() / folder.name
            if (here / SUBDIR / PROJECT_FILE).exists():
                folder = here
        if folder not in seen:
            seen.add(folder)
            out.append({**it, "folder": str(folder)})
    return out


def _history_save(items: list[dict]) -> None:
    write_json(history_path(), items, keep=True)


def history_touch(proj: Project) -> None:
    items = [it for it in history_load() if Path(it["folder"]) != proj.dir]
    items.insert(0, {"title": proj.title, "folder": str(proj.dir), "voice": proj.voice, "status": proj.status,
                     "modified": proj.modified, "created": proj.created})
    _history_save(items[:500])


def history_forget(folder: str | Path) -> None:
    """Usuwa wpis z historii (pliki projektu zostają na dysku)."""
    _history_save([it for it in history_load() if Path(it["folder"]) != Path(folder)])
