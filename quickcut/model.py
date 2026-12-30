"""Project data model. All times are integer frames at the project fps (30)."""
from __future__ import annotations

import copy
import json
import os
import uuid
from dataclasses import dataclass, field, asdict

FPS = 30
STILL_FRAMES = FPS * 5     # length of a newly added image
MAX_TEXT_SIZE = 9999       # pixels; as far as the Text panel goes
MAX_NAME = 40              # characters in the name of a text, and in names people type
MIN_DB, MAX_DB = -60.0, 24.0       # volume range; the bottom of it is silence
AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".oga", ".opus", ".wma",
              ".aif", ".aiff")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".jfif", ".webp", ".bmp", ".tif", ".tiff")


def new_id() -> str:
    return uuid.uuid4().hex[:8]


def is_image(path: str) -> bool:
    return path.lower().endswith(IMAGE_EXTS)


def is_audio(path: str) -> bool:
    return path.lower().endswith(AUDIO_EXTS)


class Timed:
    """Timing shared by everything that has a track: clips and audio."""
    is_still = False

    @property
    def name(self) -> str:
        """What it's called in the app: the name it was given, or its own. Copies are numbered:
        clip.mp4, clip_002.mp4."""
        name = self.label or self.own_name
        if self.number < 2:
            return name
        # a name people typed may end in anything, so only the file's own extension counts
        ext = os.path.splitext(self.path)[1]
        stem, ext = ((name[:-len(ext)], ext) if ext and name.lower().endswith(ext.lower())
                     else (name, ""))
        end = f"_{self.number:03d}{ext}"
        if self.label or not self.path:
            stem = stem[:MAX_NAME - len(end)].rstrip(" …")
        return stem + end

    @property
    def own_name(self) -> str:
        return os.path.basename(self.path)

    def rename(self, name: str):
        """Change the name shown in the app, never the file. Its own name, or none at all,
        undoes that."""
        name = " ".join(name.split())
        self.label = "" if name == self.own_name else name[:MAX_NAME].rstrip()
        self.number = 1

    def split(self, t: int) -> "Timed | None":
        """Cut it in two at composition frame t. This keeps the part before; the part after is
        returned. None if t isn't inside the first pass. A loop goes on with just that part."""
        if not self.start < t < self.end():
            return None
        d = copy.deepcopy(self)
        d.id = new_id()
        n, rest = t - self.start, self.end() - t
        d.start = t
        d.set_trim(self.trim_in + n, self.trim_out)
        self.set_trim(self.trim_in, self.trim_in + n)
        self.fade_in, self.fade_out = min(self.fade_in, n), 0
        d.fade_in = 0
        if not self.loops:
            d.fade_out = min(d.fade_out, rest)
        return d

    @property
    def is_cut(self) -> bool:
        """True when only part of the source plays."""
        return not self.is_still and (self.trim_in > 0 or self.trim_out < self.src_frames)

    def set_trim(self, trim_in: int, trim_out: int):
        """Set both trim points, kept inside the source and at least a frame apart."""
        if self.is_still:
            trim_in, trim_out = 0, trim_out - trim_in
        else:
            trim_in = min(max(0, trim_in), self.src_frames - 1)
            trim_out = min(trim_out, self.src_frames)
        self.trim_in, self.trim_out = trim_in, max(trim_out, trim_in + 1)

    @property
    def length(self) -> int:
        return max(1, self.trim_out - self.trim_in)

    def end(self) -> int:
        """End of the first (un-looped) pass on the composition timeline."""
        return self.start + self.length

    def source_frame_at(self, t: int) -> int | None:
        """Source frame shown at composition frame t, or None if inactive."""
        if not self.visible or t < self.start:
            return None
        lt = t - self.start
        if lt >= self.length:
            if not self.loops:
                return None
            lt %= self.length
        return self.trim_in + lt

    # ---- sound -------------------------------------------------------------
    @property
    def has_sound(self) -> bool:
        """Whether it can be heard at all (volume aside)."""
        return self.visible

    def sound_span(self, comp_in: int, comp_out: int) -> tuple[int, int] | None:
        """Composition frames (from, to) where it's heard, or None."""
        a = max(self.start, comp_in)
        b = comp_out if self.loops else min(self.end(), comp_out)
        return (a, b) if self.has_sound and b > a else None

    def fades(self, span: tuple[int, int]) -> tuple[int, int]:
        """Fade lengths that fit in the span. They run from its first and to its last frame, so
        music that is cut off by the end of the composition still fades out."""
        n = span[1] - span[0]
        fade_in = min(self.fade_in, n)
        return fade_in, min(self.fade_out, n - fade_in)


