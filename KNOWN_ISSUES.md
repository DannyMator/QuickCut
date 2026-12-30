# Known issues

Minor issues found while reviewing the audio ([#1](https://github.com/DannyMator/quickcut/pull/1)) and text ([#2](https://github.com/DannyMator/quickcut/pull/2)) work for 0.7.0. None of them blocked the release. Delete an entry when it's fixed, and add the fix to `CHANGELOG.md`.

"Seen" means it was reproduced. "From the code" means it was found by reading and still needs reproducing.

## Not tested yet

- **Audible playback.** The review PC had no active audio output, so the sound preview was only tested with a stand-in device. Listen for sync with the picture, and for stutter while dragging the playhead during playback: `MixPlayer.resync()` reopens the audio device on every mouse move.

## Audio

### 1. Raw `.aac` files can get the wrong length (seen)
- **Steps:** add a 30 s raw `.aac` (ADTS) file.
- **Result:** it's read as 31.1 s, so the track ends in silence. ffprobe estimates the length of these files from the bitrate.
- **Where:** `probe_audio` in `quickcut/media.py`.
- **Ideas:** for formats without a stored length, decode the file or count packets (`ffprobe -count_packets`). `probe_audio` also returns 1 frame when a file reports no length at all; the same fix would cover that.

### 2. No message when there's no audio output (seen)
- **Result:** the preview is silent and only the log says why ("No usable audio output").
- **Where:** `open_sink` and `MixPlayer._open_sink` in `quickcut/audio.py`.
- **Ideas:** show it in the status label, as `on_sound_failed` does, or on the mute button.

## Interface and docs

### 3. The properties panel is slightly too narrow (seen)
- **Result:** at the default window size the panel gets 294 px and the Clip box needs 319 px, so the right edge is cut off, including part of the colour buttons. Dragging the divider fixes it.
- **Where:** `scroll.setMinimumWidth(290)` and `hsplit.setSizes` in `MainWindow._build_ui`.

### 4. The release workflow and tools say this repo is private
- It's public now, so the comments in `.github/workflows/release.yml`, `tools/publish_public.py` and `packaging/fetch_deps.py` are out of date, and so is the original reason for `quickcut-releases`. The app's update check still depends on that repo.
