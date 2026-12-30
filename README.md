# QuickCut

QuickCut is a small Windows app for combining videos, GIFs, images, text and audio on one canvas and exporting the result as a single MP4. Use it for side-by-side comparisons, looping showcases, social posts and short reels.

![The QuickCut window: clips on the left, the canvas in the middle, properties on the right and the timeline below](docs/screenshot.png)

**What you can do with it**

- **Arrange clips freely.** Place, resize, crop and layer clips on a canvas of any size, with presets for 16:9, 1:1, 4:5 and 9:16.
- **Time them on a timeline.** Trim, loop, or freeze a clip on its first or last frame.
- **Add text** with your own fonts, colours, outline and shadow.
- **Mix sound.** Add music, keep or detach a video's own sound, and set volume and fades.
- **Add transitions:** blend or blur blend.
- **Export an MP4** made from your original files, which are never changed.

**Contents:** [Install](#install) · [Your first video](#your-first-video) · [Using QuickCut](#using-quickcut) · [Shortcuts](#shortcuts) · [Troubleshooting](#troubleshooting)

## Install

You need 64-bit Windows 10 or 11. Everything else is included.

1. Download `QuickCut-Setup-<version>.exe` from the [latest release](https://github.com/DannyMator/quickcut-releases/releases/latest).
2. Run it. If Windows shows *"Windows protected your PC"*, choose **More info ▸ Run anyway**. The warning appears because the installer isn't code-signed.
3. Follow the steps. You don't need administrator rights if you install just for yourself. You can also choose to add a desktop shortcut and to open `.qcut` project files with QuickCut.
4. Open QuickCut from the Start menu.

### Updates

QuickCut checks for a new version when it starts and shows a bar at the top when there is one. Choose **Update** to download it while you keep working, then:

- **Restart to Update** installs it and reopens your project.
- **Later** installs it when you close QuickCut.

You can also check from **Help ▸ Check for Updates…**, or turn off the automatic check with **Help ▸ Check for Updates on Startup**. Version 0.5.0 and older can't update themselves: download and run the new installer once.

## Your first video

1. **Choose a canvas size** under **Composition**, on the right.
2. **Add your clips.** Drag files from File Explorer onto the window, or press **Ctrl+I**.
3. **Arrange them.** Drag a clip on the canvas to move it, and drag a blue corner to resize it.
4. **Set the timing.** On the timeline, drag a bar to change when the clip starts, or drag its ends to trim it.
5. **Preview** with **Space**.
6. **Export** with the **Export** button above the timeline, or **Ctrl+E**.

Save your project with **Ctrl+S** if you want to come back to it.

## Using QuickCut

The window has four areas: the **Clips** list on the left, the **canvas** in the middle, the **properties** of the selected clip on the right, and the **timeline** at the bottom.

### Add files

Drag files onto the window, or use **Import** (Ctrl+I).

| Type | Formats |
|---|---|
| Video | MP4, MOV, M4V, WebM, MKV, AVI |
| GIF | GIF, set to loop when added |
| Image | PNG, JPEG, WebP, BMP, TIFF. Transparency is kept. |
| Audio | MP3, WAV, M4A, AAC, FLAC, Ogg, Opus, WMA, AIFF |

- Files dropped on the timeline start at the mouse. Dropped anywhere else, they start at 0.
- Dropping a folder adds the files directly inside it, but not those in its subfolders.
- To use only the sound of a video, choose **File ▸ Import Audio…** (Ctrl+Shift+I).

### Right-click menus

Right-click to get the actions for what's under the mouse:

- **A clip in the list, on the canvas or on the timeline:** turn it on or off, rename, duplicate or delete it, and more, depending on where you click. For example, the canvas has sizes and layers, and the list and timeline have **Show in File Explorer**.
- **A bar on the timeline:** also **Split Here**, **Cut In Here** and **Cut Out Here**, which use the mouse position instead of the playhead, plus **Set Outside Playback** and **Set Transition**.
- **The ruler:** set the composition's In or Out point there.
- **An empty spot:** import files or add text. On the timeline, they start at the mouse.

### Set up the canvas

Under **Composition**, pick a preset or type a **Width** and **Height**. **Background** sets the colour that shows where no clip is; it's black unless you change it.

**In** and **Out** set which part of the timeline is played and exported. You can also drag the yellow markers on the ruler, or press **I** or **O** to set them at the playhead. With **Out follows longest clip** on, the end adjusts as you edit. Audio doesn't count towards it while there are clips, so long music won't leave a black ending.

### Position and resize

- **Move:** drag the clip. It snaps to the canvas edges, the canvas centre and other clips. Hold **Alt** to turn snapping off.
- **Resize:** drag a **blue corner**. Hold **Shift** to change the proportions.
- **Quick sizes:** in the Clip panel, **Fit** shows the whole clip, **Fill** covers the canvas, **100%** uses the original size and **Center** centres it.
- **Exact values:** type the position and size in the Clip panel.

### Crop

- **Crop a side:** drag an **orange edge**.
- **Move the picture inside the crop:** hold **Ctrl** and drag the clip.
- **Scale the picture inside the crop:** hold **Ctrl** and drag a corner.
- **Start over:** choose **Reset crop** in the Clip panel.

### Layers

The top track on the timeline is the front layer. Drag a bar or a clip's name up or down to reorder the layers. Clear the checkbox beside a name to leave that track out of the preview and the export.

### Rename clips

Select a clip and press **F2** to give it a name of your own, up to 40 characters. Only the name in QuickCut changes, never the file. A text is named after its words until you rename it. To go back to the original name, clear the name.

Copies are numbered: duplicating or splitting `clip.mp4` adds `clip_002.mp4`, then `clip_003.mp4`.

### Timing, trimming and looping

- **Change when a clip starts:** drag its bar sideways.
- **Trim:** drag either end of the bar. The grey part shows what was trimmed away, and you can drag it back at any time.
- **Use the playhead:** **To playhead**, **Cut in** and **Cut out** in the Clip panel move or trim the clip to the current frame.
- **Split:** press **S** to cut the selected clip in two at the playhead. The two parts can then be moved, trimmed and styled apart. If the clip loops, only the second part keeps repeating. A transition or fade that doesn't fit in its part is shortened.
- **Images and text** last 5 seconds when added. Drag either end or set **Duration** to make them any length.

**Outside playback** in the Clip panel sets what a clip shows before it starts and after it ends:

| Option | Result |
|---|---|
| Hidden | Nothing |
| Hold first frame / Hold last frame | Freezes on that frame |
| Dimmed | The same freeze, darkened by half |
| Loop until comp end (After only) | Repeats the trimmed clip until the **Out** point |

For images and text, the choices are **Hidden**, **Show image** and **Show image, dimmed**.

### Text

Press **Ctrl+T** or **Add Text** to add text at the playhead, then type. **Double-click** a text on the canvas to change its words: click to move the cursor, drag to select, and press **Esc** or click outside the text when you're done. The Text panel has the same words, plus the font, size, bold, italic, colour, alignment, outline and shadow. You can move, resize, layer and trim text like an image.

- To fade text in or out, set its **Transitions** to **Blend**.
- Projects store the font's name, not the font itself. To edit a project on another PC, install the font there too.
- Resizing a text changes its font size and outline with it, so it stays sharp.
- A crop keeps covering the same share of the text when you change the words or style. While you type on the canvas, the cropped part shows faintly.
- Ctrl+Z and Ctrl+Y work while you're typing, and cover the words, the style and the position.

### Transitions

Under **Transitions** in the Clip panel, choose how the clip appears (**In**) and disappears (**Out**), and how long that takes:

- **Blend** fades from or to whatever is below the clip. With nothing below it, that's the background, so on black it fades from or to black.
- **Blur blend** does the same while going out of focus.

To change how long a transition takes, you can also drag the thin line where it ends on the timeline. To blend one clip into another, overlap them.

### Sound

Audio tracks sit below the clips on the timeline and show their waveform. Move and trim them like any other clip. Select a track to see its **Audio** panel:

- **Volume:** 0 dB leaves the sound as it is. **Normalize** makes it as loud as it can be without distorting.
- **Fades:** set **Fade in** and **Fade out**, or drag the dots at the top of the track. A fade out finishes at the **Out** point if the track runs past it.
- **Loop until comp end** repeats the track.
- **Split** (**S**) cuts the track in two at the playhead. If the track loops, only the second half keeps repeating, so avoid splitting it if you want the whole sound to repeat.

**A video's own sound** is included when you add the video. Select the clip to change its volume and fades, clear **Use the video's sound** to silence it, or choose **Detach** to move the sound to its own audio track.

The speaker button (**M**) and the slider beside **Export** only change what you hear in the preview, not the exported video.

### Preview and move around

| | Canvas | Timeline |
|---|---|---|
| Zoom | Wheel | Wheel |
| Pan | Middle-drag | Middle-drag, or Shift+wheel |
| Fit in view | **F** | **F**, with the mouse over the timeline |

Click or drag on the ruler to move the playhead. **Space** plays and pauses, and **←** and **→** step one frame. The preview uses smaller copies of your clips, so exports look sharper.

### Save and open projects

**Ctrl+S** saves your project as a `.qcut` file. Open it again by double-clicking it, dropping it on the window, or using **File ▸ Open Recent**.

A project links to your clips and doesn't contain them. To move a project or copy it to another PC, move the clips with it and keep them in the same place relative to the `.qcut` file.

### Export

Choose **Export** (Ctrl+E), then a name and folder. When it's done, **Show in folder** opens the video's location.

Exports are high-quality H.264 MP4 files at 30 frames per second, in the canvas size, with AAC stereo sound if the project has any. You need at least one visible clip, so a project with only audio can't be exported.

## Shortcuts

Press **F1** in the app for the full list, including mouse gestures.

| Playback | | Editing | | Project | |
|---|---|---|---|---|---|
| Space | Play or pause | Ctrl+I | Import clips | Ctrl+N | New |
| ← / → | Step 1 frame | Ctrl+Shift+I | Import audio | Ctrl+O | Open |
| Shift+← / → | Step 10 frames | Ctrl+T | Add text | Ctrl+S | Save |
| Home | Go to the In point | Ctrl+D | Duplicate | Ctrl+Shift+S | Save as |
| I / O | Set In / Out | S | Split | Ctrl+E | Export |
| M | Mute the preview | Delete | Remove | F | Fit in view |
| | | Ctrl+Z / Ctrl+Y | Undo / redo | F1 | All shortcuts |
| | | F2 | Rename | | |

## Troubleshooting

**"These files weren't found" when opening a project.** The clips were moved, renamed or deleted. Put them back where they were, or in the same place relative to the project file, then open the project again.

**There's no sound in the preview.** Check that the preview isn't muted (**M**) and that Windows has a working sound output. The export includes the sound either way.

**A video from an older project is silent.** Projects saved with 0.6.0 or older keep their videos silent. Select the clip and turn on **Use the video's sound**.

**An `.aac` track ends in silence.** The length of these files can be misread. Trim the end of the track, or convert the file to M4A or WAV first.

**The properties on the right are cut off.** Drag the divider between the canvas and the panel to make it wider.

**QuickCut uses a lot of disk space.** It stores preview copies of your clips, up to 2 GB by default. Change that with **Tools ▸ Preview Cache Limit…**, or delete them with **Tools ▸ Clear Preview Cache…**. Your clips and projects aren't affected.

**Something went wrong.** **Tools ▸ Open Log Folder** shows the log file, which helps when you report a problem.

**Uninstalling.** Remove QuickCut from Windows **Settings ▸ Apps**. This deletes the previews and keeps your projects, settings and logs.

---

See the [changelog](docs/CHANGELOG.md) for what's new in each version. QuickCut is proprietary software; see the [license](LICENSE). It uses FFmpeg and Qt for Python, each under its own license.
