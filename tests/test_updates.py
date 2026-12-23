"""Update notice: manifest parsing, version compare, publish script and the window's bar."""
from __future__ import annotations

import json
import os
import sys
import time
from urllib.request import pathname2url

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from quickcut import __version__, updates

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import publish_public  # noqa: E402


def file_url(path) -> str:
    return "file:" + pathname2url(os.path.abspath(path))


def write_manifest(path, version, **extra) -> str:
    data = {"version": version, "url": "https://example.invalid/QuickCut-Setup.exe", **extra}
    path.write_text(json.dumps(data), encoding="utf-8")
    return file_url(path)


@pytest.mark.parametrize("cand, cur, newer", [
    ("0.3.0", "0.2.0", True), ("0.10.0", "0.9.9", True), ("1.0.0", "0.99.99", True),
    ("v0.3.0", "0.2.0", True), ("0.2.0", "0.2.0", False), ("0.1.9", "0.2.0", False),
    ("junk", "0.2.0", False), ("0.3", "0.2.0", False), ("0.3.0-beta", "0.2.0", False),
])
def test_is_newer(cand, cur, newer):
    assert updates.is_newer(cand, cur) is newer


def test_parse_manifest():
    up = updates.parse_manifest(b'{"version": "v1.2.3", "url": "https://x/s.exe", '
                                b'"notes": "- fix", "notes_url": "https://x/r", "sha256": "ab"}')
    assert (up.version, up.url, up.notes, up.notes_url, up.sha256) == \
        ("1.2.3", "https://x/s.exe", "- fix", "https://x/r", "ab")


@pytest.mark.parametrize("data", [
    b"not json", b"[1, 2]", b'{"url": "https://x"}', b'{"version": "1.2", "url": "https://x"}',
    b'{"version": "1.2.3"}', b'{"version": "1.2.3", "url": "javascript:alert(1)"}',
])
def test_parse_manifest_rejects_bad_data(data):
    with pytest.raises(ValueError):
        updates.parse_manifest(data)


def test_manifest_url_env(monkeypatch):
    monkeypatch.setenv("QUICKCUT_UPDATE_URL", "off")
    assert updates.manifest_url() is None
    monkeypatch.setenv("QUICKCUT_UPDATE_URL", "file:/x/latest.json")
    assert updates.manifest_url() == "file:/x/latest.json"
    monkeypatch.delenv("QUICKCUT_UPDATE_URL")
    assert updates.manifest_url() == updates.MANIFEST_URL
    assert updates.MANIFEST_URL.startswith("https://github.com/DannyMator/quickcut-releases/")


def test_fetch_file_manifest(tmp_path):
    up = updates.fetch(write_manifest(tmp_path / "latest.json", "9.8.7"))
    assert up.version == "9.8.7"


def test_publish_manifest_round_trips():
    m = publish_public.make_manifest("0.3.0", "QuickCut-Setup-0.3.0.exe", "ff" * 32,
                                     "### Added\n- thing\n", published="2026-12-23")
    assert publish_public.RELEASES_REPO == updates.RELEASES_REPO
    assert m["url"] == ("https://github.com/DannyMator/quickcut-releases/releases/download/"
                        "v0.3.0/QuickCut-Setup-0.3.0.exe")
    up = updates.parse_manifest(json.dumps(m))
    assert up.version == "0.3.0" and up.notes == "### Added\n- thing" and up.sha256 == "ff" * 32


def test_publish_manifest_only_uses_local_installer(tmp_path, capsys):
    (tmp_path / f"QuickCut-Setup-{__version__}.exe").write_bytes(b"installer")
    assert publish_public.main([f"v{__version__}", "--dir", str(tmp_path), "--manifest-only"]) == 0
    m = json.loads(capsys.readouterr().out)
    assert m["version"] == __version__
    assert m["sha256"] == publish_public.sha256(str(tmp_path / f"QuickCut-Setup-{__version__}.exe"))


