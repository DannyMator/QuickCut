# Changelog

All notable changes to QuickCut are listed here. Versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.8.2] - 2026-12-30

### Fixed
- **What's New** only showed the notes of the latest version. It now lists every version since yours, and scrolls when there's a lot to read.

## [0.8.1] - 2026-12-30

### Changed
- When there's no usable audio output, the mute button says so instead of the preview just being silent. Connect one and press Play again.

### Fixed
- Raw `.aac` files, and some `.mp3` and `.flac` files, could get the wrong length, which cut off their end or added silence. Tracks already in a project keep their old length; import the file again to correct it.

## [0.8.0] - 2026-12-30

### Added
- **Type on the canvas.** Double-click a text to change its words right there. Click to move the cursor, drag or Shift+click to select, and double-click to select a word. Esc or a click outside the text ends it. New texts start this way too.
- **Split any clip.** S cuts the selected video, GIF, image or text in two at the playhead, as it already did for audio. If a clip loops, only the second part keeps repeating.
- **Rename clips** with F2. Only the name in QuickCut changes, never the file.
- **Numbered copies.** Duplicating or splitting `clip.mp4` adds `clip_002.mp4`, then `clip_003.mp4`.
- **Background colour** for the canvas, under **Composition**.
- **Drag transitions on the timeline.** A thin line marks where each one ends; drag it to change the length.
- **Right-click menus** in the clip list, on the canvas and on the timeline. They act on what's under the mouse: split or cut a clip right there, change its layer, set its outside playback and transitions, show its file in File Explorer, or import at that point.

### Changed
- **+ Add** is now **Import** and **+ Text** is **Add Text**. In the menus, they and **Import Audio…** moved from **Edit** to **File**.
- **Start at playhead** in the Clip panel is now **To playhead**, as in the Audio panel.
- Texts are named after their first 40 characters at most.
- Splitting inside a fade shortens the fade to fit.
- Texts are drawn directly on the canvas and only become images when you export, so long and large texts no longer slow down typing. They're sharp at any zoom, and the export matches the canvas.
- Ctrl+Z and Ctrl+Y in the Text panel are now the same undo as everywhere else, so they also cover the style and position.
- Projects saved with this version may not open in 0.7.0 if a text was resized or cropped. Names and the background colour are lost there.

### Removed
- **Dip to black.** Blend does the same over a black background. Projects that use it get a Blend instead, which looks different where another clip is underneath.
- The **Remove** button under the clip list. Use Delete or **Edit ▸ Remove Clip**.

### Fixed
- Making a text much smaller and larger again could remove its outline.
- Resizing a text past 1000 px snapped back to a smaller size.
- Ctrl+Z did nothing right after adding a text.
- Changing a cropped text removed the crop.
- **Cut in** and **Cut out** did nothing on a clip that's turned off.
- **Show in folder** opened the wrong folder for some file names with a comma.

## [0.7.0] - 2026-12-30

### Added
- **Audio tracks.** Add MP3, WAV, M4A, AAC, FLAC, Ogg, Opus, WMA or AIFF files like any other clip, or use **Edit ▸ Add Audio…** (Ctrl+Shift+I) to take just the sound of a video. Audio tracks sit below the clips and show their waveform. Move, trim, loop, duplicate, split (S) and turn them off on the timeline.
- **Volume, fades and Normalize** for every audio track. Drag the dots on a track, or type a time, to fade in and out. A fade out ends with the composition if that comes first, so long music doesn't stop abruptly.
- **Sound of video clips.** Videos you add keep their sound, with the same volume and fade controls. **Detach** moves it to an audio track.
- **Sound in the preview**, with its own loudness slider and mute button (M) that don't change the export.
- **Text.** **+ Text** (Ctrl+T) adds a text at the playhead. Set the font, size, colour, alignment, outline and shadow in the Text panel. It moves, resizes, layers and trims like an image, and the transitions fade it in and out.
- **Transitions.** Each clip can appear and disappear with a dip to black, a blend, or a blur blend. Overlap two clips to blend one into the other.

### Changed
- Exports include sound (AAC, 48 kHz stereo) when the project has any. Clips in projects saved with 0.6.0 or older stay silent until you turn on **Use the video's sound**.
- "Out follows longest clip" ignores audio while there are clips, so music doesn't add black at the end.
- Clicking the ruler during playback continues from there.
- Projects with audio or transitions open in 0.6.0, but without them. Texts show up there as missing files.

## [0.6.0] - 2026-12-23

### Added
- **Update from inside QuickCut.** When a new version is available, **Update** downloads it in the background while you keep working. Then **Restart to Update** installs it and reopens your project, or **Later** installs it when you close QuickCut. The download is checked before it's used.

### Changed
- Closing QuickCut while previews are still being built no longer keeps it running in the background.

### Notes
- Versions up to 0.5.0 can't update themselves, so moving to this one still means downloading and running the installer once.

### Development
- `tools/test_upgrade.py` installs one test build and updates it to another from inside the app.

## [0.5.0] - 2026-12-23

### Added
- **Images as clips.** Add PNG, JPEG, WebP, BMP or TIFF files next to videos and GIFs. An image starts at 5 seconds and can be made as long as you like: drag either end of its bar, or set **Duration** in the Clip panel. Transparency is kept, and photos show upright. Before and After offer Hidden, Show image, or Show image dimmed.
- **Drag and drop from File Explorer.** Drop any number of files on the window to add them all. On the timeline they start at the mouse (a green line shows where); anywhere else they start at 0. Dropping a folder adds the videos and images directly inside it, and dropping a `.qcut` project opens it.

