"""Shared fixtures. Test clips are generated with ffmpeg, so no real footage is needed."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Keep tests away from the real %LOCALAPPDATA%\QuickCut, registry settings and logs.
os.environ["QUICKCUT_DATA_DIR"] = tempfile.mkdtemp(prefix="quickcut-test-")
# No network: the startup update check stays off unless a test points it somewhere.
os.environ["QUICKCUT_UPDATE_URL"] = "off"

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def pytest_collection_modifyitems(config, items):
    if HAVE_FFMPEG:
        return
    skip = pytest.mark.skip(reason="ffmpeg/ffprobe not on PATH")
    for item in items:
        if "ffmpeg" in item.keywords:
            item.add_marker(skip)


def run_ffmpeg(*args: str):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


@pytest.fixture(scope="session")
def media(tmp_path_factory):
    """Small synthetic clips:
    - mp4: 320x240, 30 fps, 90 frames (3 s), colourful test pattern (never black)
    - gif: 200x120, 43 frames at 30 fps -> GIF delays of 30/40 ms, which don't line up
      with 1/30 s (this is what used to drop a frame at loop seams)
    """
    if not HAVE_FFMPEG:
        pytest.skip("ffmpeg/ffprobe not on PATH")
    # brackets, accents and spaces, like real project folders ("[DONE] Lotus 3D Hero VFX")
    d = tmp_path_factory.mktemp("media") / "[DONE] Lotús ação clips"
    d.mkdir()
    mp4 = d / "pattern ç.mp4"
    gif = d / "loop [v2].gif"
    run_ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=3",
               "-c:v", "libx264", "-pix_fmt", "yuv420p", str(mp4))
    run_ffmpeg("-f", "lavfi", "-i", "testsrc2=size=200x120:rate=30",
               "-frames:v", "43", str(gif))
    return {"mp4": str(mp4), "gif": str(gif), "dir": d}


class FakeSink:
    """An audio output that keeps what it's given. `play(n)` pretends n bytes were heard."""

    def __init__(self):
        self.data, self.queued, self.volume = bytearray(), 0, None

    def bufferSize(self):
        return 28800

    def bytesFree(self):
        return self.bufferSize() - self.queued

    def setVolume(self, v):
        self.volume = v

    def start(self):
        return self

    def write(self, data):
        self.data += data
        self.queued += len(data)

    def play(self, n):
        self.queued -= n

    def reset(self):
        self.queued = 0

    def deleteLater(self):
        pass


@pytest.fixture(autouse=True)
def sinks(monkeypatch):
    """Tests make no noise and don't need a sound card. Lists the outputs opened."""
    from quickcut import audio
    opened = []

    def open_sink():
        opened.append(FakeSink())
        return opened[-1]

    monkeypatch.setattr(audio, "open_sink", open_sink)
    return opened


def frame_count(path: str) -> int:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0",
         "-show_entries", "stream=nb_read_frames", "-of", "json", path],
        capture_output=True, text=True, check=True).stdout
    return int(json.loads(out)["streams"][0]["nb_read_frames"])


def region_luma(path: str, w: int, h: int, x: int, y: int) -> list[float]:
    """Average luma (YAVG, 16..235) of a region, for every frame of a video."""
    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-vf",
         f"crop={w}:{h}:{x}:{y},signalstats,"
         "metadata=print:key=lavfi.signalstats.YAVG:file=-", "-f", "null", "-"],
        capture_output=True, text=True, check=True).stdout
    return [float(line.split("=", 1)[1]) for line in out.splitlines()
            if "YAVG=" in line]


@pytest.fixture
def render(tmp_path):
    """Render a Project with the real export command and return the output path."""
    from quickcut.export import build_command

    def _render(project, name="out.mp4"):
        out = str(tmp_path / name)
        args, script, total = build_command(project, out)
        try:
            r = subprocess.run(args, capture_output=True, text=True)
        finally:
            os.remove(script)
        assert r.returncode == 0, r.stderr[-2000:]
        return out, total

    return _render
