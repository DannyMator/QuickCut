"""Updating from inside the app: download, checks, update bar and the hand-over to Setup.
tools/test_upgrade.py does the real thing with two installed builds."""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from quickcut import __version__, selfupdate, updates
from test_updates import bare_window, file_url, wait_for, write_manifest  # noqa: F401

pytestmark = pytest.mark.gui
DATA = os.urandom(700_000)
SHA = hashlib.sha256(DATA).hexdigest()


@pytest.fixture
def app_data(tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])
    monkeypatch.setenv("QUICKCUT_DATA_DIR", str(tmp_path / "data"))
    return tmp_path


@pytest.fixture
def installed(monkeypatch):
    """Pretend to be an installed copy, and record installer launches instead of running them."""
    started = []
    monkeypatch.setattr(selfupdate, "install_scope", lambda *a: "/CURRENTUSER")
    monkeypatch.setattr(selfupdate.running, "others", lambda: False)
    monkeypatch.setattr(selfupdate.subprocess, "Popen", lambda cmd, **kw: started.append((cmd, kw)))
    return started


def update(tmp_path, data=DATA, sha=SHA, version="999.0.0"):
    src = tmp_path / "served.exe"
    src.write_bytes(data)
    return updates.Update(version=version, url=file_url(src), sha256=sha)


def download(up):
    d, seen = selfupdate.Downloader(), {"done": 0, "failed": [], "progress": []}
    d.done.connect(lambda: seen.update(done=seen["done"] + 1))
    d.failed.connect(seen["failed"].append)
    d.progress.connect(seen["progress"].append)
    d.start(up)
    assert wait_for(lambda: seen["done"] or seen["failed"])
    assert not d.busy
    return seen


# ---- downloading --------------------------------------------------------------
def test_download_and_verify(app_data):
    up = update(app_data)
    assert not selfupdate.is_downloaded(up)
    seen = download(up)
    assert seen["done"] == 1 and seen["progress"][-1] == 100
    assert seen["progress"] == sorted(seen["progress"])
    assert selfupdate.is_downloaded(up)
    with open(selfupdate.setup_path(up), "ab") as f:      # altered afterwards
        f.write(b"x")
    assert not selfupdate.is_downloaded(up)


def test_damaged_download_is_rejected(app_data):
    seen = download(update(app_data, sha="0" * 64))
    assert not seen["done"] and "checksum" in seen["failed"][0]
    assert os.listdir(selfupdate.updates_dir()) == []


def serve(handler):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            handler(self)

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}/s.exe"


def test_dropped_connection_and_cancel(app_data):
    go = threading.Event()

    def half(h):
        h.send_response(200)
        h.send_header("Content-Length", str(len(DATA)))
        h.end_headers()
        h.wfile.write(DATA[:300_000])
        go.wait(10)

    srv, url = serve(half)
    try:
        up = updates.Update(version="999.0.0", url=url, sha256=SHA)
        d, got = selfupdate.Downloader(), []
        d.done.connect(lambda: got.append("done"))
        d.failed.connect(got.append)
        d.start(up)
        assert d.busy
        d.cancel()
        assert not d.busy
        go.set()
        assert wait_for(lambda: os.listdir(selfupdate.updates_dir()) == [])
        assert got == []                                  # cancelling is silent
        assert "closed before" in download(up)["failed"][0]
    finally:
        srv.shutdown()
        srv.server_close()


def test_clean_up_keeps_only_newer_installers(app_data):
    d = selfupdate.updates_dir()
    for name in (f"QuickCut-Setup-{__version__}.exe", "QuickCut-Setup-0.0.1.exe",
                 "QuickCut-Setup-999.0.0.exe", "QuickCut-Setup-999.0.0.exe.12-3.part", "other.txt"):
        open(os.path.join(d, name), "w").close()
    selfupdate.clean_up()
    assert sorted(os.listdir(d)) == ["QuickCut-Setup-999.0.0.exe", "other.txt"]


# ---- when can it install itself -------------------------------------------------
def test_only_installed_copies_with_a_checksum(app_data, monkeypatch):
    up = update(app_data)
    assert selfupdate.install_scope() is None             # running from source
    assert not selfupdate.can_install(up)
    monkeypatch.setattr(selfupdate, "install_scope", lambda *a: "/ALLUSERS")
    assert selfupdate.can_install(up)
    assert not selfupdate.can_install(update(app_data, sha=""))
    up.url = "http://example.invalid/s.exe"
    assert not selfupdate.can_install(up)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows registry")