### Changed
- Files that can't be added are listed in one message instead of one message each.
- Time fields accept up to 24 hours (was 1 hour).
- Projects that contain images need this version; 0.4.0 and older cut each image to a single frame.

### Fixed
- Phone videos stored with a rotation (most portrait recordings) were read with width and height swapped, so they looked stretched and couldn't be exported. In existing projects, remove such a clip and add it again.

## [0.4.0] - 2026-12-23

### Added
- Timeline zoom and pan: scroll to zoom at the mouse, Shift+scroll or middle-drag to pan. F with the mouse over the timeline fits the composition range.
- Export button at the right end of the playback controls.
- Drag a clip, or its name, up or down on the timeline to change its layer.
- A checkbox in front of each clip name on the timeline turns the track on or off.
- **Help ▸ Keyboard & Mouse Shortcuts** (F1) lists every shortcut by area. It replaces the help text at the end of the properties panel.
- A trimmed clip shows its full source length in grey behind the bar.

### Changed
- Outside playback now has separate Before and After settings, and "Loop until comp end" is one of the After options. Existing projects look the same. Projects saved with this version don't open in 0.3.0 or older.
- Moving the composition out marker or editing clips no longer rescales the timeline.
- The Clips panel lists clips in the order they were added and no longer controls layers or visibility.
- The toolbar row is gone; its commands are in the menus.
- The installer's "Create a desktop shortcut" option is now ticked by default. Upgrades keep whatever was chosen at the last install.

## [0.3.0] - 2026-12-23

### Added
- **Update notice.** A few seconds after startup QuickCut checks for a newer version in the background. If there is one, a bar above the editor offers **Download**, **What's New** and **Skip This Version**. Nothing is downloaded or installed without you.
- **Help ▸ Check for Updates…** and **Help ▸ Check for Updates on Startup** (on by default).
- Installers are now also published to the public [quickcut-releases](https://github.com/DannyMator/quickcut-releases/releases/latest) repo, so they can be shared by link.

### Development
- `tools/publish_public.py` publishes a release's installer and `latest.json` to the public repo. The Release workflow runs it when the `RELEASES_TOKEN` secret is set.
- HTTPS checks use Windows' own certificate verification (`truststore`), since Python's default check can fail on Windows.
- `QUICKCUT_UPDATE_URL` overrides the manifest location (`off` disables the check; the tests use it).

## [0.2.0] - 2026-12-23

### Added
- Projects save as **`.qcut`** files. Older `.json` projects still open, and Save As offers to convert them.
- **File ▸ Open Recent** (up to 10 projects). Missing files are greyed out and removed from the list if opening fails.
- A project passed on the command line opens on startup (this is what double-clicking a `.qcut` file will use).
- A menu bar: File, Edit, View, Tools, Help.
- **Tools ▸ Clear Preview Cache…** and **Preview Cache Limit…** (default 2 GB). The least recently used previews are pruned at startup.
- **Help ▸ About** shows the version, the ffmpeg version and path, the Qt version, the data folder and license notes.
- An app icon (window, taskbar, About). `tools/make_icon.py` regenerates it.
- **A Windows installer** (`build.ps1` → `dist\QuickCut-Setup-<version>.exe`, about 65 MB):
  - Installs per user with no admin prompt, adds a Start menu entry and an optional desktop shortcut, and registers `.qcut` files.
  - Upgrades in place, and the uninstaller removes the preview cache.
- **ffmpeg 9.1 is bundled** (BtbN GPL shared build, pinned with a SHA-256), so no separate ffmpeg install is needed.
- Third-party license notices for FFmpeg, Qt/PySide6 and Python are installed with the app.
- `QuickCut.exe --self-test <report>` checks a packaged app (used by the build).
- A log file at `%LOCALAPPDATA%\QuickCut\logs\quickcut.log`, and an error dialog for unexpected crashes that links to the log.

### Development
- `tools/release.py`: `bump` sets the version and dates the changelog; `notes` prints a version's notes; `check` compares a tag with the version.
- GitHub Actions:
  - **CI** runs the tests and the packaged-app self-test on every push to `main`.
  - **Release** builds the installer and publishes a GitHub Release for each `v*.*.*` tag. It can also be started by hand as a dry run.
- The pinned ffmpeg zip is mirrored in this repo's releases, so builds don't depend on BtbN keeping old builds.

### Changed
- The preview cache and logs moved to `%LOCALAPPDATA%\QuickCut` (was a `cache/` folder next to the code).
- Settings are stored as `QuickCut`. Your last-used folders are copied once from the old Clip Composer.
- File dialogs start in Videos / Documents when no folder has been used yet.
- QuickCut looks for ffmpeg next to the app first (bundled), then on PATH. The error message explains how to fix it when neither is found.

## [0.1.0] - 2026-12-23
First version in its own repository, moved from the Lotus portfolio `_composer` tool.

### Features
- Place several MP4/GIF clips on a canvas (1920×1080, 1080×1080, 1080×1350, 1080×1920, 1280×720 or a custom size).
- Blue corner handles resize a clip (aspect ratio locked, Shift = free). Orange edge handles mask it.
- Ctrl+drag moves the image inside its mask; Ctrl+drag on a corner scales it inside the mask.
- Clips snap to canvas edges, the canvas centre and other clips (Alt turns snapping off).
- Timeline with clip offset, trim in/out, loop, and a composition in/out range.
- "Outside playback" per clip: hidden, hold first/last frame, or hold frame dimmed (50% black).
- Undo/redo, duplicate clip, layer order, and hiding clips.
- Save/load projects as JSON.
- Export to H.264 MP4 (CRF 18, 30 fps) from the original files, with progress.

### Fixed
- Looping clips no longer drop a frame at loop seams in exports.
