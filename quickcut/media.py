"""ffprobe metadata, preview proxies (JPEG sequences) and a frame cache."""
from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections import OrderedDict

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QImage

from . import paths
from .model import AUDIO_EXTS, FPS, IMAGE_EXTS, is_image

PROXY_MAX = 960  # longest side of preview frames
STILL_MAX = 1920  # the same for images, which are a single frame
# Scale images with premultiplied alpha, or the (often black) colour stored in transparent
# pixels bleeds into the visible edge.
PREMULTIPLY = "format=gbrap,premultiply=inplace=1"
UNPREMULTIPLY = "unpremultiply=inplace=1"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

VIDEO_EXTS = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".gif")
MEDIA_EXTS = VIDEO_EXTS + IMAGE_EXTS + AUDIO_EXTS


def _pattern(exts) -> str:
    return " ".join(f"*{e}" for e in exts)


MEDIA_FILTER = (f"Videos, GIFs, images and audio ({_pattern(MEDIA_EXTS)});;"
                f"Videos and GIFs ({_pattern(VIDEO_EXTS)});;Images ({_pattern(IMAGE_EXTS)});;"
                f"Audio ({_pattern(AUDIO_EXTS)})")
# a video can be picked too, for its sound
AUDIO_FILTER = (f"Audio, or the sound of a video ({_pattern(AUDIO_EXTS + VIDEO_EXTS)});;"
                f"Audio ({_pattern(AUDIO_EXTS)})")

_EXE = ".exe" if sys.platform == "win32" else ""


def _bundle_dirs() -> list[str]:
    """Folders that may hold a bundled ffmpeg: next to the frozen exe, or in the package."""
    dirs = []
    if os.environ.get("QUICKCUT_FFMPEG_DIR"):
        dirs.append(os.environ["QUICKCUT_FFMPEG_DIR"])
    if getattr(sys, "frozen", False):
        dirs += [os.path.join(os.path.dirname(sys.executable), "ffmpeg"),
                 os.path.join(getattr(sys, "_MEIPASS", ""), "ffmpeg")]
    dirs.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ffmpeg"))
    return dirs


def find_tool(name: str) -> str | None:
    """Path to ffmpeg/ffprobe: the bundled copy first, then whatever is on PATH."""
    for d in _bundle_dirs():
        p = os.path.join(d, name + _EXE)
        if os.path.isfile(p):
            return p
    return shutil.which(name)


def ffmpeg_path() -> str:
    return find_tool("ffmpeg") or "ffmpeg"


def ffprobe_path() -> str:
    return find_tool("ffprobe") or "ffprobe"


def ffmpeg_ok() -> bool:
    return bool(find_tool("ffmpeg") and find_tool("ffprobe"))


def ffmpeg_version() -> str:
    try:
        out = subprocess.run([ffmpeg_path(), "-hide_banner", "-version"], capture_output=True,
                             text=True, creationflags=NO_WINDOW, timeout=10).stdout
        return out.splitlines()[0].replace("ffmpeg version ", "") if out else "unknown"
    except Exception:  # noqa: BLE001
        return "not found"


def probe(path: str) -> dict:
    """Return {w, h, frames} with frames measured in project fps (images: 1)."""
    if is_image(path):
        return _probe_image(path)
    out = subprocess.run(
        [ffprobe_path(), "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,duration:stream_side_data=rotation:format=duration",
         "-of", "json", path],
        capture_output=True, text=True, creationflags=NO_WINDOW, check=True,
    ).stdout
    d = json.loads(out)
    st = d["streams"][0]
    dur = st.get("duration") or d.get("format", {}).get("duration") or 0
    dur = float(dur) if dur not in ("N/A", None) else 0.0
    w, h = _upright(int(st["width"]), int(st["height"]), st.get("side_data_list", []))
    return {"w": w, "h": h, "frames": max(1, round(dur * FPS))}


