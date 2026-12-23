import os
import sys

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QMessageBox

from . import __version__, applog, paths
from .media import ffmpeg_ok


def dark_palette() -> QPalette:
    p = QPalette()
    for role, c in ((QPalette.Window, "#2b2b30"), (QPalette.WindowText, "#e6e6e6"),
                    (QPalette.Base, "#1f1f23"), (QPalette.AlternateBase, "#2b2b30"),
                    (QPalette.Text, "#e6e6e6"), (QPalette.Button, "#36363c"),
                    (QPalette.ButtonText, "#e6e6e6"), (QPalette.Highlight, "#2f7fc8"),
                    (QPalette.HighlightedText, "#ffffff"), (QPalette.ToolTipBase, "#1f1f23"),
                    (QPalette.ToolTipText, "#e6e6e6"), (QPalette.PlaceholderText, "#888888")):
        p.setColor(role, QColor(c))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        p.setColor(QPalette.Disabled, role, QColor("#777777"))
    return p


def _set_windows_app_id():
    """Give the taskbar our own icon/grouping instead of python.exe's."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                f"QuickCut.QuickCut.{__version__}")
        except Exception:  # noqa: BLE001
            pass


def project_arg(argv: list[str]) -> str | None:
    """A project path passed on the command line (e.g. by double-clicking a .qcut)."""
    for a in argv[1:]:
        if a.lower().endswith((paths.PROJECT_EXT, ".json")) and os.path.isfile(a):
            return os.path.abspath(a)
    return None


def main():
    applog.setup()
    _set_windows_app_id()
    app = QApplication(sys.argv)
    app.setApplicationName(paths.APP_NAME)
    app.setOrganizationName(paths.APP_NAME)
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    app.setPalette(dark_palette())
    if not ffmpeg_ok():
        applog.log.error("ffmpeg/ffprobe not found")
        QMessageBox.critical(
            None, "ffmpeg not found",
            "QuickCut needs ffmpeg and ffprobe, but couldn't find them.\n\n"
            "Reinstall QuickCut, or install ffmpeg and make sure it's on PATH "
            "(for example: winget install Gyan.FFmpeg).")
        return 1

    from .main_window import MainWindow, app_icon
    app.setWindowIcon(app_icon())
    w = MainWindow()
    w.show()
    path = project_arg(sys.argv)
    if path:
        w.open_project(path, ask_save=False)
    code = app.exec()
    applog.log.info("QuickCut exiting (%s)", code)
    return code


if __name__ == "__main__":
    sys.exit(main())
