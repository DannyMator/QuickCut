"""Sound in the editor: waveforms, peak measuring and preview playback.

The preview doesn't mix anything itself. ffmpeg renders the composition's sound with the same
filter graph as the export (export.audio_graph), and MixPlayer plays that file in step with
the playhead. After an edit it's rendered again in the background and swapped in."""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
from array import array
from dataclasses import replace
from typing import Callable

from PySide6.QtCore import QObject, QProcess, QRunnable, Qt, QThreadPool, QTimer, Signal

from . import paths
from .applog import log
from .export import RATE, SPF, build_mix_command
from .media import NO_WINDOW, _Ffmpeg, _key, _Signals, ffmpeg_path
from .model import FPS, MAX_DB, MIN_DB, Project

FRAME_BYTES = 4            # one 16-bit stereo sample
BUFFER_MS = 150            # sound handed to the device ahead of time
MAX_DRIFT_MS = 60          # further than this from the playhead: jump back in step
WAVE_PER_FRAME = 4         # waveform values per project frame
WAVE_RATE = 12000          # sample rate waveforms are measured at
NORMALIZE_DB = -1.0        # peak level "Normalize" aims for


# ---- waveforms ------------------------------------------------------------------
class _WaveJob(QRunnable):
    def __init__(self, path: str, folder: str, signals: _Signals):
        super().__init__()
        self.path, self.folder, self.signals = path, folder, signals
        self.ffmpeg = _Ffmpeg()

    def run(self):
        raw = os.path.join(self.folder, "wave.raw")
        try:
            os.makedirs(self.folder, exist_ok=True)
            self.ffmpeg.run(["-v", "error", "-y", "-i", self.path, "-map", "0:a:0",
                             "-af", f"aresample={WAVE_RATE}:async=1:first_pts=0",
                             "-ac", "1", "-f", "s16le", raw])
            if self.ffmpeg.stopped:
                return
            wave = bytearray()
            step = WAVE_RATE // (FPS * WAVE_PER_FRAME)
            with open(raw, "rb") as f:
                while chunk := f.read(step * 2 * 1200):
                    s = array("h", chunk[:len(chunk) // 2 * 2])
                    for i in range(0, len(s), step):
                        part = s[i:i + step]
                        wave.append(min(255, max(max(part), -min(part)) >> 7))
            with open(os.path.join(self.folder, "wave.bin"), "wb") as f:
                f.write(wave)
            self.signals.done.emit(self.path, bytes(wave))
        except subprocess.CalledProcessError as e:
            if not self.ffmpeg.stopped:
                self.signals.done.emit(self.path, RuntimeError(e.stderr.strip()[-400:]))
        except Exception as e:  # noqa: BLE001
            self.signals.done.emit(self.path, e)
        finally:
            try:
                os.remove(raw)
            except OSError:
                pass


class WaveManager(QObject):
    """Measures waveforms in the background and keeps them in the preview cache."""
    ready = Signal(str)          # source path

    def __init__(self):
        super().__init__()
        self.waves: dict[str, bytes] = {}      # one peak (0..255) per 1/WAVE_PER_FRAME frame
        self.folders: dict[str, str] = {}
        self.running: dict[str, _Ffmpeg] = {}
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(2)
        self.signals = _Signals()
        self.signals.done.connect(self._on_done)

    def request(self, path: str):
        if path in self.waves or path in self.running or not os.path.exists(path):
            return
        folder = os.path.join(paths.cache_dir(), _key(path) + "-wave")
        self.folders[path] = folder
        try:
            with open(os.path.join(folder, "wave.bin"), "rb") as f:
                self.waves[path] = f.read()
            os.utime(folder)     # mark as recently used, so cache pruning keeps it
        except OSError:
            if path not in self.waves:
                job = _WaveJob(path, folder, self.signals)
                self.running[path] = job.ffmpeg
                self.pool.start(job)
                return
        self.ready.emit(path)

    def _on_done(self, path: str, result):
        self.running.pop(path, None)
        if isinstance(result, bytes):
            self.waves[path] = result
        else:                    # only the drawing is missing, so no dialog
            log.warning("Waveform failed for %s: %s", path, result)
            self.waves[path] = b""
        self.ready.emit(path)

    def get(self, path: str) -> bytes:
        return self.waves.get(path, b"")

    def folders_in_use(self) -> set[str]:
        return set(self.folders.values())

    def forget(self):
        self.waves.clear()

    def stop(self):
        self.pool.clear()
        for ff in self.running.values():
            ff.stop()
        self.pool.waitForDone(5000)
        self.running.clear()


def peak_db(path: str, trim_in: int, trim_out: int) -> float | None:
    """Loudest sample in part of a file, in dB below full scale; None if it's silent."""
    err = subprocess.run(
        [ffmpeg_path(), "-hide_banner", "-nostats", "-nostdin", "-ss", f"{trim_in / FPS:.6f}",
         "-t", f"{(trim_out - trim_in) / FPS:.6f}", "-i", path, "-map", "0:a:0",
         "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True, text=True, errors="replace", creationflags=NO_WINDOW,
        check=True).stderr
    m = re.search(r"max_volume: (-?[\d.]+) dB", err)
    return float(m[1]) if m and float(m[1]) > -90 else None


def normalize_gain(peak: float) -> float:
    """Volume (dB) that brings a peak to NORMALIZE_DB."""
    return round(min(MAX_DB, max(MIN_DB, NORMALIZE_DB - peak)), 1)


# ---- playback ---------------------------------------------------------------------
def open_sink():
    """An output on the current default device, or None when there isn't one."""
    try:
        from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices
    except ImportError:
        log.exception("Qt Multimedia is missing, so there's no sound preview")
        return None
    device = QMediaDevices.defaultAudioOutput()
    fmt = QAudioFormat()
    fmt.setSampleRate(RATE)
    fmt.setChannelCount(2)
    fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    if device.isNull() or not device.isFormatSupported(fmt):
        log.warning("No usable audio output (%s)", device.description() or "none found")
        return None
    sink = QAudioSink(device, fmt)
    sink.setBufferSize(RATE * FRAME_BYTES * BUFFER_MS // 1000)
    return sink


class MixPlayer(QObject):
    """Plays the project's sound from the playhead, looping with the composition range."""
    failed = Signal(str)       # the mix couldn't be rendered
    output = Signal(bool)      # tried to open the audio output: did it work?

    def __init__(self, now: Callable[[], float], parent=None):
        """now: the playhead during playback, in frames (with fractions)."""
        super().__init__(parent)
        self.now = now
        self.playing = False
        self.level = 1.0           # preview loudness, 0..1; doesn't affect the export
        self.comp = (0, 1)         # composition in/out, frames
        self.wanted = None         # identifies the mix the project needs; None = silent
        self.args: list[str] = []
        self.proc: QProcess | None = None
        self.out, self.out_origin = "", 0      # what proc is writing
        self.dir: tempfile.TemporaryDirectory | None = None
        self.count = 0
        self.file = None           # the mix being played...
        self.origin = 0            # ...and the composition frame it starts at
        self.sink = self.io = None
        self.pos = 0               # next sample to hand over, counted from frame 0
        self.warm = False
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.setInterval(150)
        self.debounce.timeout.connect(self._render)
        self.warm_timer = QTimer(self)
        self.warm_timer.setSingleShot(True)
        self.warm_timer.timeout.connect(self._warm_up)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(20)
        self.timer.timeout.connect(self.pump)

    # ---- the mix ----------------------------------------------------------
    @property
    def pending(self) -> bool:
        return self.debounce.isActive() or self.proc is not None

    def update(self, p: Project):
        """Call after any edit; renders again only if the sound changed."""
        self.comp = (p.comp_in, max(p.comp_in + 1, p.comp_out))
        # a missing file shouldn't silence the rest
        there = {path: os.path.exists(path) for path in {c.path for c in p.tracks()}}
        p = replace(p, clips=[c for c in p.clips if there[c.path]],
                    audio=[c for c in p.audio if there[c.path]])
        args = build_mix_command(p, "")
        wanted = (self.comp, *args) if args else None
        if wanted == self.wanted:
            return
        self.wanted, self.args = wanted, args or []
        self._cancel()
        if args:
            self.debounce.start()
        else:
            self.debounce.stop()
            self._close_sink()
            self._load(None, 0)

    def _render(self):
        if self.dir is None:
            self.dir = tempfile.TemporaryDirectory(prefix="quickcut-mix-",
                                                   ignore_cleanup_errors=True)
        self.count += 1
        self.out = os.path.join(self.dir.name, f"{self.count}.pcm")
        self.out_origin = self.comp[0]
        self.proc = QProcess(self)
        self.proc.finished.connect(self._rendered)
        self.proc.start(self.args[0], self.args[1:-1] + [self.out])

    def _cancel(self):
        proc, self.proc = self.proc, None
        if proc:
            proc.finished.disconnect(self._rendered)
            proc.kill()
            proc.waitForFinished(2000)
            proc.deleteLater()
            _remove(self.out)

    def _rendered(self, code: int, _status):
        proc, self.proc = self.proc, None
        err = bytes(proc.readAllStandardError()).decode(errors="replace").strip()
        proc.deleteLater()
        if code != 0:
            log.warning("Sound preview failed: %s", err[-1000:])
            _remove(self.out)
            self.failed.emit(err[-400:])
            return
        self._load(self.out, self.out_origin)
        if self.playing and self.sink is None:
            self._open_sink()
        elif not self.warm:
            # the first start of the device can take over a second: not when pressing Play
            self.warm_timer.start()

    def _load(self, path: str | None, origin: int):
        if self.file:
            self.file.close()
            _remove(self.file.name)
        self.file, self.origin = open(path, "rb") if path else None, origin

    def _read(self, n: int) -> bytes:
        """The next n samples, wrapping from the composition's out to its in point."""
        first, last = (f * SPF for f in self.comp)
        out = bytearray()
        while n > 0:
            if not first <= self.pos < last:
                self.pos = first + (self.pos - first) % (last - first)
            k = min(n, last - self.pos)
            at = self.pos - self.origin * SPF
            data = b""
            if self.file and at >= 0:
                self.file.seek(at * FRAME_BYTES)
                data = self.file.read(k * FRAME_BYTES)
            out += data.ljust(k * FRAME_BYTES, b"\0")
            self.pos += k
            n -= k
        return bytes(out)

    # ---- the device -------------------------------------------------------
    def set_level(self, level: float):
        """0..1, as set on a slider."""
        self.level = level
        if self.sink:
            self.sink.setVolume(level ** 3)      # even steps to the ear

    def play(self):
        self.playing = True
        if self.file and self.sink is None:
            self._open_sink()

    def resync(self):
        """The playhead jumped: drop what was already handed over."""
        if self.sink:
            self._close_sink()
            self._open_sink()

    def stop(self):
        self.playing = False
        self._close_sink()

    def close(self):
        self.stop()
        self.debounce.stop()
        self.warm_timer.stop()
        self._cancel()
        self.wanted = None
        self._load(None, 0)
        if self.dir:
            self.dir.cleanup()
            self.dir = None

    def _warm_up(self):
        if not self.warm and not self.playing:
            self._open_sink()
            self._close_sink()

    def _open_sink(self):
        self.warm = True
        self.sink = open_sink()
        if self.sink is None:
            self.output.emit(False)
            return
        self.sink.setVolume(self.level ** 3)
        self.io = self.sink.start()
        if self.io is None:
            log.warning("The audio output didn't start: %s", self.sink.error())
            self._close_sink()
            self.output.emit(False)
            return
        self.output.emit(True)
        self.pos = round(self.now() * SPF)       # after start(), which may take a while
        if self.playing:
            self.pump()
            self.timer.start()

    def _close_sink(self):
        self.timer.stop()
        if self.sink:
            self.sink.reset()
            self.sink.deleteLater()
        self.sink = self.io = None

    def pump(self):
        """Keep the device's buffer full, in step with the playhead."""
        free = self.sink.bytesFree() // FRAME_BYTES
        queued = self.sink.bufferSize() // FRAME_BYTES - free
        length = (self.comp[1] - self.comp[0]) * SPF
        due = round(self.now() * SPF) + queued
        off = (self.pos - due + length // 2) % length - length // 2     # shortest way round
        if abs(off) > RATE * MAX_DRIFT_MS // 1000:
            self.pos = due
        if free > 0:
            self.io.write(self._read(free))


def _remove(path: str):
    try:
        os.remove(path)
    except OSError:
        pass