# ---- window ---------------------------------------------------------------
@pytest.fixture
def bare_window(tmp_path, monkeypatch):
    from quickcut import main_window
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("QUICKCUT_DATA_DIR", str(tmp_path / "data"))
    w = main_window.MainWindow()
    w.show()
    yield w
    w.close()
    w.deleteLater()
    app.processEvents()


def wait_for(cond, timeout=10):
    deadline = time.time() + timeout
    while not cond() and time.time() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.processEvents()
    return cond()


def test_update_bar_shows_and_skip_is_remembered(bare_window, tmp_path, monkeypatch):
    w = bare_window
    monkeypatch.setenv("QUICKCUT_UPDATE_URL", write_manifest(tmp_path / "l.json", "999.0.0"))
    assert w.update_bar.isHidden()
    assert w.check_for_updates(manual=False)
    assert wait_for(lambda: w.update_bar.isVisible())
    assert "999.0.0" in w.update_bar.label.text() and __version__ in w.update_bar.label.text()

    opened = []
    monkeypatch.setattr("quickcut.main_window.QDesktopServices.openUrl",
                        staticmethod(lambda url: opened.append(url.toString())))
    w.update_bar.btn_download.click()
    assert opened == ["https://example.invalid/QuickCut-Setup.exe"]

    w.update_bar.btn_skip.click()
    assert w.update_bar.isHidden()
    assert w.settings.value("updates/skip_version") == "999.0.0"
    w.check_for_updates(manual=False)                       # startup check respects the skip
    assert wait_for(lambda: not w.updater.busy)
    assert w.update_bar.isHidden()
    w.check_for_updates(manual=True)                        # a manual check shows it anyway
    assert wait_for(lambda: w.update_bar.isVisible())


def test_manual_check_reports_up_to_date_and_errors(bare_window, tmp_path, monkeypatch):
    w = bare_window
    said = []
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a: said.append(("i", a[2]))))
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a: said.append(("w", a[2]))))
    monkeypatch.setenv("QUICKCUT_UPDATE_URL", write_manifest(tmp_path / "l.json", __version__))
    w.check_for_updates(manual=True)
    assert wait_for(lambda: said)
    assert said[0][0] == "i" and "latest version" in said[0][1]
    assert w.update_bar.isHidden()

    said.clear()
    monkeypatch.setenv("QUICKCUT_UPDATE_URL", file_url(tmp_path / "missing.json"))
    w.check_for_updates(manual=True)
    assert wait_for(lambda: said)
    assert said[0][0] == "w" and "Couldn't check" in said[0][1]

    said.clear()                                             # startup failures stay quiet
    w.check_for_updates(manual=False)
    assert wait_for(lambda: not w.updater.busy)
    QApplication.processEvents()
    assert said == []


def test_startup_check_setting(bare_window, tmp_path, monkeypatch):
    w = bare_window
    monkeypatch.setenv("QUICKCUT_UPDATE_URL", write_manifest(tmp_path / "l.json", "999.0.0"))
    assert w.a_check_start.isChecked()
    w.a_check_start.setChecked(False)
    w.startup_update_check()
    assert not w.updater.busy and w.update_bar.isHidden()
    w.a_check_start.setChecked(True)
    w.startup_update_check()
    assert wait_for(lambda: w.update_bar.isVisible())
    menu = [a.text() for a in w.menuBar().actions()[-1].menu().actions()]
    assert "Check for &Updates…" in menu and "Check for Updates on Startup" in menu


def test_https_uses_windows_trust_store():
    assert type(updates.ssl_context()).__module__.startswith("truststore")


def test_release_workflow_publishes_publicly():
    text = open(os.path.join(ROOT, ".github", "workflows", "release.yml"), encoding="utf-8").read()
    assert "secrets.RELEASES_TOKEN" in text
    assert "tools/publish_public.py" in text and "--dir dist" in text
