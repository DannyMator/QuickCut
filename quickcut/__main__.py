import os
import sys

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QMessageBox

from . import __version__, applog, paths, selfupdate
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


def urllib_path(path: str) -> str:
    from urllib.request import pathname2url
    return pathname2url(os.path.abspath(path))


def self_test(report: str) -> int:
    """`QuickCut.exe --self-test report.txt`: used by the build to check a packaged app.
    Writes what it found (the windowed exe has no console) and returns 0 if usable."""
    import subprocess
    import tempfile

    from .media import NO_WINDOW, ffmpeg_path, ffmpeg_version, ffprobe_path, find_tool, probe
    lines, ok = [f"version {__version__}", f"frozen {getattr(sys, 'frozen', False)}"], True
    for tool in ("ffmpeg", "ffprobe"):
        p = find_tool(tool)
        lines.append(f"{tool} {p}")
        ok &= bool(p)
    lines.append(f"ffmpeg_version {ffmpeg_version()}")
    try:
        with tempfile.TemporaryDirectory() as d:
            clip, out = os.path.join(d, "t.gif"), os.path.join(d, "o.mp4")
            image = os.path.join(d, "t.png")
            tone = os.path.join(d, "t.wav")
            subprocess.run([ffmpeg_path(), "-v", "error", "-f", "lavfi", "-i",
                            "testsrc2=size=64x48:rate=30", "-frames:v", "15", clip],
                           check=True, creationflags=NO_WINDOW)
            subprocess.run([ffmpeg_path(), "-v", "error", "-f", "lavfi", "-i",
                            "color=red@0.5:size=32x32,format=rgba", "-frames:v", "1", image],
                           check=True, creationflags=NO_WINDOW)
            subprocess.run([ffmpeg_path(), "-v", "error", "-f", "lavfi", "-i",
                            "sine=duration=1", tone], check=True, creationflags=NO_WINDOW)
            from .export import build_command
            from .media import probe_audio
            from .model import AudioClip, Clip, Project
            m, mi = probe(clip), probe(image)
            p = Project(width=64, height=48, comp_auto=False, comp_out=20, clips=[
                Clip(path=clip, src_w=m["w"], src_h=m["h"], src_frames=m["frames"],
                     w=64, h=48, trim_out=m["frames"], after="loop"),
                Clip(path=image, src_w=mi["w"], src_h=mi["h"], src_frames=1,
                     w=32, h=32, trim_out=20)],
                audio=[AudioClip(path=tone, src_frames=30, trim_out=30, fade_out=5)])
            args, script, _ = build_command(p, out)
            subprocess.run(args, check=True, capture_output=True, creationflags=NO_WINDOW)
            os.remove(script)
            lines.append(f"export_bytes {os.path.getsize(out)}")
            ok &= os.path.getsize(out) > 0
            lines.append(f"export_sound_frames {probe_audio(out)}")
            ok &= probe_audio(out) is not None
        from PySide6.QtWidgets import QApplication as _QA  # Qt plugins load
        app = _QA.instance() or _QA(["quickcut", "-platform", "offscreen"])
        from .main_window import app_icon
        lines.append(f"icon {not app_icon().isNull()}")
        ok &= not app_icon().isNull()
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QFontDatabase, QTransform

        from .model import TextStyle
        from .text import TextLayout, compose
        QFontDatabase.addApplicationFont(     # offscreen Qt doesn't look for fonts itself
            os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts", "arial.ttf"))
        letters = []                        # empty boxes would be the same
        for t in "il":
            c = Clip(path="", src_w=60, src_h=120, src_frames=1, w=60, h=120, text=TextStyle(t))
            letters.append(compose(c, TextLayout(c.text), QTransform(), QRect(0, 0, 60, 120)))
        lines.append(f"text {letters[0] != letters[1]}")
        ok &= letters[0] != letters[1]
        # Sound preview: Qt Multimedia is bundled and loads (a build server has no output)
        from PySide6.QtMultimedia import QMediaDevices

        from . import audio
        sink = audio.open_sink()
        lines.append(f"audio_outputs {len(QMediaDevices.audioOutputs())} usable {sink is not None}")
        del sink, app
        # Update check plumbing: HTTPS support is bundled and a manifest parses.
        import ssl

        from . import updates
        lines.append(f"ssl {ssl.OPENSSL_VERSION} context {type(updates.ssl_context()).__module__}")
        ok &= type(updates.ssl_context()).__module__.startswith("truststore")
        man = os.path.join(d2 := tempfile.mkdtemp(), "latest.json")
        with open(man, "w", encoding="utf-8") as f:
            f.write('{"version": "999.0.0", "url": "https://example.invalid/setup.exe"}')
        up = updates.fetch("file:" + urllib_path(man))
        lines.append(f"update_manifest {up.version} newer={updates.is_newer(up.version)}")
        ok &= updates.is_newer(up.version)
        os.remove(man)
        os.rmdir(d2)
    except Exception as e:  # noqa: BLE001
        lines.append(f"error {e!r}")
        ok = False
    lines.append(f"ffprobe_path {ffprobe_path()}")
    lines.append("RESULT " + ("OK" if ok else "FAIL"))
    with open(report, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return 0 if ok else 1


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--self-test":
        return self_test(sys.argv[2])
    applog.setup()
    if getattr(sys, "frozen", False) and not selfupdate.running.hold():
        selfupdate.clean_up()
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
