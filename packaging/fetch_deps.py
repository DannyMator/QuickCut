"""Download and unpack the third-party files the installer bundles (pinned in deps.json).

  python packaging/fetch_deps.py            -> build/deps/ffmpeg/  (exe + dll + LICENSE)
                                               build/deps/licenses/

Downloads are cached in build/downloads and verified against the SHA-256 in deps.json.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DOWNLOADS = os.path.join(ROOT, "build", "downloads")
DEPS = os.path.join(ROOT, "build", "deps")

# Only what QuickCut runs; ffplay (and its SDL dll) isn't needed.
FFMPEG_SKIP = {"ffplay.exe", "sdl2.dll", "sdl3.dll"}


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _from_mirror(mirror: dict, name: str) -> bool:
    """Fetch an asset from our own GitHub release with the gh CLI (works for the private
    repo locally when logged in, and in CI with GH_TOKEN). True if it worked."""
    gh = shutil.which("gh")
    if not gh:
        return False
    print(f"downloading {name} from {mirror['repo']} release {mirror['tag']}")
    r = subprocess.run([gh, "release", "download", mirror["tag"], "--repo", mirror["repo"],
                        "--pattern", name, "--dir", DOWNLOADS, "--clobber"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(f"  mirror failed: {r.stderr.strip()[-300:]}")
    return r.returncode == 0


def download(url: str, expected: str | None, mirror: dict | None = None) -> str:
    os.makedirs(DOWNLOADS, exist_ok=True)
    name = url.rsplit("/", 1)[-1]
    path = os.path.join(DOWNLOADS, name)

    def ok() -> bool:
        return os.path.exists(path) and (expected is None or sha256(path) == expected)

    if not ok() and mirror:
        _from_mirror(mirror, name)
    if not ok():
        print(f"downloading {url}")
        tmp = path + ".part"
        req = urllib.request.Request(url, headers={"User-Agent": "quickcut-build"})
        with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f)
        os.replace(tmp, path)
    got = sha256(path)
    if expected and got != expected:
        os.remove(path)
        sys.exit(f"checksum mismatch for {url}\n expected {expected}\n got      {got}")
    if not expected:
        print(f"  (no checksum pinned yet; sha256 = {got})")
    return path


def fetch_ffmpeg(spec: dict):
    z = download(spec["url"], spec["sha256"], spec.get("mirror"))
    out = os.path.join(DEPS, "ffmpeg")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    with zipfile.ZipFile(z) as zf:
        for name in zf.namelist():
            parts = name.split("/")
            base = parts[-1]
            if len(parts) >= 3 and parts[-2] == "bin" and base and base.lower() not in FFMPEG_SKIP:
                with zf.open(name) as src, open(os.path.join(out, base), "wb") as dst:
                    shutil.copyfileobj(src, dst)
            elif len(parts) == 2 and base.upper().startswith("LICENSE"):
                with zf.open(name) as src, open(os.path.join(out, "LICENSE.txt"), "wb") as dst:
                    shutil.copyfileobj(src, dst)
    if not os.path.exists(os.path.join(out, "ffmpeg.exe")) or \
            not os.path.exists(os.path.join(out, "ffprobe.exe")):
        sys.exit("ffmpeg.exe / ffprobe.exe missing from the archive")
    size = sum(os.path.getsize(os.path.join(out, f)) for f in os.listdir(out))
    print(f"ffmpeg {spec['version']}: {len(os.listdir(out))} files, {size / 2**20:.0f} MB")


def fetch_licenses(spec: dict):
    out = os.path.join(DEPS, "licenses")
    os.makedirs(out, exist_ok=True)
    shutil.copy(download(spec["url"], spec["sha256"]), os.path.join(out, "LGPL-3.0.txt"))


NOTICES = """QuickCut {version}: third-party software
==============================================

QuickCut itself is proprietary (see LICENSE.txt). It includes the following
third-party components, each under its own license.

FFmpeg {ff_version}  (folder: _internal\\ffmpeg)
  Build:   {ff_build}
  License: GNU General Public License v3 (this build includes GPL parts such as x264)
           Full text: _internal\\ffmpeg\\LICENSE.txt
  Source:  {ff_source}
           Build scripts: {ff_scripts}
  QuickCut runs ffmpeg.exe / ffprobe.exe as separate programs and does not link to them.
  You may replace the files in _internal\\ffmpeg with another FFmpeg build.

Qt for Python (PySide6) {pyside}  and  Qt {qt}
  License: GNU Lesser General Public License v3 (text: licenses\\LGPL-3.0.txt)
  Source:  https://code.qt.io/cgit/pyside/pyside-setup.git/  and  https://download.qt.io/
  The Qt libraries are separate DLLs in _internal\\PySide6 and can be replaced.

Python {python}
  License: Python Software Foundation License
           https://docs.python.org/3/license.html

Microsoft Visual C++ runtime (VCRUNTIME140*.dll, MSVCP140*.dll)
  Redistributed under the Microsoft Visual Studio redistribution terms.
"""


def write_notices(deps: dict):
    import platform

    import PySide6
    from PySide6 import QtCore
    sys.path.insert(0, ROOT)
    from quickcut import __version__
    ff = deps["ffmpeg"]
    text = NOTICES.format(version=__version__, ff_version=ff["version"], ff_build=ff["build"],
                          ff_source=ff["source"], ff_scripts=ff["build_scripts"],
                          pyside=PySide6.__version__, qt=QtCore.qVersion(),
                          python=platform.python_version())
    out = os.path.join(DEPS, "licenses", "THIRD-PARTY-NOTICES.txt")
    with open(out, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(text)


def main():
    with open(os.path.join(HERE, "deps.json"), encoding="utf-8") as f:
        deps = json.load(f)
    fetch_ffmpeg(deps["ffmpeg"])
    fetch_licenses(deps["lgpl3"])
    write_notices(deps)
    print("deps ready in", DEPS)


if __name__ == "__main__":
    main()