@dataclass
class TextStyle:
    """What a text clip says and how it looks. Sizes are canvas pixels."""
    text: str = "Text"
    font: str = "Arial"
    size: float = 96           # whole until the text is resized on the canvas
    bold: bool = False
    italic: bool = False
    color: str = "#ffffff"
    align: str = "center"      # left, center or right
    outline: float = 0
    outline_color: str = "#000000"
    shadow: bool = False


@dataclass
class Clip(Timed):
    path: str                  # text clips: empty
    src_w: int                 # text clips: the size of the text, with fractions
    src_h: int
    src_frames: int            # length of the source in project frames (images: 1, unused)
    x: float = 0.0             # canvas position of the cropped region (top-left)
    y: float = 0.0
    w: float = 0.0             # displayed size of the cropped region on canvas
    h: float = 0.0
    crop_l: int = 0            # crop in source pixels (text clips: with fractions)
    crop_t: int = 0
    crop_r: int = 0
    crop_b: int = 0
    trim_in: int = 0           # source frame (inclusive)
    trim_out: int = 0          # source frame (exclusive)
    start: int = 0             # composition frame where trim_in plays
    before: str = "hidden"     # shown before playback, see BEFORE_MODES
    after: str = "hidden"      # shown after playback, see AFTER_MODES
    visible: bool = True
    has_audio: bool | None = None   # the file has sound; None = not looked at yet
    muted: bool = False        # leave the file's own sound out
    volume: float = 0.0        # dB, see MIN_DB / MAX_DB
    fade_in: int = 0           # frames
    fade_out: int = 0
    trans_in: str = "none"     # how it appears, see TRANSITIONS
    trans_in_len: int = FPS // 2
    trans_out: str = "none"    # how it disappears
    trans_out_len: int = FPS // 2
    text: TextStyle | None = None   # set for text clips
    label: str = ""            # the name it was given, if any
    number: int = 1            # from 2 on: a copy, with the number in its name
    id: str = field(default_factory=new_id)

    @property
    def is_still(self) -> bool:
        """An image or text: trim_in stays 0 and trim_out is its length, with no upper limit."""
        return self.text is not None or is_image(self.path)

    @property
    def own_name(self) -> str:
        if self.text:
            name = " ".join(self.text.text[:200].split()) or "Text"
            return name if len(name) <= MAX_NAME else name[:MAX_NAME - 1].rstrip() + "…"
        return os.path.basename(self.path)

    def split(self, t: int) -> "Clip | None":
        d = super().split(t)
        if d:
            # what happens at the cut goes; what's left has to fit in its part
            self.after = d.before = "hidden"
            self.trans_out = d.trans_in = "none"
            if self.before == "hidden":
                self.trans_in_len = max(1, min(self.trans_in_len, self.length - 1))
            if d.after == "hidden":
                d.trans_out_len = max(1, min(d.trans_out_len, d.length - 1))
        return d

    @property
    def crop_w(self) -> int:
        return max(1, self.src_w - self.crop_l - self.crop_r)

    @property
    def crop_h(self) -> int:
        return max(1, self.src_h - self.crop_t - self.crop_b)

    @property
    def loops(self) -> bool:
        return self.after == "loop"

    @property
    def has_sound(self) -> bool:
        return self.visible and bool(self.has_audio) and not self.muted

    def display_at(self, t: int):
        """(source frame, mode) shown at composition frame t, or None if nothing shows.
        mode is 'play', 'hold' or 'hold_dim'."""
        if not self.visible:
            return None
        f = self.source_frame_at(t)
        if f is not None:
            return f, "play"
        held, mode = ((self.trim_in, self.before) if t < self.start
                      else (self.trim_out - 1, self.after))
        return (held, mode) if mode in HOLD_MODES else None

    def transitions(self, comp_in: int, comp_out: int) -> tuple[int, int, int, int] | None:
        """(first frame shown, frame after the last, transition in length, out length) inside
        the comp range, held frames and loops included; None if it never shows."""
        a = comp_in if self.before in HOLD_MODES else max(self.start, comp_in)
        b = comp_out if self.after != "hidden" else min(self.end(), comp_out)
        if not self.visible or b <= a:
            return None
        n_in = min(self.trans_in_len, b - a - 1) if self.trans_in != "none" else 0
        n_out = min(self.trans_out_len, b - a - 1 - n_in) if self.trans_out != "none" else 0
        return a, b, n_in, n_out

    def transition_at(self, t: int, comp_in: int, comp_out: int) -> tuple[str, float]:
        """(kind, how far the clip has appeared: 0..1) at composition frame t."""
        shown = self.transitions(comp_in, comp_out)
        if shown:
            a, b, n_in, n_out = shown
            if a <= t < a + n_in:
                return self.trans_in, (t - a) / n_in
            if b - 1 - n_out < t < b:
                return self.trans_out, (b - 1 - t) / n_out
        return "none", 1.0

    @property
    def blur(self) -> float:
        """Strongest blur of a blur blend: standard deviation in canvas pixels."""
        return max(1.0, min(self.w, self.h) * BLUR_SHARE)

    @staticmethod
    def from_dict(d: dict) -> "Clip":
        d = dict(d)
        # up to 0.3.0: one "outside" mode for both sides, plus a separate loop switch
        outside, loop = d.pop("outside", "hidden"), d.pop("loop", False)
        d.setdefault("before", outside)
        d.setdefault("after", "loop" if loop else outside)
        # up to 0.6.0: exports were silent, so older projects stay silent until unmuted
        d.setdefault("muted", "has_audio" not in d)
        # up to 0.7.0: there was a dip to black
        for k in ("trans_in", "trans_out"):
            if d.get(k) == "dip":
                d[k] = "blend"
        if d.get("text"):
            d["text"] = TextStyle(**{k: v for k, v in d["text"].items()
                                     if k in TextStyle.__dataclass_fields__})
        return Clip(**{k: v for k, v in d.items() if k in Clip.__dataclass_fields__})


