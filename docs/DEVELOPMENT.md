# Developing QuickCut

Internal notes: running from source, tests, building the installer and releasing. User instructions are in [README.md](../README.md), and open bugs are in [KNOWN_ISSUES.md](KNOWN_ISSUES.md).

QuickCut is built with Python + PySide6 (Qt), and exports with ffmpeg.

## Running from source

Requirements: Python 3.11+, with `ffmpeg` and `ffprobe` on PATH (`winget install Gyan.FFmpeg`).

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
```

Then start the app with:

```powershell
.\run
```

It runs the code next to `run.cmd`. In a git worktree under this folder it uses the main checkout's `.venv`, so worktrees don't need their own. To open a project directly: `.\run "path\to\project.qcut"`.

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
  canvas.py      canvas view, clip handles, typing in texts
  timeline.py    timeline widget
  menus.py       right-click menus
  sound_panel.py Audio panel
  text.py        lays out and draws text clips, for the canvas and the export
  text_panel.py  Text panel
  main_window.py window, panels, file + export
tests/           pytest suite (makes its own fixtures)
tools/           dev scripts (make_icon.py, release.py, publish_public.py, test_upgrade.py)
.github/         CI and release workflows
packaging/       deps.json, fetch_deps.py, PyInstaller spec, Inno Setup script
docs/            changelog, known issues, these notes, README screenshot
run.cmd          starts the app from source
build.ps1        one-command installer build
```

## Tests

```powershell
.venv\Scripts\python -m pytest
```

- The tests make their own small test clips with ffmpeg. They don't need any of your footage.
- Tests marked `ffmpeg` render real video. Skip them with `-m "not ffmpeg"`.
- Tests marked `gui` run Qt offscreen, so no window opens.
- The suite uses a throwaway data folder, so it never touches your real settings, cache or logs.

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
2. Downloads the pinned ffmpeg build and the LGPL text, checking each against the SHA-256 in [`packaging/deps.json`](../packaging/deps.json). Downloads are cached in `build\downloads`.
3. Builds the app folder with PyInstaller ([`packaging/quickcut.spec`](../packaging/quickcut.spec)).
4. Runs `QuickCut.exe --self-test` with Python and ffmpeg removed from PATH. The build fails if the packaged app can't find its ffmpeg, probe a clip, export, or load its icon.
5. Compiles the installer with Inno Setup ([`packaging/quickcut.iss`](../packaging/quickcut.iss)) to `dist\QuickCut-Setup-<version>.exe` (about 65 MB).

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
.\dist\QuickCut-Setup-<version>.exe /VERYSILENT /CURRENTUSER /TASKS="assoc"
```

Third-party licenses ship with the app as `THIRD-PARTY-NOTICES.txt`, `licenses\` and `_internal\ffmpeg\LICENSE.txt`.

## Releasing

Versions follow SemVer (`MAJOR.MINOR.PATCH`). `quickcut/__init__.py` is the only place the version is set.

1. Make sure `docs/CHANGELOG.md` → `## [Unreleased]` describes the changes.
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

**Public downloads and the update notice.** Users download QuickCut from a separate repo, set up while this one was private. The Release workflow publishes the installer, its `.sha256` and `latest.json` to the public [DannyMator/quickcut-releases](https://github.com/DannyMator/quickcut-releases) repo; share that repo's [latest release](https://github.com/DannyMator/quickcut-releases/releases/latest) link. The app's update check reads `https://github.com/DannyMator/quickcut-releases/releases/latest/download/latest.json`. That file also carries the notes of earlier versions, taken from the changelog, so **What's New** can list every version the user missed.
- This step needs a repo secret named `RELEASES_TOKEN`: a fine-grained personal access token limited to `quickcut-releases` with **Contents: Read and write**. Without it the step is skipped with a warning.
- To publish by hand instead (uses your own `gh` login):
  ```powershell
  .venv\Scripts\python tools\publish_public.py v0.2.0
  ```

**Updating from inside the app.** An installed QuickCut downloads the installer named in `latest.json`, checks its SHA-256, closes, and runs it with `/SILENT /UPDATE=1` ([`quickcut/selfupdate.py`](../quickcut/selfupdate.py)). The installer waits for QuickCut to exit, then reopens it with the same project if asked (`/REOPEN=1 /PROJECT=…`). Copies run from source open the download in the browser instead.

After changing the updater or the installer script, run the real upgrade test. It installs a separate "QuickCut Upgrade Test" app, clicks through the update, and uninstalls it:
```powershell
.venv\Scripts\python tools\test_upgrade.py
```

- **Dry run:** start **Actions ▸ Release ▸ Run workflow** on a branch. The installer is attached to the run as an artifact and nothing is published.
- **CI:** every push to `main` runs the tests and the packaged-app self-test (**Actions ▸ CI**).
- **ffmpeg for builds:** it's downloaded from this repo's [`deps-ffmpeg-n9.1-55`](https://github.com/DannyMator/quickcut/releases/tag/deps-ffmpeg-n9.1-55) pre-release, a mirror of the pinned BtbN build. To change ffmpeg:
  1. Upload the new zip as a new `deps-ffmpeg-…` pre-release.
  2. Update `packaging/deps.json` (URL, SHA-256, mirror tag).
