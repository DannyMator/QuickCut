# QuickCut

QuickCut is a small Windows desktop app for laying out several video, GIF and image clips on one canvas, trimming and looping them on a timeline, adding audio tracks, and exporting a single MP4. It's built with Python + PySide6 (Qt), and exports with ffmpeg.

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
| Downloaded updates | `%LOCALAPPDATA%\QuickCut\updates`, deleted once installed |
| Settings | Registry `HKCU\Software\QuickCut\QuickCut` |
| ffmpeg | Bundled `ffmpeg\` next to the app first, then PATH |

Environment overrides (used by the tests, and handy for portable runs):
- `QUICKCUT_DATA_DIR` moves cache, logs and settings (as an `.ini`) to another folder.
- `QUICKCUT_FFMPEG_DIR` points to a folder that holds `ffmpeg.exe` / `ffprobe.exe`.
- `QUICKCUT_UPDATE_URL` reads the update manifest from another URL (`file:` works too); `off` disables the update check.

## Building the installer

```powershell
.\build.ps1
```

`build.ps1` runs these steps in order:
1. Runs the tests.
2. Downloads the pinned ffmpeg build and the LGPL text, checking each against the SHA-256 in [`packaging/deps.json`](packaging/deps.json). Downloads are cached in `build\downloads`.
3. Builds the app folder with PyInstaller ([`packaging/quickcut.spec`](packaging/quickcut.spec)).
4. Runs `QuickCut.exe --self-test` with Python and ffmpeg removed from PATH. The build fails if the packaged app can't find its ffmpeg, probe a clip, export, or load its icon.
5. Compiles the installer with Inno Setup ([`packaging/quickcut.iss`](packaging/quickcut.iss)) to `dist\QuickCut-Setup-<version>.exe` (about 65 MB).

Options: `-SkipTests`, and `-NoInstaller` (stop after `build\dist\QuickCut`).

Needs Inno Setup 6 (`winget install JRSoftware.InnoSetup`).

What the installer does:
- Installs per user to `%LOCALAPPDATA%\Programs\QuickCut` with no admin prompt. An admin can choose an all-users install instead.
- Adds a Start menu entry, plus an optional desktop shortcut.
- Registers `.qcut` files, so double-clicking a project opens it.
- Upgrades in place.
- Includes an uninstaller that removes the preview cache but keeps settings and logs.

Silent install, for scripted setups:
```powershell
.\dist\QuickCut-Setup-0.1.0.exe /VERYSILENT /CURRENTUSER /TASKS="assoc"
```

Third-party licenses ship with the app as `THIRD-PARTY-NOTICES.txt`, `licenses\` and `_internal\ffmpeg\LICENSE.txt`.

## Releasing

Versions follow SemVer (`MAJOR.MINOR.PATCH`). `quickcut/__init__.py` is the only place the version is set.

1. Make sure `CHANGELOG.md` → `## [Unreleased]` describes the changes.
2. Bump the version. This sets `__version__` and moves *Unreleased* under the new version with today's date:
   ```powershell
   .venv\Scripts\python tools\release.py bump 0.2.0
   ```
3. Commit, tag and push:
   ```powershell
   git commit -am "Release 0.2.0"
   ```
   ```powershell
   git tag v0.2.0
   ```
   ```powershell
   git push origin main v0.2.0
   ```

Pushing the tag starts **Actions ▸ Release**. It checks the tag matches the version, then runs `build.ps1` (tests, packaging, self-test, installer) on a fresh Windows runner. Finally it publishes a GitHub Release named "QuickCut 0.2.0", with the installer, its `.sha256`, and that version's changelog section as the notes.