@dataclass
class AudioClip(Timed):
    """Sound on a track of its own: an audio file, or the sound of a video."""
    path: str
    src_frames: int            # length of the source in project frames
    trim_in: int = 0           # source frame (inclusive)
    trim_out: int = 0          # source frame (exclusive)
    start: int = 0             # composition frame where trim_in plays
    loop: bool = False         # repeat until the end of the composition
    visible: bool = True       # the track is on
    volume: float = 0.0        # dB
    fade_in: int = 0           # frames
    fade_out: int = 0
    label: str = ""            # the name it was given, if any
    number: int = 1            # from 2 on: a copy, with the number in its name
    id: str = field(default_factory=new_id)

    @property
    def loops(self) -> bool:
        return self.loop

    def split(self, t: int) -> "AudioClip | None":
        d = super().split(t)
        if d:
            self.loop = False
        return d

    @staticmethod
    def from_dict(d: dict) -> "AudioClip":
        return AudioClip(**{k: v for k, v in d.items() if k in AudioClip.__dataclass_fields__})


# value -> label for the "Outside playback" dropdowns
BEFORE_MODES = {
    "hidden": "Hidden",
    "hold": "Hold first frame",
    "hold_dim": "Hold first frame, dimmed",
}
AFTER_MODES = {
    "hidden": "Hidden",
    "hold": "Hold last frame",
    "hold_dim": "Hold last frame, dimmed",
    "loop": "Loop until comp end",
}
STILL_MODES = {            # images, both before and after
    "hidden": "Hidden",
    "hold": "Show image",
    "hold_dim": "Show image, dimmed",
}
HOLD_MODES = ("hold", "hold_dim")
TRANSITIONS = {
    "none": "None",
    "blend": "Blend",
    "blur": "Blur blend",
}
BLUR_SHARE = 0.04  # blur blend: strongest blur, as a share of the clip's shorter side
DIM_FACTOR = 0.5   # "dimmed" = 50% black over the frame


