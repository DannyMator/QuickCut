"""Update from inside QuickCut: download the new installer, check it, and hand over to it.

A running program can't replace its own files on Windows, so QuickCut closes, the installer
runs with just a progress window (see [Code] in packaging/quickcut.iss), waits until every
QuickCut process has exited, installs over the old version and reopens the project.

Only for copies put there by the installer; anything else gets the browser download."""
from __future__ import annotations

import glob
import hashlib
import os
import re
import subprocess
import sys
import threading
import urllib.request

from PySide6.QtCore import QObject, Signal

from . import __version__, paths
from .updates import Update, is_newer, ssl_context

MUTEX = "QuickCut.Running"      # the installer waits for this name too
CHUNK = 256 * 1024
_UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
_SETUP = re.compile(r"QuickCut-Setup-(\d+\.\d+\.\d+)\.exe$")


# ---- is this an installed copy? ---------------------------------------------
def install_scope(app_dir: str | None = None) -> str | None:
    """The installer switch matching how this copy was installed, or None if it wasn't."""
    if sys.platform != "win32":
        return None
    if app_dir is None:
        if not getattr(sys, "frozen", False):
            return None
        app_dir = os.path.dirname(sys.executable)
    import winreg
    want = os.path.normcase(os.path.realpath(app_dir))
    for root, switch in ((winreg.HKEY_CURRENT_USER, "/CURRENTUSER"),
                         (winreg.HKEY_LOCAL_MACHINE, "/ALLUSERS")):
        try:
            with winreg.OpenKey(root, _UNINSTALL) as key:
                names = [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
        except OSError:
            continue
        for name in names:
            if not name.endswith("_is1"):      # Inno Setup's suffix
                continue
            try:
                with winreg.OpenKey(root, f"{_UNINSTALL}\\{name}") as key:
                    where = str(winreg.QueryValueEx(key, "InstallLocation")[0])
            except OSError:
                continue
            if where and os.path.normcase(os.path.realpath(where)) == want:
                return switch
    return None


def can_install(up: Update) -> bool:
    return bool(re.fullmatch(r"[0-9a-f]{64}", up.sha256.lower())
                and up.url.startswith(("https://", "file:")) and install_scope())


# ---- downloaded installers ----------------------------------------------------
def updates_dir() -> str:
    d = os.path.join(paths.data_dir(), "updates")
    os.makedirs(d, exist_ok=True)
    return d


def setup_path(up: Update) -> str:
    return os.path.join(updates_dir(), f"QuickCut-Setup-{up.version}.exe")


def _sha256(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def is_downloaded(up: Update) -> bool:
    """The complete, unaltered installer for this update is on disk."""
    try:
        return _sha256(setup_path(up)) == up.sha256.lower()
    except OSError:
        return False


def clean_up():
    """Delete installers that are no longer an upgrade, and unfinished downloads."""
    for path in glob.glob(os.path.join(glob.escape(updates_dir()), "QuickCut-Setup-*")):
        m = _SETUP.search(path)
        if not (m and is_newer(m.group(1), __version__)):
            try:
                os.remove(path)
            except OSError:
                pass


class Downloader(QObject):
    """Downloads and verifies one installer on a worker thread; signals arrive on the GUI
    thread. A cancelled download emits nothing."""
    progress = Signal(int)      # percent, -1 when the size is unknown
    done = Signal()
    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cancel: threading.Event | None = None    # set while a download runs

    @property
    def busy(self) -> bool:
        return self._cancel is not None

    def start(self, up: Update):
        if self.busy:
            return
        self._cancel = threading.Event()
        threading.Thread(target=self._run, args=(up, self._cancel), daemon=True,
                         name="update-download").start()

    def cancel(self):
        if self._cancel:
            self._cancel.set()
            self._cancel = None

    def _run(self, up: Update, cancel: threading.Event):
        error = None
        try:
            self._download(up, cancel)
        except Exception as e:  # noqa: BLE001  (network, disk, checksum...)
            error = str(e) or e.__class__.__name__
        if cancel.is_set() or self._cancel is not cancel:
            return
        self._cancel = None
        if error is None:
            self.done.emit()
        else:
            self.failed.emit(error)

    def _download(self, up: Update, cancel: threading.Event):
        part = f"{setup_path(up)}.{os.getpid()}-{threading.get_ident()}.part"
        req = urllib.request.Request(up.url, headers={"User-Agent": f"QuickCut/{__version__}"})
        ctx = ssl_context() if up.url.startswith("https:") else None
        try:
            digest, got, shown = hashlib.sha256(), 0, None
            with urllib.request.urlopen(req, timeout=30, context=ctx) as r, \
                    open(part, "wb") as f:  # noqa: S310
                total = int(r.headers.get("Content-Length") or 0)
                while chunk := r.read(CHUNK):
                    if cancel.is_set():
                        return
                    f.write(chunk)
                    digest.update(chunk)
                    got += len(chunk)
                    percent = min(100, got * 100 // total) if total else -1
                    if percent != shown:
                        shown = percent
                        self.progress.emit(percent)
            if total and got < total:
                raise RuntimeError("The connection closed before the download finished.")
            if digest.hexdigest() != up.sha256.lower():
                raise RuntimeError("The downloaded file is damaged (its checksum doesn't match).")
            if not cancel.is_set():
                os.replace(part, setup_path(up))
        finally:
            try:
                os.remove(part)
            except OSError:
                pass


# ---- other running copies -----------------------------------------------------
class RunningMark:
    """A named mutex held while QuickCut runs. Windows drops it when the process ends."""

    def __init__(self, name: str = MUTEX):
        self.name, self.handle = name, None

    def hold(self) -> bool:
        """Returns whether another process already holds it."""
        if sys.platform != "win32":
            return False
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateMutexW.restype = ctypes.c_void_p
        handle = k.CreateMutexW(None, False, self.name)
        existed = ctypes.get_last_error() == 183      # ERROR_ALREADY_EXISTS
        self.release()
        self.handle = handle
        return existed

    def release(self):
        if self.handle:
            import ctypes
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(self.handle))
            self.handle = None

    def others(self) -> bool:
        """Is another QuickCut running?"""
        self.release()
        return self.hold()


running = RunningMark()


# ---- handing over ---------------------------------------------------------------
def setup_command(setup: str, scope: str, reopen: bool, project: str | None) -> list[str]:
    cmd = [setup, "/SILENT", "/NOCANCEL", "/NORESTART", "/SP-", scope, "/UPDATE=1"]
    if reopen:
        cmd.append("/REOPEN=1")
        if project:
            cmd.append(f"/PROJECT={project}")
    return cmd


def launch(up: Update, reopen: bool, project: str | None = None):
    """Start the installer. QuickCut must exit right after: the installer waits for that."""
    scope = install_scope()
    if not scope:
        raise RuntimeError("This copy of QuickCut wasn't installed with the installer.")
    if not is_downloaded(up):     # it may have been on disk for a while
        raise RuntimeError("The downloaded update is missing or damaged.")
    # The installer (and the QuickCut it opens) must not inherit this process's private
    # runtime: PyInstaller points Qt, Python and the DLL search at the folder being replaced.
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("_PYI", "_MEI", "QT_", "QML", "PYTHON"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    if getattr(sys, "frozen", False):
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    subprocess.Popen(setup_command(setup_path(up), scope, reopen, project),
                     cwd=updates_dir(), env=env, close_fds=True)