def probe_audio(path: str) -> int | None:
    """Length in project frames of the file's first audio stream, or None without one."""
    r = subprocess.run(
        [ffprobe_path(), "-v", "warning", "-select_streams", "a:0",
         "-show_entries", "stream=duration:format=duration", "-of", "json", path],
        capture_output=True, text=True, errors="replace", creationflags=NO_WINDOW, check=True)
    d = json.loads(r.stdout)
    if not d.get("streams"):
        return None
    durs = [float(dur) for dur in (d["streams"][0].get("duration"),
                                   d.get("format", {}).get("duration"))
            if dur not in (None, "N/A")]
    # Raw .aac and some .mp3 files don't store their length. ffprobe then guesses it from the
    # bitrate, which can be off by half.
    if not durs or "Estimating duration" in r.stderr:
        durs = [_decoded_length(path) or (durs or [0])[0]]
    return max(1, round(durs[0] * FPS))


def _decoded_length(path: str) -> float | None:
    """Seconds of sound in a file, measured by decoding all of it."""
    out = subprocess.run(
        [ffmpeg_path(), "-v", "error", "-nostdin", "-i", path, "-map", "0:a:0", "-f", "null",
         "-progress", "pipe:1", "-"],
        capture_output=True, text=True, errors="replace", creationflags=NO_WINDOW).stdout
    times = re.findall(r"^out_time_us=(\d+)", out, re.M)
    return int(times[-1]) / 1e6 if times else None


def _upright(w: int, h: int, side_data: list[dict]) -> tuple[int, int]:
    """The size after ffmpeg turns a sideways recording or photo upright, which it does when
    decoding; ffprobe reports the size as stored."""
    turn = next((s["rotation"] for s in side_data if "rotation" in s), 0)
    return (h, w) if round(abs(turn)) % 180 == 90 else (w, h)


def _probe_image(path: str) -> dict:
    out = subprocess.run(
        [ffprobe_path(), "-v", "error", "-select_streams", "v:0", "-read_intervals", "%+#1",
         "-show_entries", "stream=width,height:frame=width:frame_side_data=rotation",
         "-of", "json", path],
        capture_output=True, text=True, creationflags=NO_WINDOW, check=True,
    ).stdout
    d = json.loads(out)
    st = d["streams"][0]
    w, h = int(st["width"]), int(st["height"])
    if not (w and h and d.get("frames")):
        raise RuntimeError("The image can't be decoded.")
    w, h = _upright(w, h, d["frames"][0].get("side_data_list", []))
    return {"w": w, "h": h, "frames": 1}


def _key(path: str) -> str:
    st = os.stat(path)
    raw = f"{os.path.abspath(path)}|{st.st_mtime_ns}|{st.st_size}|{PROXY_MAX}"
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


class ProxyInfo:
    def __init__(self, folder: str, count: int, w: int, h: int, ext: str = "jpg"):
        self.folder, self.count, self.w, self.h, self.ext = folder, count, w, h, ext

    def frame_path(self, i: int) -> str:
        i = min(max(i, 0), self.count - 1)
        return os.path.join(self.folder, f"{i:06d}.{self.ext}")


class _Signals(QObject):
    done = Signal(str, object)  # source path, ProxyInfo | Exception


class _Ffmpeg:
    """One ffmpeg run that another thread can stop. Kept apart from the QRunnable, which Qt
    deletes on its own schedule."""

    def __init__(self):
        self.proc: subprocess.Popen | None = None
        self.stopped = False

    def stop(self):
        self.stopped = True
        if self.proc:
            self.proc.kill()

    def run(self, args: list[str]):
        if self.stopped:
            return
        cmd = [ffmpeg_path(), *args]
        with subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                              errors="replace", creationflags=NO_WINDOW) as self.proc:
            if self.stopped:       # stop() may have come just before the process existed
                self.proc.kill()
            err = self.proc.communicate()[1]
        if self.proc.returncode:
            raise subprocess.CalledProcessError(self.proc.returncode, cmd, stderr=err)