@dataclass
class Project:
    width: int = 1920
    height: int = 1080
    background: str = "#000000"    # shows where no clip is
    comp_in: int = 0
    comp_out: int = FPS * 10   # exclusive
    comp_auto: bool = True     # comp_out follows the longest clip
    clips: list[Clip] = field(default_factory=list)  # bottom -> top
    added: list[str] = field(default_factory=list)   # clip ids in the order they were added
    audio: list[AudioClip] = field(default_factory=list)   # audio tracks, top -> bottom

    def __post_init__(self):
        self._sync_added()

    def _sync_added(self):
        ids = [c.id for c in self.clips]
        self.added = [i for i in self.added if i in ids]
        self.added += [i for i in ids if i not in self.added]

    def add_clip(self, c: Clip, index: int | None = None):
        """Add a clip on top, or at a layer index."""
        self.clips.insert(len(self.clips) if index is None else index, c)
        self._sync_added()

    def number_copy(self, d: Clip | AudioClip):
        """Give a copy that's about to be added the next free number in its name."""
        same = [c.number for c in self.tracks()
                if (c.label or c.own_name) == (d.label or d.own_name)]
        taken = {c.name.lower() for c in self.tracks()}
        d.number = max([1, *same]) + 1
        while d.name.lower() in taken:
            d.number += 1

    def split_clip(self, c: Clip | AudioClip, t: int) -> Clip | AudioClip | None:
        """Cut a clip or audio track in two at frame t and return the new, second part."""
        d = c.split(t)
        if d:
            self.number_copy(d)
        if d and isinstance(c, AudioClip):
            self.audio.insert(self.audio.index(c) + 1, d)
        elif d:
            self.add_clip(d, self.clips.index(c) + 1)
            self.added.remove(d.id)
            self.added.insert(self.added.index(c.id) + 1, d.id)
        return d

    def _layer(self, c: Clip | AudioClip) -> tuple[list, int, int]:
        """(the list it's in, its index there, the step that takes it one track up)"""
        tracks, up = (self.audio, -1) if isinstance(c, AudioClip) else (self.clips, 1)
        return tracks, tracks.index(c), up

    def can_move(self, c: Clip | AudioClip) -> tuple[bool, bool]:
        """Whether there's a track of its kind (above, below) it. Audio stays below the clips."""
        tracks, i, up = self._layer(c)
        return 0 <= i + up < len(tracks), 0 <= i - up < len(tracks)

    def move_layer(self, c: Clip | AudioClip, where: str):
        """where: "top", "up", "down" or "bottom", as seen on the timeline."""
        tracks, i, up = self._layer(c)
        last = len(tracks) - 1
        to = {"top": last if up > 0 else 0, "up": i + up, "down": i - up,
              "bottom": 0 if up > 0 else last}[where]
        tracks.insert(min(max(0, to), last), tracks.pop(i))

    def remove_clip(self, c: Clip | AudioClip):
        (self.audio if isinstance(c, AudioClip) else self.clips).remove(c)
        self._sync_added()

    def tracks(self) -> list[Clip | AudioClip]:
        """Everything on the timeline."""
        return [*self.clips, *self.audio]

    def clips_by_added(self) -> list[Clip]:
        self._sync_added()
        return sorted(self.clips, key=lambda c: self.added.index(c.id))

    def auto_out(self) -> int:
        """End of the longest clip. Audio only counts when there's nothing to see, so music
        longer than the video doesn't add black at the end."""
        ends = ([c.end() for c in self.clips if c.visible]
                or [c.end() for c in self.audio if c.visible])
        return max(ends) if ends else FPS * 10

    def refresh_auto(self):
        if self.comp_auto:
            self.comp_out = max(self.comp_in + 1, self.auto_out())

    def find(self, clip_id: str | None) -> Clip | AudioClip | None:
        return next((c for c in self.tracks() if c.id == clip_id), None)

    # ---- serialisation -------------------------------------------------
    def to_dict(self, base_dir: str | None = None) -> dict:
        d = asdict(self)
        if base_dir:
            for c in d["clips"] + d["audio"]:
                if c.get("text"):
                    continue             # it has no file
                try:
                    c["rel_path"] = os.path.relpath(c["path"], base_dir)
                except ValueError:  # different drive
                    pass
        return d

    def dumps(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)

    @staticmethod
    def from_dict(d: dict, base_dir: str | None = None) -> "Project":
        d = dict(d)

        def located(c: dict) -> dict:
            c = dict(c)
            rel = c.pop("rel_path", None)
            if not os.path.exists(c["path"]) and rel and base_dir:
                cand = os.path.normpath(os.path.join(base_dir, rel))
                if os.path.exists(cand):
                    c["path"] = cand
            return c

        clips = [Clip.from_dict(located(c)) for c in d.pop("clips", [])]
        audio = [AudioClip.from_dict(located(c)) for c in d.pop("audio", [])]
        known = {k: v for k, v in d.items() if k in Project.__dataclass_fields__}
        return Project(clips=clips, audio=audio, **known)

    @staticmethod
    def loads(s: str) -> "Project":
        return Project.from_dict(json.loads(s))

    def save(self, path: str):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(os.path.dirname(path)), f, indent=2)

    @staticmethod
    def load(path: str) -> "Project":
        with open(path, encoding="utf-8") as f:
            return Project.from_dict(json.load(f), os.path.dirname(path))


def fmt_time(frames: int) -> str:
    s, f = divmod(max(0, int(frames)), FPS)
    m, s = divmod(s, 60)
    return f"{m:02d}:{s:02d}:{f:02d}"