**Public downloads and the update notice.** This repo is private, so its releases need a GitHub login. The Release workflow therefore also publishes the installer, its `.sha256` and `latest.json` to the public [DannyMator/quickcut-releases](https://github.com/DannyMator/quickcut-releases) repo; share that repo's [latest release](https://github.com/DannyMator/quickcut-releases/releases/latest) link. The app's update check reads `https://github.com/DannyMator/quickcut-releases/releases/latest/download/latest.json`.
- This step needs a repo secret named `RELEASES_TOKEN`: a fine-grained personal access token limited to `quickcut-releases` with **Contents: Read and write**. Without it the step is skipped with a warning.
- To publish by hand instead (uses your own `gh` login):
  ```powershell
  .venv\Scripts\python tools\publish_public.py v0.2.0
  ```

**Updating from inside the app.** An installed QuickCut downloads the installer named in `latest.json`, checks its SHA-256, closes, and runs it with `/SILENT /UPDATE=1` ([`quickcut/selfupdate.py`](quickcut/selfupdate.py)). The installer waits for QuickCut to exit, then reopens it with the same project if asked (`/REOPEN=1 /PROJECT=…`). Copies run from source open the download in the browser instead.

After changing the updater or the installer script, run the real upgrade test. It installs a separate "QuickCut Upgrade Test" app, clicks through the update, and uninstalls it:
```powershell
.venv\Scripts\python tools\test_upgrade.py
```

- **Dry run:** start **Actions ▸ Release ▸ Run workflow** on a branch. The installer is attached to the run as an artifact and nothing is published.
- **CI:** every push to `main` runs the tests and the packaged-app self-test (**Actions ▸ CI**).
- **ffmpeg for builds:** it's downloaded from this repo's [`deps-ffmpeg-n9.1-55`](https://github.com/DannyMator/quickcut/releases/tag/deps-ffmpeg-n9.1-55) pre-release, a mirror of the pinned BtbN build. To change ffmpeg:
  1. Upload the new zip as a new `deps-ffmpeg-…` pre-release.
  2. Update `packaging/deps.json` (URL, SHA-256, mirror tag).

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
| Add clips | **Add Clips…** (Ctrl+I), or drop files from File Explorer on the window. Dropped on the timeline, they start at the mouse; elsewhere at 0. A dropped folder adds the files directly inside it, and a dropped `.qcut` opens. GIFs start set to loop. |
| Images | PNG, JPEG, WebP, BMP and TIFF, with transparency. They start at 5 s; drag either end of the bar or set **Duration** to any length. **Outside playback** can show the image, or a dimmed version, before and after. |
| Audio | Add audio files the same way, or **Edit ▸ Add Audio…** (Ctrl+Shift+I) to use only a video's sound. Tracks sit below the clips: drag to move, drag the ends to trim, drag the dots at the top to fade, **S** to split at the playhead. Volume, Normalize and looping are in the Audio panel. |
| Sound of a video | Select the clip: the Audio panel sets its volume and fades, turns it off, or **Detach**es it to an audio track. |
| Text | **+ Text** (Ctrl+T) adds a text at the playhead; type and style it in the Text panel. Resize it on the canvas or with **Size**. To fade it, set **Transitions** to Blend. Projects store the font's name, not the font, so another PC needs it installed too. |
| Transitions | **Transitions** in the Clip panel: Dip to black, Blend or Blur blend, going in and out. To blend one clip into another, overlap them. |
| Move | Drag the clip. Clips snap to canvas edges, the canvas centre and other clips (**Alt** = no snap). |
| Resize | Drag a **blue corner**. Aspect ratio is locked; **Shift** = free. |
| Mask / crop | Drag an **orange edge**. |
| Move image inside mask | **Ctrl**+drag the clip. |
| Scale image inside mask | **Ctrl**+drag a corner (corners turn orange while Ctrl is held). |
| Timing | On the timeline, drag a bar to change when the clip starts, or drag its ends to trim it. The grey part of a bar is what was trimmed away. **Outside playback** in the Clip panel sets what shows **Before** (Hidden / Hold / Hold dimmed) and **After** (the same, or Loop until comp end). |
| Composition range | Yellow markers on the ruler, or **I** / **O** at the playhead. |
| Layers | The top track is the top layer. Drag a bar or a clip name up/down to reorder; the checkbox in front of the name turns the track on or off. |
| Timeline view | Wheel zooms at the mouse, **Shift**+wheel or middle-drag pans, **F** with the mouse over the timeline fits the composition range. Over the clip names, the wheel scrolls the tracks. |
| Export | **Export** button on the right above the timeline, or Ctrl+E. H.264, CRF 18, 30 fps, with AAC sound if there is any. |

More keys: Space play/pause · ←/→ step one frame (Shift = 10) · Home go to comp in · M mute preview · Del remove ·
Ctrl+D duplicate · Ctrl+Z / Ctrl+Y undo/redo · F fit view · wheel zoom · middle-drag pan · Ctrl+S save.

The full list is in the app under **Help ▸ Keyboard & Mouse Shortcuts** (F1).

## Layout

```
quickcut/        app package
  model.py       project/clip data, timing math, JSON
  export.py      project -> ffmpeg filter graph
  media.py       ffmpeg lookup, ffprobe, preview proxies, frame cache
  audio.py       waveforms, normalize, sound preview (plays the export's own mix)
  paths.py       data folder, settings, preview cache housekeeping
  applog.py      log file and crash dialog
  updates.py     update check (latest.json from quickcut-releases)
  selfupdate.py  download an update and hand over to the installer
  resources/     app icon
  canvas.py      canvas view and clip handles
  timeline.py    timeline widget
  sound_panel.py Audio panel
  text.py        draws text clips as images
  text_panel.py  Text panel
  main_window.py window, panels, file + export
tests/           pytest suite (makes its own fixtures)
tools/           dev scripts (make_icon.py, release.py, publish_public.py, test_upgrade.py)
.github/         CI and release workflows
packaging/       deps.json, fetch_deps.py, PyInstaller spec, Inno Setup script
build.ps1        one-command installer build
```
