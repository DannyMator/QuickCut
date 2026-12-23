import sys

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QMessageBox

from .main_window import MainWindow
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


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("QuickCut")
    app.setStyle("Fusion")
    app.setPalette(dark_palette())
    if not ffmpeg_ok():
        QMessageBox.critical(None, "ffmpeg not found",
                             "ffmpeg and ffprobe must be on PATH.")
        return 1
    w = MainWindow()
    w.show()
    if len(sys.argv) > 1 and sys.argv[1].lower().endswith(".json"):
        from .model import Project
        w.set_project(Project.load(sys.argv[1]), sys.argv[1])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
