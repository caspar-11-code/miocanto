"""Kontrola przed publikacją: co dokładnie trafi do repozytorium i czy nie ma tam niczego prywatnego ani cudzego.

  .venv\\Scripts\\python.exe scripts\\sprawdz_repo.py [--lista]

Czyta .gitignore (tylko zapis używany w tym projekcie), a gdy jest git, porównuje wynik z `git ls-files`.
Kod wyjścia 1 = nie publikować."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from fnmatch import fnmatch
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# obrazy, nagrania i nuty wolno publikować tylko z tych miejsc (własne opracowanie „Cichej nocy”, ikony, zrzuty okien)
MEDIA = (".jpg", ".jpeg", ".png", ".heic", ".heif", ".hif", ".pdf", ".mp3", ".wav", ".mid", ".midi", ".musicxml", ".mxl", ".mscz", ".svg")
MEDIA_OK = ("tests/public/", "site/demo/out/", "altextractor/app/theme/", "altextractor/config/przyklad/", "docs/img/")
SECRETS = {
    "ścieżka do folderu użytkownika": r"[A-Za-z]:\\+Users\\+(?!<|%|\.\.\.|Public)\w+",
    "klucz API Claude": r"sk-ant-[A-Za-z0-9_-]{20,}",
    "token GitHub": r"\b(?:ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{20,}",
    "klucz prywatny": r"-----BEGIN [A-Z ]*PRIVATE KEY",
    "adres e-mail": r"\b[\w.+-]+@(?:gmail|outlook|hotmail|wp|o2|onet|interia|proton)\.\w+",
}


def rules() -> list[tuple[bool, bool, bool, str]]:
    out = []
    for line in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        keep = line.startswith("!")
        line = line.lstrip("!")
        out.append((keep, line.startswith("/"), line.endswith("/"), line.strip("/")))
    return out


def files() -> list[str]:
    rs, out = rules(), []

    def walk(d: Path) -> None:
        for p in sorted(d.iterdir()):
            rel, ignored = p.relative_to(ROOT).as_posix(), False
            if rel == ".git":
                continue
            for keep, anchored, only_dir, pat in rs:
                if only_dir and not p.is_dir():
                    continue
                hit = rel.count("/") == pat.count("/") and fnmatch(rel, pat) if anchored else fnmatch(p.name, pat)
                if hit:
                    ignored = not keep
            if ignored:
                continue
            walk(p) if p.is_dir() else out.append(rel)
    walk(ROOT)
    return out


def main() -> int:
    fs = files()
    bad: list[str] = []
    if shutil.which("git") and (ROOT / ".git").exists():
        g = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files", "-co", "--exclude-standard"], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8").stdout.split("\n")
        if diff := set(fs) ^ {x for x in g if x}:
            bad.append(f"lista różni się od gita: {sorted(diff)[:10]}")
    user = re.escape(os.environ.get("USERNAME", "") or "\0")
    for f in fs:
        p = ROOT / f
        size = p.stat().st_size
        if size > 25_000_000:
            bad.append(f"{f}: za duży plik ({size / 1e6:.0f} MB)")
        if p.suffix.lower() in MEDIA and not f.startswith(MEDIA_OK):
            bad.append(f"{f}: nuty, obraz albo nagranie spoza dozwolonych folderów")
        if p.suffix.lower() in MEDIA[:9] or p.suffix.lower() == ".ico":
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        for what, rx in {**SECRETS, "nazwa użytkownika Windows": rf"\b{user}\b"}.items():
            if m := re.search(rx, text):
                bad.append(f"{f}:{text[:m.start()].count(chr(10)) + 1}: {what}")
        if f.startswith("LICENSE") and (m := re.search(r"\[[A-ZĄĆĘŁŃÓŚŹŻ ]{4,}\]", text)):
            bad.append(f"{f}: nieuzupełnione pole {m[0]}")
    for need in ("LICENSE.txt", "LICENSE_pl.txt", "README.md", "README.pl.md", "tests/public/reference.json"):
        if need not in fs:
            bad.append(f"brakuje {need}")
    if "--lista" in sys.argv:
        print("\n".join(fs))
    print(f"Do repozytorium: {len(fs)} plików, {sum((ROOT / f).stat().st_size for f in fs) / 1e6:.1f} MB")
    print("\n".join(f"NIE: {b}" for b in bad) or "Nic prywatnego ani cudzego nie znaleziono.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
