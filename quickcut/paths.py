"""Where QuickCut keeps its files, settings and preview cache.

An installed app can't write next to itself, so everything mutable lives under
%LOCALAPPDATA%\\QuickCut (or $QUICKCUT_DATA_DIR, used by tests and portable runs).
"""
from __future__ import annotations

import os
import shutil
import sys

from PySide6.QtCore import QSettings, QStandardPaths

APP_NAME = "QuickCut"
PROJECT_EXT = ".qcut"
PROJECT_FILTER = f"QuickCut project (*{PROJECT_EXT} *.json)"
DEFAULT_CACHE_LIMIT_GB = 2.0

_OLD_SETTINGS = ("LotusVFX", "ClipComposer")   # the pre-QuickCut tool
_MIGRATED_KEYS = ("clip_dir", "project_dir", "export_dir")


def data_dir() -> str:
    """Root folder for QuickCut's own files (created on demand)."""
    override = os.environ.get("QUICKCUT_DATA_DIR")
    if override:
        base = override
    elif sys.platform == "win32":
        base = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), APP_NAME)
    else:
        base = os.path.join(os.path.expanduser("~"), ".local", "share", APP_NAME)
    os.makedirs(base, exist_ok=True)
    return base


def cache_dir() -> str:
    d = os.path.join(data_dir(), "cache")
    os.makedirs(d, exist_ok=True)
    return d


def log_dir() -> str:
    d = os.path.join(data_dir(), "logs")
    os.makedirs(d, exist_ok=True)
    return d


# ---- settings ---------------------------------------------------------------
def settings() -> QSettings:
    """App settings. With QUICKCUT_DATA_DIR set they go to an .ini there (tests/portable)."""
    if os.environ.get("QUICKCUT_DATA_DIR"):
        return QSettings(os.path.join(data_dir(), "settings.ini"), QSettings.IniFormat)
    return QSettings(APP_NAME, APP_NAME)


def migrate_old_settings(s: QSettings, old: QSettings | None = None) -> bool:
    """Copy last-used folders from the old 'ClipComposer' tool once. Returns True if copied."""
    if s.value("migrated_v1", False, type=bool):
        return False
    if old is None:
        if os.environ.get("QUICKCUT_DATA_DIR"):   # tests / portable: never read the registry
            return False
        old = QSettings(*_OLD_SETTINGS)
    copied = False
    for key in _MIGRATED_KEYS:
        v = old.value(key)
        if v and not s.contains(key):
            s.setValue(key, v)
            copied = True
    s.setValue("migrated_v1", True)
    return copied


def default_dir(kind: str) -> str:
    """Starting folder for file dialogs before the user has picked one."""
    loc = {"clips": QStandardPaths.MoviesLocation,
           "audio": QStandardPaths.MusicLocation,
           "export": QStandardPaths.MoviesLocation,
           "projects": QStandardPaths.DocumentsLocation}[kind]
    return QStandardPaths.writableLocation(loc) or os.path.expanduser("~")


def last_dir(s: QSettings, key: str, kind: str) -> str:
    v = s.value(key)
    return v if v and os.path.isdir(v) else default_dir(kind)


# ---- preview cache ------------------------------------------------------------
def _folder_size(path: str) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def cache_size() -> int:
    return _folder_size(cache_dir())


def clear_cache(keep: set[str] | None = None) -> int:
    """Delete cached previews (except folders in `keep`). Returns bytes freed."""
    freed = 0
    root = cache_dir()
    for name in os.listdir(root):
        p = os.path.join(root, name)
        if keep and p in keep:
            continue
        freed += _folder_size(p)
        shutil.rmtree(p, ignore_errors=True)
    return freed


def prune_cache(limit_bytes: int, keep: set[str] | None = None) -> int:
    """Delete least-recently-used previews until the cache fits in limit_bytes."""
    root = cache_dir()
    entries = []
    for name in os.listdir(root):
        p = os.path.join(root, name)
        if os.path.isdir(p):
            entries.append((os.path.getmtime(p), _folder_size(p), p))
    total = sum(e[1] for e in entries)
    freed = 0
    for _mtime, size, p in sorted(entries):          # oldest first
        if total <= limit_bytes:
            break
        if keep and p in keep:
            continue
        shutil.rmtree(p, ignore_errors=True)
        total -= size
        freed += size
    return freed


def fmt_bytes(n: float) -> str:
    if n < 1024 ** 2:
        return f"{n / 1024:.0f} KB"
    if n < 1024 ** 3:
        return f"{n / 1024 ** 2:.0f} MB"
    return f"{n / 1024 ** 3:.1f} GB"
