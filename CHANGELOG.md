# Changelog

All notable changes to QuickCut are listed here. Versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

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
