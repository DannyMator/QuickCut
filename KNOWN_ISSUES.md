# Known issues

Minor issues found while reviewing the audio ([#1](https://github.com/DannyMator/quickcut/pull/1)) and text ([#2](https://github.com/DannyMator/quickcut/pull/2)) work for 0.7.0. None of them blocked the release. Delete an entry when it's fixed, and add the fix to `CHANGELOG.md`.

"Seen" means it was reproduced. "From the code" means it was found by reading and still needs reproducing.

## Not tested yet

- **Audible playback.** The review PC had no active audio output, so the sound preview was only tested with a stand-in device. Listen for sync with the picture, and for stutter while dragging the playhead during playback: `MixPlayer.resync()` reopens the audio device on every mouse move.

## Audio

### 1. Splitting a looped track changes what repeats (seen)
- **Steps:** loop a 4 s audio track, put the playhead at 2 s, press **S**.
- **Result:** the first half stops looping and only the second half repeats. Before the split, the whole 4 s repeated.
- **Where:** `MainWindow.split_audio` in `quickcut/main_window.py`.
- **Ideas:** add a third track that loops the full range after the second half, or don't allow splitting looped tracks and say why.

### 2. Raw `.aac` files can get the wrong length (seen)
- **Steps:** add a 30 s raw `.aac` (ADTS) file.
- **Result:** it's read as 31.1 s, so the track ends in silence. ffprobe estimates the length of these files from the bitrate.
- **Where:** `probe_audio` in `quickcut/media.py`.
- **Ideas:** for formats without a stored length, decode the file or count packets (`ffprobe -count_packets`). `probe_audio` also returns 1 frame when a file reports no length at all; the same fix would cover that.

### 3. No message when there's no audio output (seen)
- **Result:** the preview is silent and only the log says why ("No usable audio output").
- **Where:** `open_sink` and `MixPlayer._open_sink` in `quickcut/audio.py`.
- **Ideas:** show it in the status label, as `on_sound_failed` does, or on the mute button.

## Text

### 4. Shrinking a text can lose its outline for good (seen)
- **Steps:** give a text a 3 px outline, resize it to a tenth, then back up.
- **Result:** the outline is 0 afterwards. It's rounded to whole pixels on each resize, so thin outlines also drift with smaller changes. Undo restores it.
- **Where:** `MainWindow.redraw_scaled_texts` in `quickcut/main_window.py`; `TextStyle.outline` in `quickcut/model.py`.
- **Ideas:** store the outline as a fraction of the font size, or as a float, and keep at least 1 px when it was above 0. Growing a text can also push the outline past the panel's 100 px limit (from the code).

### 5. Resizing past 1000 px snaps back (seen)
- **Steps:** resize an 800 px text to twice its size.
- **Result:** it jumps to the size it has at 1000 px (`MAX_TEXT_SIZE`), smaller than where it was dragged. Resizing it again does work, by scaling the image.
- **Where:** `redraw_scaled_texts`.
- **Ideas:** when the font size is capped, keep the width and height the user chose.

### 6. Ctrl+Z does nothing right after adding a text (seen)
- **Steps:** press Ctrl+T, then Ctrl+Z.
- **Result:** the text stays. The cursor is in the text field, which handles Ctrl+Z itself and has nothing to undo. **Edit ▸ Undo** works. For the same reason, Ctrl+Z in the field undoes typing but not a change of colour or size.
- **Where:** `TextPanel` in `quickcut/text_panel.py`.
- **Ideas:** pass Ctrl+Z / Ctrl+Y on to the window when the field has nothing to undo or redo.

### 7. Typing gets slow with many or very large texts (seen)
- **Result:** about 60 ms per key with 10 texts in the project, and about 800 ms per key for a long line at 1000 px.
- **Where:** `MainWindow.draw_texts` checks every text on each key, and `TextImages.get` reads each PNG from disk to do it (`quickcut/text.py`).
- **Ideas:** redraw only the edited text, keep the image sizes in memory, and wait for a short pause in typing before drawing large texts.

### 8. Editing a masked text removes its mask (seen)
- **Result:** any change that alters the size of the drawn text resets the crop, without saying so. This is deliberate (the old mask would cut the new text) but surprising. It would also happen when a project opens on a PC that lacks the font (from the code).
- **Where:** `fit_clip` in `quickcut/text.py`.

## Interface and docs

### 9. The properties panel is slightly too narrow (seen)
- **Result:** at the default window size the panel gets 294 px and the Clip box needs 319 px, so the right edge is cut off, including part of the colour buttons. Dragging the divider fixes it.
- **Where:** `scroll.setMinimumWidth(290)` and `hsplit.setSizes` in `MainWindow._build_ui`.

### 10. The release workflow and tools say this repo is private
- It's public now, so the comments in `.github/workflows/release.yml`, `tools/publish_public.py` and `packaging/fetch_deps.py` are out of date, and so is the original reason for `quickcut-releases`. The app's update check still depends on that repo.
