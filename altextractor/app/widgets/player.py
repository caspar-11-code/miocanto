"""Odtwarzacz w kroku „Sprawdź”: FluidSynth → WAV (w tle) + QMediaPlayer; kursor na nutach, pętla taktu, tempo."""
from __future__ import annotations

import bisect
import shutil
import tempfile
from fractions import Fraction
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl, Qt, Signal
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QPushButton, QSlider, QWidget

from ...core.i18n import tr
from ...core.model import iter_measures, measure_label
from ..sounds import set_sound, sound_combo
from ..worker import Runner, Task

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    HAVE_MM = True
except Exception:  # noqa: BLE001
    HAVE_MM = False


def render_wav(piece: dict, settings: dict, factor: float, cues: bool, out_dir: Path,
               progress=None, cancelled=None):
    from ...core.performance import build_performance
    from ...render.audio import midi_to_wav
    from ...render.midi_writer import write_midi
    if progress:
        progress(10, tr("Przygotowanie odsłuchu…"))
    perf = build_performance(piece, settings, factor, count_in=False, cues=cues)
    mid = out_dir / f"podglad_{int(factor * 100)}_{int(cues)}.mid"
    write_midi(perf, mid, settings, include=("voice", "cue", "tick") if cues else ("voice",))
    wav = midi_to_wav(mid, mid.with_suffix(".wav"), settings)
    return perf, wav