class _ProxyJob(QRunnable):
    def __init__(self, path: str, folder: str, signals: _Signals):
        super().__init__()
        self.path, self.folder, self.signals = path, folder, signals
        self.ffmpeg = _Ffmpeg()

    def run(self):
        try:
            os.makedirs(self.folder, exist_ok=True)
            # images keep their transparency, so their one frame is a PNG
            still = is_image(self.path)
            ext, limit = ("png", STILL_MAX) if still else ("jpg", PROXY_MAX)
            frames = os.path.join(glob.escape(self.folder), f"*.{ext}")
            for f in glob.glob(frames):
                os.remove(f)
            scale = (f"scale='if(gte(iw,ih),min({limit},iw),-2)'"
                     f":'if(gte(iw,ih),-2,min({limit},ih))':flags=bicubic")
            chain, opts = f"fps={FPS},{scale}", ["-q:v", "3"]
            if still:
                chain, opts = f"{PREMULTIPLY},{scale},{UNPREMULTIPLY},format=rgba", ["-frames:v", "1"]
            self.ffmpeg.run(
                ["-v", "error", "-y", "-i", self.path,
                 "-vf", chain, *opts,
                 "-start_number", "0", os.path.join(self.folder, f"%06d.{ext}")])
            if self.ffmpeg.stopped:
                return
            count = len(glob.glob(frames))
            if count == 0:
                raise RuntimeError("ffmpeg produced no frames")
            img = QImage(os.path.join(self.folder, f"000000.{ext}"))
            info = {"count": count, "w": img.width(), "h": img.height(), "ext": ext}
            with open(os.path.join(self.folder, "info.json"), "w") as f:
                json.dump(info, f)
            self.signals.done.emit(self.path, ProxyInfo(self.folder, **info))
        except subprocess.CalledProcessError as e:
            if not self.ffmpeg.stopped:
                self.signals.done.emit(self.path, RuntimeError(e.stderr.strip()[-400:]))
        except Exception as e:  # noqa: BLE001
            self.signals.done.emit(self.path, e)


class ProxyManager(QObject):
    """Builds preview proxies in the background and serves decoded frames."""
    ready = Signal(str)          # source path
    failed = Signal(str, str)    # source path, message

    def __init__(self, cache_bytes: int = 600 * 1024 * 1024):
        super().__init__()
        self.infos: dict[str, ProxyInfo] = {}
        self.pending: set[str] = set()
        self.running: dict[str, _Ffmpeg] = {}
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(2)
        self.signals = _Signals()
        self.signals.done.connect(self._on_done)
        self.cache: OrderedDict[tuple, QImage] = OrderedDict()
        self.cache_bytes = 0
        self.cache_limit = cache_bytes

    def request(self, path: str):
        if path in self.infos or path in self.pending or not os.path.exists(path):
            return
        folder = os.path.join(paths.cache_dir(), _key(path))
        meta = os.path.join(folder, "info.json")
        if os.path.exists(meta):
            with open(meta) as f:
                self.infos[path] = ProxyInfo(folder, **json.load(f))
            try:
                os.utime(folder)   # mark as recently used, so cache pruning keeps it
            except OSError:
                pass
            self.ready.emit(path)
            return
        self.pending.add(path)
        job = _ProxyJob(path, folder, self.signals)
        self.running[path] = job.ffmpeg
        self.pool.start(job)

    def stop(self):
        """Abandon unfinished previews (they're rebuilt when needed), so the app can exit."""
        self.pool.clear()
        for ff in self.running.values():
            ff.stop()
        self.pool.waitForDone(5000)
        self.running.clear()
        self.pending.clear()

    def _on_done(self, path: str, result):
        self.pending.discard(path)
        self.running.pop(path, None)
        if isinstance(result, ProxyInfo):
            self.infos[path] = result
            self.ready.emit(path)
        else:
            self.failed.emit(path, str(result))

    def info(self, path: str) -> ProxyInfo | None:
        return self.infos.get(path)

    def folders_in_use(self) -> set[str]:
        return {i.folder for i in self.infos.values()}

    def forget(self):
        """Drop everything loaded (after the cache folder was cleared)."""
        self.infos.clear()
        self.cache.clear()
        self.cache_bytes = 0

    def frame(self, path: str, i: int) -> QImage | None:
        info = self.infos.get(path)
        if info is None:
            return None
        i = min(max(i, 0), info.count - 1)
        key = (path, i)
        img = self.cache.get(key)
        if img is not None:
            self.cache.move_to_end(key)
            return img
        img = QImage(info.frame_path(i))
        if img.isNull():
            return None
        self.cache[key] = img
        self.cache_bytes += img.sizeInBytes()
        while self.cache_bytes > self.cache_limit and len(self.cache) > 1:
            _, old = self.cache.popitem(last=False)
            self.cache_bytes -= old.sizeInBytes()
        return img