def test_install_scope_reads_the_uninstall_entry(tmp_path):
    import winreg
    key = rf"{selfupdate._UNINSTALL}\QuickCutPytest{os.getpid()}_is1"
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
            winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, str(tmp_path) + "\\")
        assert selfupdate.install_scope(str(tmp_path).upper()) == "/CURRENTUSER"
        assert selfupdate.install_scope(str(tmp_path / "x")) is None
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows mutex")
def test_running_mark_sees_other_processes():
    name = f"QuickCut.Pytest.{os.getpid()}"
    mark = selfupdate.RunningMark(name)
    assert mark.hold() is False and mark.others() is False
    p = subprocess.Popen([sys.executable, "-c",
                          "import sys; from quickcut.selfupdate import RunningMark as R;"
                          f"r = R({name!r}); print(r.hold(), flush=True); sys.stdin.read()"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "True"
        assert mark.others() is True
    finally:
        p.communicate("")
    assert mark.others() is False
    mark.release()


def test_installer_waits_for_the_same_mutex():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    iss = open(os.path.join(root, "packaging", "quickcut.iss"), encoding="utf-8").read()
    assert f"CheckForMutexes('{selfupdate.MUTEX}')" in iss
    for switch in ("UPDATE", "REOPEN", "PROJECT"):
        assert f"{{param:{switch}|" in iss


# ---- window ------------------------------------------------------------------------
@pytest.fixture
def offered(bare_window, installed, tmp_path, monkeypatch):  # noqa: F811
    """A window showing an update it can install."""
    w = bare_window
    up = update(tmp_path)
    monkeypatch.setenv("QUICKCUT_UPDATE_URL",
                       write_manifest(tmp_path / "l.json", up.version, url=up.url, sha256=SHA))
    w.check_for_updates()
    assert wait_for(lambda: w.update_bar.isVisible())
    assert w.update_bar.btn_download.text() == "Update"
    return w, up


def get(w):
    w.update_bar.btn_download.click()
    assert w.update_bar.btn_cancel.isVisible() and not w.update_bar.btn_download.isVisible()
    assert wait_for(lambda: w.update_bar.btn_restart.isVisible())


def test_restart_to_update_reopens_the_project(offered, installed, tmp_path, monkeypatch):
    w, up = offered
    get(w)
    w.project_path = str(tmp_path / "meu projeto ç.qcut")
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", "x")
    w.update_bar.btn_restart.click()
    assert not w.isVisible()
    (cmd, kw), = installed
    assert cmd[0] == selfupdate.setup_path(up)
    assert cmd[-2:] == ["/REOPEN=1", f"/PROJECT={w.project_path}"]
    assert "/CURRENTUSER" in cmd and "/UPDATE=1" in cmd
    assert "_PYI_ARCHIVE_FILE" not in kw["env"] and kw["cwd"] == selfupdate.updates_dir()


def test_later_installs_on_close_without_reopening(offered, installed):
    w, _ = offered
    get(w)
    w.update_bar.btn_later.click()
    assert w.update_bar.isHidden() and installed == []
    w.close()
    (cmd, _kw), = installed
    assert "/REOPEN=1" not in cmd


def test_ready_update_isnt_installed_unasked_or_at_shutdown(offered, installed):
    w, _ = offered
    get(w)
    w.check_for_updates()                      # finds the finished download again
    assert wait_for(lambda: not w.updater.busy) and w.update_bar.btn_restart.isVisible()
    w.update_bar.btn_close.click()             # neither now nor later
    w.close()
    assert installed == []
    w.show()
    w.update_later()
    w.on_session_end(None)
    w.close()
    assert installed == []


def test_cancelled_save_keeps_everything_open(offered, installed, monkeypatch):
    w, _ = offered
    get(w)
    monkeypatch.setattr(w, "maybe_save", lambda: False)
    w.update_bar.btn_restart.click()
    assert w.isVisible() and installed == []
    assert not w.install_on_close and not w.reopen
    monkeypatch.undo()


def test_other_window_blocks_restart(offered, installed, monkeypatch):
    w, _ = offered
    get(w)
    said = []
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a: said.append(a[2])))
    monkeypatch.setattr(selfupdate.running, "others", lambda: True)
    w.update_bar.btn_restart.click()
    assert w.isVisible() and installed == [] and "Another QuickCut" in said[0]


def test_failed_download_can_be_retried(offered, installed, tmp_path, monkeypatch):
    w, up = offered
    said = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a: said.append(a[2])))
    (tmp_path / "served.exe").write_bytes(b"damaged")
    w.update_bar.btn_download.click()
    assert wait_for(lambda: said)
    assert w.update_bar.btn_download.text() == "Try Again"
    (tmp_path / "served.exe").write_bytes(DATA)
    get(w)
    os.remove(selfupdate.setup_path(up))       # gone by the time it's needed
    w.update_bar.btn_restart.click()
    assert installed == [] and "missing or damaged" in said[-1]


@pytest.mark.ffmpeg
def test_closing_stops_preview_building(bare_window, tmp_path):  # noqa: F811
    from conftest import run_ffmpeg
    big = str(tmp_path / "long.mp4")
    run_ffmpeg("-f", "lavfi", "-i", "color=red:s=1280x720:r=30:d=600", "-preset", "ultrafast", big)
    w = bare_window
    w.import_files([big])
    ff = w.proxies.running[os.path.abspath(big)]
    assert wait_for(lambda: ff.proc is not None)
    w.project.clips.clear()                    # nothing to save
    w.close()
    assert ff.proc.poll() is not None and not w.proxies.pending
