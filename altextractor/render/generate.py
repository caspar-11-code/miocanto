"""Krok F + G potoku: generowanie plików wynikowych i kontrola końcowa."""
from __future__ import annotations

import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable

from ..core.form_expand import expand
from ..appinfo import APP_NAME
from ..core.i18n import tr
from ..core.model import VOICE_NAMES_PL, count_sounding_notes, file_word, iter_measures, output_basename
from ..core.performance import build_performance
from .audio import media_duration, midi_to_wav, wav_to_mp3
from .film import generate_films
from .lilypond_writer import compile_pdf, piece_to_ly
from .midi_writer import count_midi_notes, write_midi


class Cancelled(Exception):
    pass


def expected_note_count(piece: dict, settings: dict) -> int:
    ctxs = list(iter_measures(piece))
    order, _ = expand(piece, settings.get("repeats_on_ds"))
    total, in_tie = 0, False
    for i in order:
        n, in_tie = count_sounding_notes(ctxs[i].events, in_tie)
        total += n
    return total


def generate_outputs(piece: dict, out_dir: str | Path, settings: dict,
                     progress: Callable[[int, str], None] | None = None,
                     cancelled: Callable[[], bool] | None = None,
                     musicxml: bool | None = None) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    base = output_basename(piece)
    report = {"files": {}, "warnings": [], "checks": [], "ok": True, "expected": {}}

    def step(pct: int, msg: str) -> None:
        if cancelled and cancelled():
            raise Cancelled()
        if progress:
            progress(pct, msg)

    tags = {"title": piece.get("title", ""), "artist": APP_NAME, "album": piece.get("title", ""),
            "comment": tr(f"głos: {piece.get('voice', 'A')}")}

    # --- PDF
    step(5, "Składanie nut (PDF)…")
    pdf = out_dir / f"{base}_{file_word('nuty')}.pdf"
    res = compile_pdf(piece_to_ly(piece, settings), pdf)
    report["files"]["pdf"] = pdf if res["ok"] else None
    report["lilypond"] = {"warnings": res["warnings"], "errors": res["errors"]}
    if not res["ok"]:
        report["ok"] = False
        report["warnings"].append("LilyPond nie złożył PDF: " + "; ".join(res["errors"][:3]))
    barchecks = [w for w in res["warnings"] if "barcheck" in w.lower() or "kontrola taktu" in w.lower()]
    if barchecks:
        report["warnings"].append(f"PDF: {len(barchecks)} ostrzeżeń o złej długości taktu.")

    # --- MIDI (sam głos, tempo z nut, fermaty)
    step(25, "Zapisywanie MIDI…")
    plain = build_performance(piece, settings, 1.0, count_in=False, cues=False)
    report["warnings"] += plain.warnings
    mid = out_dir / f"{base}.mid"
    write_midi(plain, mid, settings, include=("voice",), title=piece.get("title", ""),
               voice_name=tr(VOICE_NAMES_PL.get(piece.get("voice", "A"), "Alt")))
    report["files"]["mid"] = mid

    # --- audio
    work = Path(tempfile.mkdtemp(prefix="altx_audio_"))

    def render(key: str, factor: float) -> tuple[str, Path, float]:
        perf = build_performance(piece, settings, factor)
        tmp_mid = work / f"{key}.mid"
        write_midi(perf, tmp_mid, settings, title=piece.get("title", ""))
        wav = midi_to_wav(tmp_mid, work / f"{key}.wav", settings)
        mp3 = out_dir / f"{base}_{file_word(key)}.mp3"
        wav_to_mp3(wav, mp3, settings, dict(tags, title=f"{tags['title']} ({file_word(key)})"), duration=perf.total_seconds)
        return key, mp3, perf.total_seconds

    try:
        step(35, "Nagrania MP3 (w tempie i wolne)…")
        # dwa niezależne procesy FluidSynth/ffmpeg naraz – krótszy czas generowania
        with ThreadPoolExecutor(max_workers=2) as pool:
            futs = [pool.submit(render, "tempo", 1.0),
                    pool.submit(render, "wolno", float(settings.get("slow_factor", 0.7)))]
            for k, fut in enumerate(as_completed(futs)):
                key, mp3, secs = fut.result()
                report["files"][key] = mp3
                report["expected"][key] = secs
                step(50 + 10 * k, "Nagranie gotowe")
    finally:
        shutil.rmtree(work, ignore_errors=True)

    # --- filmy na telefon: nuty i nagranie w jednym pliku
    if settings.get("phone_film", True):
        step(65, "Filmy na telefon (nuty i nagranie razem)…")
        try:
            for key, mp4 in generate_films(piece, out_dir, settings, report["files"]).items():
                report["files"][key] = mp4
                report["expected"][key] = report["expected"]["wolno" if key.endswith("wolno") else "tempo"]
        except Exception as exc:  # dodatek: nagrania i nuty są już gotowe
            report["warnings"].append(f"Film na telefon nie powstał: {exc}")

    # --- MusicXML (opcjonalnie)
    if musicxml if musicxml is not None else settings.get("export_musicxml", True):
        try:
            from ..core.musicxml_io import piece_to_musicxml
            step(92, "Zapisywanie MusicXML…")
            mx = out_dir / f"{base}.musicxml"
            piece_to_musicxml(piece, mx)
            report["files"]["musicxml"] = mx
        except Exception as exc:  # opcjonalny plik – nie przerywa
            report["warnings"].append(f"MusicXML nie został zapisany: {exc}")

    # --- kontrola końcowa
    step(96, "Kontrola końcowa…")
    for k, p in report["files"].items():
        ok = bool(p) and Path(p).exists() and Path(p).stat().st_size > 0
        report["checks"].append((f"plik {k}", ok, str(p) if p else "brak"))
        report["ok"] &= ok
    for k in ("tempo", "wolno", "film", "film_wolno"):
        p = report["files"].get(k)
        if p and Path(p).exists():
            got = media_duration(Path(p))
            exp = report["expected"][k]
            ok = abs(got - exp) <= 1.0
            report["checks"].append((f"długość nagrania {k}", ok, f"{got:.1f} s (oczekiwano {exp:.1f} s)"))
            report["ok"] &= ok
    want = expected_note_count(piece, settings)
    got_n = count_midi_notes(mid, 0)
    ok = want == got_n
    report["checks"].append(("liczba nut MIDI", ok, f"{got_n} (oczekiwano {want})"))
    report["ok"] &= ok
    step(100, "Gotowe")
    return report
