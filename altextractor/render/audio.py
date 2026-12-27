"""MIDI -> WAV (FluidSynth, pogłos) -> MP3 (ffmpeg: normalizacja głośności, 192 kb/s, tagi ID3)."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from ..core.paths import soundfont, tool

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


class ToolError(RuntimeError):
    pass


def run_tool(args: list, timeout: int = 600, cwd: str | Path | None = None) -> subprocess.CompletedProcess:
    try:
        cp = subprocess.run([str(a) for a in args], capture_output=True, timeout=timeout, cwd=cwd,
                            creationflags=NO_WINDOW)
    except FileNotFoundError as exc:
        raise ToolError(f"Nie znaleziono programu {args[0]} – zainstaluj program ponownie.") from exc
    cp.stdout_text = cp.stdout.decode("utf-8", "replace")
    cp.stderr_text = cp.stderr.decode("utf-8", "replace")
    return cp


def midi_to_wav(midi: Path, wav: Path, settings: dict) -> Path:
    sf = soundfont(settings.get("soundfont"))
    args = [tool("fluidsynth"), "-ni", "-q", "-g", "0.7", "-r", "44100",
            "-o", "synth.reverb.active=1",
            "-o", f"synth.reverb.room-size={float(settings.get('reverb_room', 0.45))}",
            "-o", f"synth.reverb.level={float(settings.get('reverb_level', 0.35))}",
            "-o", "synth.reverb.width=0.8",
            "-o", "synth.chorus.active=0",
            "-F", wav, sf, midi]
    cp = run_tool(args)
    if cp.returncode != 0 or not wav.exists() or wav.stat().st_size < 1000:
        raise ToolError(f"FluidSynth nie wygenerował dźwięku:\n{cp.stderr_text[-2000:]}")
    return wav


def wav_to_mp3(wav: Path, mp3: Path, settings: dict, tags: dict | None = None,
               duration: float | None = None) -> Path:
    """duration: przytnij do zadanej długości (z łagodnym wyciszeniem) – FluidSynth dokleja wybrzmienie."""
    tags = tags or {}
    lufs = float(settings.get("loudness_lufs", -16))
    filters = [f"loudnorm=I={lufs}:TP=-1.5:LRA=11"]
    trim = []
    if duration:
        filters.append(f"afade=t=out:st={max(0.0, duration - 0.8):.3f}:d=0.8")
        trim = ["-t", f"{duration:.3f}"]
    args = [tool("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error", "-i", wav, *trim,
            "-af", ",".join(filters), "-ar", "44100", "-ac", "2",
            "-codec:a", "libmp3lame", "-b:a", settings.get("mp3_bitrate", "192k"), "-id3v2_version", "3"]
    for k, v in tags.items():
        if v:
            args += ["-metadata", f"{k}={v}"]
    args.append(mp3)
    cp = run_tool(args)
    if cp.returncode != 0 or not mp3.exists():
        raise ToolError(f"ffmpeg nie utworzył MP3:\n{cp.stderr_text[-2000:]}")
    return mp3


def media_duration(path: Path) -> float:
    """Długość nagrania w sekundach: ffmpeg dekoduje cały plik, więc to także sprawdzenie, że się odtwarza."""
    cp = run_tool([tool("ffmpeg"), "-hide_banner", "-nostats", "-i", path, "-f", "null", "-progress", "pipe:1", "-"])
    times = re.findall(r"out_time_us=(\d+)", cp.stdout_text)
    if cp.returncode != 0 or not times:
        raise ToolError(f"Nie udało się odczytać pliku audio:\n{cp.stderr_text[-2000:]}")
    return int(times[-1]) / 1e6
