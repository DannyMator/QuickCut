"""ffprobe metadata, preview proxies (JPEG sequences) and a frame cache."""
from __future__ import annotations

import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections import OrderedDict

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QImage

from . import paths
from .model import FPS

PROXY_MAX = 960  # longest side of preview frames
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

VIDEO_FILTER = "Video / GIF (*.mp4 *.mov *.m4v *.webm *.mkv *.avi *.gif)"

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
    """Return {w, h, frames} with frames measured in project fps."""
    out = subprocess.run(
        [ffprobe_path(), "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,duration:format=duration",
         "-of", "json", path],
        capture_output=True, text=True, creationflags=NO_WINDOW, check=True,
    ).stdout
    d = json.loads(out)
    st = d["streams"][0]
    dur = st.get("duration") or d.get("format", {}).get("duration") or 0
    dur = float(dur) if dur not in ("N/A", None) else 0.0
    return {"w": int(st["width"]), "h": int(st["height"]),
            "frames": max(1, round(dur * FPS))}


def _key(path: str) -> str:
    st = os.stat(path)
    raw = f"{os.path.abspath(path)}|{st.st_mtime_ns}|{st.st_size}|{PROXY_MAX}"
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


class ProxyInfo:
    def __init__(self, folder: str, count: int, w: int, h: int):
        self.folder, self.count, self.w, self.h = folder, count, w, h

    def frame_path(self, i: int) -> str:
        i = min(max(i, 0), self.count - 1)
        return os.path.join(self.folder, f"{i:06d}.jpg")


class _Signals(QObject):
    done = Signal(str, object)  # source path, ProxyInfo | Exception


class _ProxyJob(QRunnable):
    def __init__(self, path: str, folder: str, signals: _Signals):
        super().__init__()
        self.path, self.folder, self.signals = path, folder, signals

    def run(self):
        try:
            os.makedirs(self.folder, exist_ok=True)
            for f in glob.glob(os.path.join(self.folder, "*.jpg")):
                os.remove(f)
            scale = (f"scale='if(gte(iw,ih),min({PROXY_MAX},iw),-2)'"
                     f":'if(gte(iw,ih),-2,min({PROXY_MAX},ih))':flags=bicubic")
            subprocess.run(
                [ffmpeg_path(), "-v", "error", "-y", "-i", self.path,
                 "-vf", f"fps={FPS},{scale}", "-q:v", "3",
                 "-start_number", "0", os.path.join(self.folder, "%06d.jpg")],
                capture_output=True, text=True, creationflags=NO_WINDOW, check=True,
            )
            count = len(glob.glob(os.path.join(self.folder, "*.jpg")))
            if count == 0:
                raise RuntimeError("ffmpeg produced no frames")
            img = QImage(os.path.join(self.folder, "000000.jpg"))
            info = {"count": count, "w": img.width(), "h": img.height()}
            with open(os.path.join(self.folder, "info.json"), "w") as f:
                json.dump(info, f)
            self.signals.done.emit(self.path, ProxyInfo(self.folder, **info))
        except subprocess.CalledProcessError as e:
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
        self.pool.start(_ProxyJob(path, folder, self.signals))

    def _on_done(self, path: str, result):
        self.pending.discard(path)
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
