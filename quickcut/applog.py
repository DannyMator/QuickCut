"""Log file + crash dialog. The installed app has no console, so this is where errors go."""
from __future__ import annotations

import logging
import os
import platform
import sys
import traceback
from logging.handlers import RotatingFileHandler

from . import __version__, paths

log = logging.getLogger("quickcut")
_dialog_open = False


def log_file() -> str:
    return os.path.join(paths.log_dir(), "quickcut.log")


def setup():
    """Log to %LOCALAPPDATA%\\QuickCut\\logs\\quickcut.log (1 MB x 3) and catch crashes."""
    if log.handlers:
        return
    handler = RotatingFileHandler(log_file(), maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    if sys.stderr is not None:   # running from a console (dev): echo there too
        log.addHandler(logging.StreamHandler(sys.stderr))
    log.info("QuickCut %s starting (Python %s, %s)", __version__,
             platform.python_version(), platform.platform())
    sys.excepthook = _excepthook


def _excepthook(exc_type, exc, tb):
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, tb)
        return
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    log.error("Unhandled error:\n%s", text)
    show_crash_dialog(f"{exc_type.__name__}: {exc}")


def show_crash_dialog(summary: str):
    """Tell the user something went wrong and where the details are. Never re-entrant."""
    global _dialog_open
    from PySide6.QtWidgets import QApplication, QMessageBox
    if _dialog_open or QApplication.instance() is None:
        return
    _dialog_open = True
    try:
        box = QMessageBox(QMessageBox.Critical, "QuickCut error",
                          "Something went wrong. Your project may still be fine; "
                          "save it under a new name to be safe.")
        box.setInformativeText(summary[:500])
        box.setDetailedText(f"Details were written to:\n{log_file()}")
        open_btn = box.addButton("Open log folder", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Close)
        box.exec()
        if box.clickedButton() is open_btn:
            open_folder(paths.log_dir())
    finally:
        _dialog_open = False


def open_folder(path: str, select: bool = False):
    import subprocess
    if sys.platform == "win32":
        if select:
            # one string: Explorer needs the quotes when there's a comma in the name
            subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
        else:
            os.startfile(os.path.normpath(path))  # noqa: S606
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path) if select else path])
