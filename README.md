# MioCanto

**English** · [Polski](README.pl.md)

**Your part, at your pace.** A Windows program for people who sing in a choir. It takes one voice (soprano, alto, tenor or bass) out of a photo or PDF
of choir sheet music and turns it into practice material: a recording at full tempo, a slow recording and a printable score of
only that part.

**Beta:** the program works and is still being tested and improved. Website with a demo: https://gamestheory.org/miocanto/

![The program window: the page it read on the left, the extracted alto part on the right](docs/img/window_en.jpg)

## What it does

- Reads phone photos (JPG, HEIC, PNG), PDF, MusicXML, MIDI and MuseScore files, with any number of pages.
- Tells the voices apart by clefs and stem directions. You can also point to the right line yourself.
- Reads slurs, repeats and endings, and plays them in the right order.
- Marks the measures that look wrong and shows them next to the photo.
- Lets you correct notes, slurs, lyrics, the clef and the key with buttons below the music. Every change can be undone.
- Saves your work as you go. After a power cut or a sudden shutdown you come back to the same piece and measure.
- Has seven sounds: piano, grand piano, organ, flute, violin and two choir sounds.
- Makes a video for your phone: the score of your voice and the recording in one file, with the note being sung
  highlighted. Send it to yourself in Telegram or WhatsApp and play it right in the chat.
- Speaks English and Polish (switch in the window), and works offline: everything is in the installer.

## What it can't do

- **Reading is never certain.** In four real choir pieces the program read all 102 alto measures correctly, in a fifth,
  a very dense old print, about three quarters. It was tuned on these pieces, so others may come out worse. Compare the part with
  the page before you learn it.
- It doesn't read lyrics from a photo. You can paste them and they go under the notes.
- It reads handwritten music poorly. There is a separate "Read with an AI assistant" option for that.

## Installation

1. Download `MioCanto-…-setup.exe` from the [latest release](../../releases/latest).
2. Run it. No administrator rights are needed. If Windows shows a blue warning (the installer has no paid digital signature yet),
   click "More info", then "Run anyway".
3. Add a photo of your music. Everything is in the installer, so nothing else is downloaded.

You need Windows 10 or 11 (64-bit) and about 1.2 GB of disk space. A graphics card is not required.
User guide: [docs/user_guide_en.md](docs/user_guide_en.md).

## Privacy

Photos are read on your own computer and are not sent anywhere. The exception is "Read with an AI assistant", which you start
yourself every time. The API key goes to Windows Credential Manager, not to a file.

## Licence

Made by Kacper (KWH), 2026. License: [PolyForm Noncommercial 1.0.0](LICENSE.txt).

**Free for yourself, an amateur choir, a school and any other noncommercial purpose.** You may also change the program and
pass it on, with the license and the `Required Notice` line. **Companies and paid work need a license:**
[write to us](https://gamestheory.org/miocanto/#contact). Components made by others keep their own licenses.

## Building from source

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

The script downloads the tools (Python, LilyPond, FluidSynth, ffmpeg, reading engines) into the project folder and builds
the program. Rebuild only: `-OnlyExe`. Without the reading engines: `-SkipOMR`. Without an NVIDIA card: `-CPU`.

```powershell
.venv\Scripts\python.exe scripts\run_tests.py
```

Tests that need copyrighted sheet music are skipped, because that music is not in the repository.

| Folder | Contents |
|---|---|
| `altextractor/core` | the piece model, import, voice extraction, checks, editing, playing order |
| `altextractor/omr` | photo preparation and reading (the engines run as separate programs) |
| `altextractor/render` | PDF, MIDI and recordings |
| `altextractor/hybrid` | the optional "Read with an AI assistant" |
| `altextractor/app` | the program windows |
| `site` | the website with the demo |

Comments in the code are in Polish.