class PlayerBar(QWidget):
    cursorMoved = Signal(int, int)      # takt, zdarzenie (-1, -1 = brak)
    message = Signal(str)
    soundChanged = Signal(str)          # wybrane brzmienie (klucz voice_sound)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.piece: dict | None = None
        self.settings: dict = {}
        self.dirty = True
        self.perf = None
        self.wav: Path | None = None
        self.key = None
        self.loop_range: tuple[float, float] | None = None
        self.start_measure: int | None = None
        self.runner = Runner(self)
        self.tmp = Path(tempfile.mkdtemp(prefix="altx_play_"))
        self._voice_starts: list[float] = []
        self._ctx = []

        self.play_btn = QPushButton(tr("▶  Odtwórz"))
        self.play_btn.setMinimumWidth(120)
        self.stop_btn = QPushButton("■")
        self.stop_btn.setFixedWidth(40)
        self.loop = QCheckBox(tr("Powtarzaj takt"))
        self.loop.setToolTip(tr("Zaznaczony takt gra w kółko"))
        self.cues = QCheckBox(tr("Inne głosy"))
        self.cues.setChecked(True)
        self.cues.setToolTip(tr("W pauzach słychać cicho inne głosy"))
        self.tempo = QSlider(Qt.Horizontal)
        self.tempo.setRange(40, 130)
        self.tempo.setValue(100)
        self.tempo.setFixedWidth(130)
        self.tempo.setToolTip(tr("Tempo odsłuchu"))
        self.tempo_lbl = QLabel("100%")
        self.tempo_lbl.setFixedWidth(42)
        self.pos_lbl = QLabel("")
        self.pos_lbl.setProperty("muted", True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        self.sound = sound_combo(None)
        self.sound.currentIndexChanged.connect(self._sound_picked)
        for w in (self.play_btn, self.stop_btn, self.loop, self.cues, QLabel(tr("Brzmienie:")), self.sound,
                  QLabel(tr("Tempo:")), self.tempo, self.tempo_lbl):
            lay.addWidget(w)
        lay.addStretch(1)
        lay.addWidget(self.pos_lbl)

        self.play_btn.clicked.connect(self.toggle)
        self.stop_btn.clicked.connect(self.stop)
        self.tempo.valueChanged.connect(lambda v: (self.tempo_lbl.setText(f"{v}%"), self._invalidate()))
        self.tempo.sliderReleased.connect(self._invalidate)
        self.cues.toggled.connect(self._invalidate)
        self.loop.toggled.connect(self._update_loop)

        if HAVE_MM:
            self.player = QMediaPlayer(self)
            self.audio = QAudioOutput(self)
            self.audio.setVolume(0.9)
            self.player.setAudioOutput(self.audio)
            self.player.playbackStateChanged.connect(self._state)
            self.player.mediaStatusChanged.connect(self._media_status)
        else:
            self.player = None
            self.play_btn.setEnabled(False)
            self.play_btn.setToolTip(tr("Brak modułu QtMultimedia"))
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self._tick)
        self._pending_play = False

    # ------------------------------------------------------------------ dane
    def set_piece(self, piece: dict | None, settings: dict) -> None:
        self.stop()
        self.piece, self.settings = piece, dict(settings)
        set_sound(self.sound, self.settings.get("voice_sound"))
        self._invalidate()

    def set_sound(self, key: str) -> None:
        self.settings["voice_sound"] = key
        set_sound(self.sound, key)
        self._invalidate()

    def _sound_picked(self, _i: int) -> None:
        key = self.sound.currentData()
        self.settings["voice_sound"] = key
        self._invalidate()
        self.soundChanged.emit(key)

    def piece_changed(self) -> None:
        self._invalidate()

    def _invalidate(self, *a) -> None:
        self.dirty = True
        if self.player and self.player.playbackState() == QMediaPlayer.PlayingState:
            self.stop()

    def set_selected_measure(self, mi: int) -> None:
        self.start_measure = mi
        self._update_loop()

    # ------------------------------------------------------------------ odtwarzanie
    def toggle(self) -> None:
        if not self.player or not self.piece:
            return
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
            return
        if self.dirty or self.wav is None:
            self._render_then_play()
            return
        if self.player.playbackState() == QMediaPlayer.StoppedState and self.start_measure is not None:
            self.player.setPosition(int(self._measure_seconds(self.start_measure)[0] * 1000))
        self.player.play()

    def _render_then_play(self) -> None:
        if self.runner.busy():
            return
        self.play_btn.setEnabled(False)
        self.play_btn.setText(tr("Przygotowuję…"))
        factor = self.tempo.value() / 100.0
        task = Task(render_wav, self.piece, self.settings, factor, self.cues.isChecked(), self.tmp)
        self.runner.start(task, self._rendered, self._render_failed)

    def _rendered(self, res) -> None:
        self.perf, self.wav = res
        self.dirty = False
        self._ctx = list(iter_measures(self.piece))
        self.play_btn.setEnabled(True)
        self.play_btn.setText(tr("▶  Odtwórz"))
        self.player.setSource(QUrl())
        self.player.setSource(QUrl.fromLocalFile(str(self.wav)))
        self._update_loop()
        self._pending_play = True

    def _media_status(self, st) -> None:
        if self._pending_play and st in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia):
            self._pending_play = False
            if self.start_measure is not None:
                self.player.setPosition(int(self._measure_seconds(self.start_measure)[0] * 1000))
            self.player.play()
        elif st == QMediaPlayer.InvalidMedia:
            self.message.emit(tr("Nie udało się odtworzyć dźwięku."))

    def _render_failed(self, msg: str, detail: str) -> None:
        self.play_btn.setEnabled(True)
        self.play_btn.setText(tr("▶  Odtwórz"))
        self.message.emit(tr(f"Odsłuch niemożliwy: {msg}"))

    def stop(self) -> None:
        if self.player:
            self.player.stop()
        self.cursorMoved.emit(-1, -1)

    def _state(self, st) -> None:
        playing = st == QMediaPlayer.PlayingState
        self.play_btn.setText(tr("⏸  Pauza") if playing else tr("▶  Odtwórz"))
        if playing:
            self.timer.start()
        else:
            self.timer.stop()
            if st == QMediaPlayer.StoppedState:
                self.cursorMoved.emit(-1, -1)

    # ------------------------------------------------------------------ kursor / pętla
    def _measure_seconds(self, mi: int) -> tuple[float, float]:
        if not self.perf:
            return 0.0, 0.0
        starts = self.perf.measure_starts
        for k, (b, m) in enumerate(starts):
            if m == mi:
                end_b = starts[k + 1][0] if k + 1 < len(starts) else self.perf.end_beat
                return self.perf.seconds_at(b), self.perf.seconds_at(end_b)
        return 0.0, 0.0

    def _update_loop(self, *a) -> None:
        if self.loop.isChecked() and self.start_measure is not None and self.perf:
            self.loop_range = self._measure_seconds(self.start_measure)
        else:
            self.loop_range = None

    def _tick(self) -> None:
        if not self.perf or not self.player:
            return
        sec = self.player.position() / 1000.0
        if self.loop_range and sec >= self.loop_range[1] - 0.02:
            self.player.setPosition(int(self.loop_range[0] * 1000))
            return
        beat = self.perf.beat_at_seconds(sec)
        starts = self.perf.measure_starts
        k = bisect.bisect_right([b for b, _ in starts], beat) - 1
        if k < 0:
            return
        b0, mi = starts[k]
        off = Fraction(beat - b0).limit_denominator(96)
        acc = Fraction(0)
        ei = 0
        evs = self._ctx[mi].events if mi < len(self._ctx) else []
        for j, e in enumerate(evs):
            if acc + e.dur > off:
                ei = j
                break
            acc += e.dur
            ei = j
        self.cursorMoved.emit(mi, ei)
        tot = self.perf.total_seconds
        self.pos_lbl.setText(tr(f"takt {measure_label(self._ctx[mi].meas.get('n'))}   "
                             f"{int(sec // 60)}:{int(sec % 60):02d} / {int(tot // 60)}:{int(tot % 60):02d}"))

    def shutdown(self) -> None:
        self.stop()
        self.runner.shutdown()
        shutil.rmtree(self.tmp, ignore_errors=True)
