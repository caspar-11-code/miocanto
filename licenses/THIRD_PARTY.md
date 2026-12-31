# Third-party components / Składniki innych autorów

The program starts the tools below as separate programs. They keep their own licences, which this program does not change.
Program uruchamia poniższe narzędzia jako osobne programy. Mają własne licencje i nic w nich nie zmieniono.

homr is started through `altextractor/omr/reader/homr_reader.py`, a small file of ours that works inside homr. That one file is
licensed under AGPL-3.0, like homr. It is included as source code. / homr uruchamia nasz mały plik `homr_reader.py`, który działa
wewnątrz homr. Tylko ten plik jest na licencji AGPL-3.0, tak jak homr. Jest dołączony jako kod źródłowy.

| Component | Version | Licence | Source code |
|---|---|---|---|
| LilyPond | 2.26.0 | GPL-3.0-or-later (texts in `tools/lilypond/licenses`) | https://gitlab.com/lilypond/lilypond/-/tree/v2.26.0 |
| FluidSynth | see `tools/fluidsynth` | LGPL-2.1-or-later | https://github.com/FluidSynth/fluidsynth |
| FFmpeg (gyan.dev build) | 9.1-essentials_build-www.gyan.dev | GPL-3.0-or-later | https://github.com/FFmpeg/FFmpeg , build: https://www.gyan.dev/ffmpeg/builds/ |
| MuseScore_General SoundFont | | MIT | https://ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/ |
| uv | | MIT or Apache-2.0 | https://github.com/astral-sh/uv |
| Qt / PySide6 | 6.12.1 | LGPL-3.0 (the DLL files can be replaced) | https://code.qt.io/cgit/pyside/pyside-setup.git/ |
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
| annotated-types | 0.8.0 | MIT |
| anthropic | 2.22.0 | Apache Software License |
| anyio | 4.16.0 | MIT |
| attrs | 26.1.0 | MIT |
| certifi | 2026.11.20 | Mozilla Public License 2.0 (MPL 2.0) |
| chardet | 7.7.0 | 0BSD |
| charset-normalizer | 3.5.3 | MIT |
| colorama | 0.4.6 | BSD License |
| docstring_parser | 0.18.0 | MIT License |
| fonttools | 4.69.1 | MIT |
| h11 | 0.16.0 | MIT License |
| httpcore2 | 2.18.1 | BSD-3-Clause |
| httpx2 | 2.18.1 | BSD-3-Clause |
| idna | 3.22 | BSD-3-Clause |
| jaraco.classes | 3.4.0 | MIT License |
| jaraco.context | 6.1.2 | MIT |
| jaraco.functools | 4.6.0 | MIT |
| jiter | 0.21.0 | MIT |
| jsonpickle | 4.1.4 | BSD-3-Clause |
| jsonschema | 4.26.0 | MIT |
| jsonschema-specifications | 2025.9.1 | MIT |
| keyring | 25.7.0 | MIT |
| mido | 1.3.3 | MIT License |
| more-itertools | 11.2.1 | MIT |
| music21 | 10.5.2 | BSD-3-Clause |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| opencv-python-headless | 5.1.0.95 | Apache Software License |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| pi_heif | 1.4.0 | GNU Lesser General Public License v3 (LGPLv3) |
| pillow | 13.0.0 | MIT-CMU |
| pydantic | 2.14.4 | MIT |
| pydantic_core | 2.50.5 | MIT |
| pyparsing | 3.3.4 | MIT |
| pypdfium2 | 5.16.1 | BSD-3-Clause, Apache-2.0, dependency licenses |
| PySide6 | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only |
| PySide6_Addons | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only |
| PySide6_Essentials | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only |
| PySide6_Pdf | 6.12.1.140 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only |
| PySide6_WebEngine | 6.12.1.140 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only |
| python-dateutil | 4.0.0 | BSD-3-Clause |
| referencing | 0.37.0 | MIT |
| requests | 2.34.2 | Apache Software License |
| rpds-py | 2026.9.1 | MIT |
| shiboken6 | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only |
| sniffio | 1.3.1 | MIT License, Apache Software License |
| truststore | 0.10.5 | MIT |
| typing-inspection | 0.4.5 | MIT |
| typing_extensions | 4.16.0 | PSF-2.0 |
| tzdata | 2026.6 | Apache-2.0 |
| urllib3 | 2.8.1 | MIT |
| webcolors | 25.10.0 | BSD License |

## Libraries of the photo reader (homr) / Biblioteki czytnika zdjęć (homr)

| Library | Version | Licence |
|---|---|---|
| certifi | 2026.11.20 | Mozilla Public License 2.0 (MPL 2.0) |
| charset-normalizer | 3.5.3 | MIT |
| colorama | 0.4.6 | BSD License |
| colorlog | 6.12.0 | MIT License |
| flatbuffers | 26.12.11 | Apache 2.0 |
| homr | 1.0.0 | AGPL-3.0 |
| idna | 3.22 | BSD-3-Clause |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| omegaconf | 2.4.0 | BSD License |
| onnxruntime | 1.32.0 | MIT License |
| opencv-python-headless | 5.1.0.95 | Apache Software License |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| pillow | 13.0.0 | MIT-CMU |
| protobuf | 7.37.1 | BSD-3-Clause |
| pyclipper | 1.4.0 | OSI Approved, MIT License |
| pypdfium2 | 5.16.1 | BSD-3-Clause, Apache-2.0, dependency licenses |
| PyYAML | 6.0.5 | MIT License |
| rapidocr | 3.10.1 | Apache-2.0 |
| requests | 2.34.2 | Apache Software License |
| shapely | 2.2.0 | BSD-3-Clause |
| six | 1.17.0 | MIT License |
| tqdm | 4.70.2 | MPL-2.0 AND MIT |
| types-Pillow | 10.2.0.20240822 | Apache Software License |
| typing_extensions | 4.16.0 | PSF-2.0 |
| urllib3 | 2.8.1 | MIT |
