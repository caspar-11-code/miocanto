"""Zbiera licencje składników do folderu licenses\\ (trafia do instalatora). Uruchamia go zbuduj_instalator.ps1.
Przerywa budowę, gdy w środowisku programu pojawi się biblioteka na GPL/AGPL (kłóci się z płatną licencją).
Argument: biblioteki czytnika zdjęć (site-packages), jeśli jest w instalatorze. To osobny program, może być na AGPL."""
from __future__ import annotations

import re
import shutil
import sys
from importlib.metadata import distributions
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "licenses"
BUILD_ONLY = {"pyinstaller", "pyinstaller-hooks-contrib", "altgraph", "pefile", "pywin32-ctypes", "pytest", "pluggy",
              "iniconfig", "setuptools", "altextractor", "pip", "wheel"}
UNUSED = {"matplotlib", "contourpy", "cycler", "kiwisolver", "networkx", "joblib", "onnxruntime", "protobuf",
          "flatbuffers", "pyyaml", "psutil", "cloudpickle", "tabulate", "opentelemetry-api", "pygments"}

TOOLS = """# Third-party components / Składniki innych autorów

The program starts the tools below as separate programs. They keep their own licences, which this program does not change.
Program uruchamia poniższe narzędzia jako osobne programy. Mają własne licencje i nic w nich nie zmieniono.

homr is started through `altextractor/omr/reader/homr_reader.py`, a small file of ours that works inside homr. That one file is
licensed under AGPL-3.0, like homr. It is included as source code. / homr uruchamia nasz mały plik `homr_reader.py`, który działa
wewnątrz homr. Tylko ten plik jest na licencji AGPL-3.0, tak jak homr. Jest dołączony jako kod źródłowy.

| Component | Version | Licence | Source code |
|---|---|---|---|
| LilyPond | 2.26.0 | GPL-3.0-or-later (texts in `tools/lilypond/licenses`) | https://gitlab.com/lilypond/lilypond/-/tree/v2.26.0 |
| FluidSynth | see `tools/fluidsynth` | LGPL-2.1-or-later | https://github.com/FluidSynth/fluidsynth |
| FFmpeg (gyan.dev build) | {ffmpeg} | GPL-3.0-or-later | https://github.com/FFmpeg/FFmpeg , build: https://www.gyan.dev/ffmpeg/builds/ |
| MuseScore_General SoundFont | | MIT | https://ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/ |
| uv | | MIT or Apache-2.0 | https://github.com/astral-sh/uv |
| Qt / PySide6 | {qt} | LGPL-3.0 (the DLL files can be replaced) | https://code.qt.io/cgit/pyside/pyside-setup.git/ |
| homr (music recognition, unchanged) | 1.0.0 | AGPL-3.0 with the homr app permission (texts in `licenses/reader`) | https://github.com/liebharc/homr/tree/v1.0.0 |
| homr model weights (unchanged) | 1.0.0 | CC BY-SA 4.0, https://creativecommons.org/licenses/by-sa/4.0/ | https://github.com/liebharc/homr |
| Python for homr | 3.12 | PSF-2.0 | https://github.com/astral-sh/python-build-standalone |

Uses homr (https://github.com/liebharc/homr), licensed under AGPL-3.0.
homr model weights by the homr contributors, https://github.com/liebharc/homr, licensed under CC BY-SA 4.0.

If a source link stops working, ask the publisher of this program for the source of the GPL/LGPL components.
Gdyby link do źródeł przestał działać, poproś wydawcę programu o źródła składników GPL/LGPL.

## Python libraries / Biblioteki Pythona

| Library | Version | Licence |
|---|---|---|
"""


def licence(m) -> str:
    text = m.get("License-Expression") or ""
    if not text:
        cl = [c.split("::")[-1].strip() for c in m.get_all("Classifier") or [] if c.startswith("License ::")]
        text = ", ".join(cl) or (m.get("License") or "").strip().splitlines()[0][:80] if (cl or m.get("License")) else "?"
    return text


def reader(site: Path) -> str:
    """Biblioteki czytnika: tabela i teksty licencji w licenses\\reader."""
    (OUT / "reader").mkdir(parents=True, exist_ok=True)
    rows = ["## Libraries of the photo reader (homr) / Biblioteki czytnika zdjęć (homr)", "", "| Library | Version | Licence |", "|---|---|---|"]
    for d in sorted(distributions(path=[str(site)]), key=lambda d: d.metadata["Name"].lower()):
        rows.append(f"| {d.metadata['Name']} | {d.version} | {licence(d.metadata)} |")
        for f in d.files or []:
            if re.search(r"licen|copying|notice", f.name, re.I) and ".dist-info" in str(f) and f.locate().is_file():
                txt = f.locate().read_text(encoding="utf-8", errors="replace")
                (OUT / "reader" / f"{d.metadata['Name']}-{f.name}").write_text(txt, encoding="utf-8", newline="\n")
    return "\n".join(rows) + "\n"


def main() -> int:
    import subprocess
    (OUT / "python").mkdir(parents=True, exist_ok=True)
    for old in OUT.rglob("*"):                  # same pliki: folderu pilnowanego przez OneDrive nie da się skasować
        if old.is_file():
            old.unlink()
    rows, bad, qt = [], [], ""
    for d in sorted(distributions(), key=lambda d: d.metadata["Name"].lower()):
        name = d.metadata["Name"]
        if name.lower() in BUILD_ONLY | UNUSED:
            continue
        lic = licence(d.metadata)
        qt = d.version if name == "PySide6" else qt
        rows.append(f"| {name} | {d.version} | {lic} |")
        if re.search(r"(?<!L)GPL", lic) and "LGPL" not in lic:
            bad.append(f"{name}: {lic}")
        for f in d.files or []:
            if re.search(r"licen|copying|notice", f.name, re.I) and ".dist-info" in str(f) and f.locate().is_file():
                txt = f.locate().read_text(encoding="utf-8", errors="replace")
                if "x265" in txt:
                    bad.append(f"{name}: zawiera x265 (GPL)")
                dst = OUT / "python" / f"{name}-{f.name}"
                dst.write_text(txt, encoding="utf-8", newline="\n")
    ff = subprocess.run([str(ROOT / "tools/ffmpeg/bin/ffmpeg.exe"), "-version"], capture_output=True, text=True).stdout
    ver = (re.search(r"version (\S+)", ff) or [None, "?"])[1]
    text = TOOLS.format(ffmpeg=ver, qt=qt) + "\n".join(rows) + "\n"
    if len(sys.argv) > 1:
        text += "\n" + reader(Path(sys.argv[1]))
    (OUT / "THIRD_PARTY.md").write_text(text, encoding="utf-8", newline="\n")
    for src in ("tools/ffmpeg/LICENSE", "tools/ffmpeg/LICENSE.txt"):
        if (ROOT / src).exists():
            shutil.copyfile(ROOT / src, OUT / "FFmpeg-LICENSE.txt")
    print(f"licencje: {len(rows)} bibliotek")
    if bad:
        print("BIBLIOTEKI NA GPL/AGPL – nie wolno ich dołączyć:\n  " + "\n  ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
