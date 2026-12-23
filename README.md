# QuickCut

QuickCut is a small Windows desktop app for laying out several video and GIF clips on one canvas, trimming and looping them on a timeline, and exporting a single MP4. It's built with Python + PySide6 (Qt), and exports with ffmpeg.

See [SCOPE.md](SCOPE.md) for the plan to turn it into an installable app, and [CHANGELOG.md](CHANGELOG.md) for versions.

## Running from source

Requirements: Python 3.11+, with `ffmpeg` and `ffprobe` on PATH (`winget install Gyan.FFmpeg`).

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m quickcut
```

To open a project directly: `.venv\Scripts\python -m quickcut "path\to\project.qcut"`.

## Where QuickCut keeps things

| What | Where |
|---|---|
| Preview cache | `%LOCALAPPDATA%\QuickCut\cache`. Limit and clear it from the **Tools** menu. |
| Log | `%LOCALAPPDATA%\QuickCut\logs\quickcut.log` (**Tools ▸ Open Log Folder**) |
| Settings | Registry `HKCU\Software\QuickCut\QuickCut` |
| ffmpeg | Bundled `ffmpeg\` next to the app first, then PATH |

Environment overrides (used by the tests, and handy for portable runs):
- `QUICKCUT_DATA_DIR` moves cache, logs and settings (as an `.ini`) to another folder.
- `QUICKCUT_FFMPEG_DIR` points to a folder that holds `ffmpeg.exe` / `ffprobe.exe`.

## Tests

```powershell
.venv\Scripts\python -m pytest
```

- The tests make their own small test clips with ffmpeg. They don't need any of your footage.
- Tests marked `ffmpeg` render real video. Skip them with `-m "not ffmpeg"`.
- Tests marked `gui` run Qt offscreen, so no window opens.
- The suite uses a throwaway data folder, so it never touches your real settings, cache or logs.

## Using the editor

| Action | How |
|---|---|
| Add clips | **Add Clips…** (Ctrl+I). MP4 and GIF work; GIFs start with Loop turned on. |
| Move | Drag the clip. Clips snap to canvas edges, the canvas centre and other clips (**Alt** = no snap). |
| Resize | Drag a **blue corner**. Aspect ratio is locked; **Shift** = free. |
| Mask / crop | Drag an **orange edge**. |
| Move image inside mask | **Ctrl**+drag the clip. |
| Scale image inside mask | **Ctrl**+drag a corner (corners turn orange while Ctrl is held). |
| Timing | On the timeline, drag a bar to change when the clip starts, or drag its ends to trim it. The Clip panel has Loop and **Outside playback** (Hidden / Hold / Hold dimmed). |
| Composition range | Yellow markers on the ruler, or **I** / **O** at the playhead. |
| Layers | The list on the left shows the top layer first. Drag items or use ▲/▼ to reorder; the checkbox hides a clip. |
| Export | **Export MP4…** (Ctrl+E). H.264, CRF 18, 30 fps. |

More keys: Space play/pause · ←/→ step one frame (Shift = 10) · Home go to comp in · Del remove ·
Ctrl+D duplicate · Ctrl+Z / Ctrl+Y undo/redo · F fit view · wheel zoom · middle-drag pan · Ctrl+S save.

## Layout

```
quickcut/        app package
  model.py       project/clip data, timing math, JSON
  export.py      project -> ffmpeg filter graph
  media.py       ffmpeg lookup, ffprobe, preview proxies, frame cache
  paths.py       data folder, settings, preview cache housekeeping
  applog.py      log file and crash dialog
  resources/     app icon
  canvas.py      canvas view and clip handles
  timeline.py    timeline widget
  main_window.py window, panels, file + export
tests/           pytest suite (makes its own fixtures)
tools/           dev scripts (make_icon.py)
```
