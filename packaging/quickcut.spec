# PyInstaller spec: one-folder build of QuickCut with the bundled ffmpeg.
#   .venv\Scripts\python -m PyInstaller packaging\quickcut.spec --noconfirm
# Output: dist\QuickCut\QuickCut.exe  (+ _internal\ with Python, Qt, ffmpeg\)
import os
import sys

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct,
    VSVersionInfo,
)

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
sys.path.insert(0, ROOT)
from quickcut import __version__  # noqa: E402

DEPS = os.path.join(ROOT, "build", "deps")
if not os.path.exists(os.path.join(DEPS, "ffmpeg", "ffmpeg.exe")):
    raise SystemExit("build/deps/ffmpeg missing: run packaging/fetch_deps.py first")

nums = tuple(int(x) for x in __version__.split(".")[:3]) + (0,)
version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=nums, prodvers=nums),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("CompanyName", "QuickCut"),
            StringStruct("FileDescription", "QuickCut"),
            StringStruct("FileVersion", __version__),
            StringStruct("InternalName", "QuickCut"),
            StringStruct("OriginalFilename", "QuickCut.exe"),
            StringStruct("ProductName", "QuickCut"),
            StringStruct("ProductVersion", __version__),
            StringStruct("LegalCopyright", "Copyright (c) 2026 the QuickCut author"),
        ])]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])]),
    ],
)

a = Analysis(
    [os.path.join(SPECPATH, "launcher.py")],
    pathex=[ROOT],
    datas=[(os.path.join(ROOT, "quickcut", "resources"), "quickcut/resources")],
    excludes=["tkinter", "unittest", "pytest", "_pytest", "pydoc", "doctest",
              "PySide6.QtQml", "PySide6.QtQuick",
              "PySide6.QtWebEngineCore", "PySide6.QtPdf"],
    noarchive=False,
)
# Qt pieces QuickCut never loads (Widgets app, raster painting, English UI).
DROP = {
    "opengl32sw.dll",                                   # software OpenGL fallback, 20 MB
    "qt6quick.dll", "qt6qml.dll", "qt6qmlmodels.dll", "qt6qmlmeta.dll",
    "qt6qmlworkerscript.dll", "qt6pdf.dll", "qt6virtualkeyboard.dll",
    "qt6opengl.dll", "qt6svg.dll",
    # Qt Multimedia only plays raw samples here, so not its own copy of ffmpeg. (It does need
    # qt6network.dll.) The ffmpeg.exe QuickCut uses is added separately, below.
    "ffmpegmediaplugin.dll", "avcodec-63.dll", "avformat-63.dll", "avutil-61.dll",
    "swresample-7.dll", "swscale-10.dll",
    "qtvirtualkeyboardplugin.dll", "qtuiotouchplugin.dll", "qsvgicon.dll",
    "qdirect2d.dll", "qminimal.dll",
    "qicns.dll", "qpdf.dll", "qsvg.dll", "qtga.dll", "qtiff.dll", "qwbmp.dll", "qwebp.dll",
}


def _keep(entry):
    dest = entry[0].replace("\\", "/").lower()
    if os.path.basename(dest) in DROP:
        return False
    return not ("/translations/" in dest and dest.endswith(".qm"))   # Qt's own UI strings


a.binaries = [e for e in a.binaries if _keep(e)]
a.datas = [e for e in a.datas if _keep(e)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="QuickCut",
    icon=os.path.join(ROOT, "quickcut", "resources", "quickcut.ico"),
    version=version_info,
    console=False,
    upx=False,
)

# ffmpeg goes in as a plain folder (_internal\ffmpeg, found by media.find_tool()).
# Added here rather than in Analysis datas, so PyInstaller doesn't also copy the ffmpeg
# DLLs into _internal\ as "dependencies" (that doubled the size).
ffmpeg = Tree(os.path.join(DEPS, "ffmpeg"), prefix="ffmpeg", typecode="DATA")

coll = COLLECT(exe, a.binaries, a.datas, ffmpeg, name="QuickCut", upx=False)
