"""Install-readiness pieces: data paths, settings migration, cache pruning, ffmpeg lookup,
logging, command-line project argument."""
import logging
import os
import sys
import time

import pytest
from PySide6.QtCore import QSettings

from quickcut import paths


@pytest.fixture
def data(tmp_path, monkeypatch):
    d = tmp_path / "data"
    monkeypatch.setenv("QUICKCUT_DATA_DIR", str(d))
    return d


class TestPaths:
    def test_override_and_subfolders(self, data):
        assert paths.data_dir() == str(data)
        assert paths.cache_dir() == str(data / "cache") and os.path.isdir(paths.cache_dir())
        assert paths.log_dir() == str(data / "logs")

    def test_windows_default_is_localappdata(self, monkeypatch, tmp_path):
        if sys.platform != "win32":
            pytest.skip("Windows only")
        monkeypatch.delenv("QUICKCUT_DATA_DIR")
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        assert paths.data_dir() == str(tmp_path / "QuickCut")

    def test_settings_go_to_ini_when_overridden(self, data):
        s = paths.settings()
        assert s.format() == QSettings.IniFormat
        assert os.path.normpath(s.fileName()).startswith(str(data))

    def test_last_dir_falls_back_when_missing(self, data, tmp_path):
        s = paths.settings()
        s.setValue("clip_dir", str(tmp_path / "nope"))
        assert paths.last_dir(s, "clip_dir", "clips") == paths.default_dir("clips")
        s.setValue("clip_dir", str(tmp_path))
        assert paths.last_dir(s, "clip_dir", "clips") == str(tmp_path)


class TestMigration:
    def test_copies_old_folders_once(self, data, tmp_path):
        old = QSettings(str(tmp_path / "old.ini"), QSettings.IniFormat)
        old.setValue("clip_dir", "C:/clips")
        old.setValue("export_dir", "C:/exports")
        old.setValue("unrelated", "x")
        new = paths.settings()
        new.setValue("export_dir", "C:/mine")              # existing values win
        assert paths.migrate_old_settings(new, old)
        assert new.value("clip_dir") == "C:/clips"
        assert new.value("export_dir") == "C:/mine"
        assert not new.contains("unrelated")
        old.setValue("project_dir", "C:/later")
        assert not paths.migrate_old_settings(new, old)    # only once
        assert not new.contains("project_dir")

    def test_never_reads_registry_in_test_mode(self, data):
        assert not paths.migrate_old_settings(paths.settings())


class TestCache:
    def make(self, name, size, age):
        d = os.path.join(paths.cache_dir(), name)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "f.jpg"), "wb") as f:
            f.write(b"x" * size)
        t = time.time() - age
        os.utime(d, (t, t))
        return d

    def test_prune_removes_oldest_first(self, data):
        old = self.make("old", 1000, 300)
        mid = self.make("mid", 1000, 200)
        new = self.make("new", 1000, 100)
        assert paths.cache_size() == 3000
        freed = paths.prune_cache(2000)
        assert freed == 1000
        assert not os.path.exists(old) and os.path.exists(mid) and os.path.exists(new)

    def test_prune_keeps_folders_in_use(self, data):
        old = self.make("old", 1000, 300)
        self.make("new", 1000, 100)
        paths.prune_cache(1000, keep={old})
        assert os.path.exists(old)

    def test_clear(self, data):
        a = self.make("a", 10, 0)
        b = self.make("b", 10, 0)
        assert paths.clear_cache(keep={b}) == 10
        assert not os.path.exists(a) and os.path.exists(b)

    def test_fmt_bytes(self):
        assert paths.fmt_bytes(2048) == "2 KB"
        assert paths.fmt_bytes(569 * 1024 ** 2) == "569 MB"
        assert paths.fmt_bytes(2.5 * 1024 ** 3) == "2.5 GB"


class TestFfmpegLookup:
    def test_bundled_copy_wins_over_path(self, tmp_path, monkeypatch):
        from quickcut import media
        exe = ".exe" if sys.platform == "win32" else ""
        (tmp_path / f"ffmpeg{exe}").write_bytes(b"")
        monkeypatch.setenv("QUICKCUT_FFMPEG_DIR", str(tmp_path))
        assert media.find_tool("ffmpeg") == str(tmp_path / f"ffmpeg{exe}")

    def test_falls_back_to_path(self, monkeypatch, tmp_path):
        from quickcut import media
        monkeypatch.setenv("QUICKCUT_FFMPEG_DIR", str(tmp_path))     # empty folder
        monkeypatch.setattr(media.shutil, "which", lambda n: f"/usr/bin/{n}")
        assert media.find_tool("ffprobe") == "/usr/bin/ffprobe"

    def test_missing_everywhere(self, monkeypatch, tmp_path):
        from quickcut import media
        monkeypatch.setenv("QUICKCUT_FFMPEG_DIR", str(tmp_path))
        monkeypatch.setattr(media.shutil, "which", lambda n: None)
        assert media.find_tool("ffmpeg") is None and not media.ffmpeg_ok()

    def test_export_uses_resolved_ffmpeg(self, monkeypatch):
        from quickcut import export
        from quickcut.model import Project
        monkeypatch.setattr(export, "ffmpeg_path", lambda: "X:/bundle/ffmpeg.exe")
        args, script, _ = export.build_command(Project(), "o.mp4")
        os.remove(script)
        assert args[0] == "X:/bundle/ffmpeg.exe"


class TestLogging:
    def test_setup_writes_log_and_catches_crashes(self, data, monkeypatch):
        from quickcut import applog
        for h in list(applog.log.handlers):                 # start clean for this data dir
            applog.log.removeHandler(h)
        shown = []
        monkeypatch.setattr(applog, "show_crash_dialog", shown.append)
        monkeypatch.setattr(sys, "excepthook", sys.excepthook)
        applog.setup()
        try:
            raise ValueError("boom")
        except ValueError:
            sys.excepthook(*sys.exc_info())
        for h in applog.log.handlers:
            h.flush()
        text = open(applog.log_file(), encoding="utf-8").read()
        assert "starting" in text and "ValueError: boom" in text
        assert shown == ["ValueError: boom"]
        for h in list(applog.log.handlers):
            h.close()
            applog.log.removeHandler(h)
        logging.getLogger("quickcut").handlers.clear()


def test_project_arg(tmp_path):
    from quickcut.__main__ import project_arg
    p = tmp_path / "Projeto ç [1].qcut"
    p.write_text("{}")
    assert project_arg(["quickcut.exe", str(p)]) == str(p)
    assert project_arg(["quickcut.exe", str(tmp_path / "missing.qcut")]) is None
    assert project_arg(["quickcut.exe", "clip.mp4"]) is None
    assert project_arg(["quickcut.exe"]) is None
