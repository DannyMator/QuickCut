"""Project data model. All times are integer frames at the project fps (30)."""
from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass, field, asdict

FPS = 30


@dataclass
class Clip:
    path: str
    src_w: int
    src_h: int
    src_frames: int            # length of the source in project frames
    x: float = 0.0             # canvas position of the cropped region (top-left)
    y: float = 0.0
    w: float = 0.0             # displayed size of the cropped region on canvas
    h: float = 0.0
    crop_l: int = 0            # crop in source pixels
    crop_t: int = 0
    crop_r: int = 0
    crop_b: int = 0
    trim_in: int = 0           # source frame (inclusive)
    trim_out: int = 0          # source frame (exclusive)
    start: int = 0             # composition frame where trim_in plays
    loop: bool = False
    outside: str = "hidden"    # before/after playback: hidden | hold | hold_dim
    visible: bool = True
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])

    @property
    def name(self) -> str:
        return os.path.basename(self.path)

    @property
    def crop_w(self) -> int:
        return max(1, self.src_w - self.crop_l - self.crop_r)

    @property
    def crop_h(self) -> int:
        return max(1, self.src_h - self.crop_t - self.crop_b)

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
            if not self.loop:
                return None
            lt %= self.length
        return self.trim_in + lt

    def display_at(self, t: int):
        """(source frame, mode) shown at composition frame t, or None if nothing shows.
        mode is 'play', 'hold' or 'hold_dim'."""
        if not self.visible:
            return None
        f = self.source_frame_at(t)
        if f is not None:
            return f, "play"
        if self.outside not in OUTSIDE_MODES or self.outside == "hidden":
            return None
        held = self.trim_in if t < self.start else self.trim_out - 1
        return held, self.outside


# value -> label for the "Outside playback" dropdown
OUTSIDE_MODES = {
    "hidden": "Hidden",
    "hold": "Hold first/last frame",
    "hold_dim": "Hold frame, dimmed",
}
DIM_FACTOR = 0.5   # "dimmed" = 50% black over the frame


@dataclass
class Project:
    width: int = 1920
    height: int = 1080
    comp_in: int = 0
    comp_out: int = FPS * 10   # exclusive
    comp_auto: bool = True     # comp_out follows the longest clip
    clips: list[Clip] = field(default_factory=list)  # bottom -> top

    def auto_out(self) -> int:
        ends = [c.end() for c in self.clips if c.visible]
        return max(ends) if ends else FPS * 10

    def refresh_auto(self):
        if self.comp_auto:
            self.comp_out = max(self.comp_in + 1, self.auto_out())

    def find(self, clip_id: str | None) -> Clip | None:
        return next((c for c in self.clips if c.id == clip_id), None)

    # ---- serialisation -------------------------------------------------
    def to_dict(self, base_dir: str | None = None) -> dict:
        d = asdict(self)
        if base_dir:
            for c in d["clips"]:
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
        clips = []
        for c in d.pop("clips", []):
            c = dict(c)
            rel = c.pop("rel_path", None)
            if not os.path.exists(c["path"]) and rel and base_dir:
                cand = os.path.normpath(os.path.join(base_dir, rel))
                if os.path.exists(cand):
                    c["path"] = cand
            clips.append(Clip(**c))
        known = {k: v for k, v in d.items() if k in Project.__dataclass_fields__}
        return Project(clips=clips, **known)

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
