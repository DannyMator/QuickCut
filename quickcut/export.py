"""Turn a Project into an ffmpeg command that renders from the original files."""
from __future__ import annotations

import os
import tempfile

from .media import PREMULTIPLY, UNPREMULTIPLY, ffmpeg_path
from .model import DIM_FACTOR, FPS, HOLD_MODES, Clip, Project


def _even(v: float) -> int:
    return max(2, int(round(v / 2.0)) * 2)


def occurrences(c: Clip, comp_in: int, comp_out: int):
    """Yield (src_start, length, out_offset) segments of clip c inside the comp range."""
    d = c.length
    k = 0 if not c.loops else max(0, (comp_in - c.start) // d)
    while True:
        occ = c.start + k * d
        if occ >= comp_out:
            break
        a, b = max(occ, comp_in), min(occ + d, comp_out)
        if b > a:
            yield c.trim_in + (a - occ), b - a, a - comp_in
        if not c.loops:
            break
        k += 1


def holds(c: Clip, comp_in: int, comp_out: int):
    """Yield (src_frame, length, out_offset, dimmed) for held spans inside the comp range."""
    for mode, src, a, b in ((c.before, c.trim_in, comp_in, min(c.start, comp_out)),
                            (c.after, c.trim_out - 1, max(c.end(), comp_in), comp_out)):
        if mode in HOLD_MODES and b > a:
            yield src, b - a, a - comp_in, mode == "hold_dim"


def build_command(p: Project, out_path: str, crf: int = 18) -> tuple[list[str], str, int]:
    """Return (ffmpeg args, filter script path, total frames)."""
    total = max(1, p.comp_out - p.comp_in)
    W, H = _even(p.width), _even(p.height)
    args = [ffmpeg_path(), "-y", "-hide_banner", "-nostats", "-progress", "pipe:1"]
    graph = [f"color=c=black:s={W}x{H}:r={FPS}:d={total / FPS:.6f}[base]"]
    last = "base"
    n = 0
    for c in p.clips:  # bottom -> top
        if not c.visible:
            continue
        cw, ch = c.crop_w, c.crop_h
        ow, oh = _even(c.w), _even(c.h)
        look = (f"crop={cw}:{ch}:{c.crop_l}:{c.crop_t}:exact=1,"
                f"scale={ow}:{oh}:flags=lanczos")
        segments = []
        k = 1 - DIM_FACTOR
        dim = f",colorchannelmixer=rr={k}:gg={k}:bb={k}"
        plays = list(occurrences(c, p.comp_in, p.comp_out))
        held = list(holds(c, p.comp_in, p.comp_out))
        if c.is_still:
            # one decoded frame, repeated for as long as it shows
            spans = [(length, off, False) for _, length, off in plays]
            spans += [(length, off, dimmed) for _, length, off, dimmed in held]
            plays = held = []
            for length, off, dimmed in spans:
                segments.append(([], f"trim=end_frame=1,{PREMULTIPLY},{look},{UNPREMULTIPLY}"
                                     f"{dim if dimmed else ''},"
                                     f"loop=loop={length - 1}:size=1:start=0", off))
        for src_a, length, off in plays:
            # decode a little extra, then cut to exactly `length` frames; clone the last
            # frame if the source comes up short (GIF delays don't align with 1/30 s)
            segments.append((["-ss", f"{src_a / FPS:.6f}", "-t", f"{(length + 2) / FPS:.6f}"],
                             f"fps={FPS},format=rgb24,tpad=stop_mode=clone:stop=3,"
                             f"trim=end_frame={length},{look}", off))
        for src, length, off, dimmed in held:
            # grab one frame (seek half a frame early so the last frame is never missed)
            # and repeat it for the held span
            ss = max(0.0, (src - 0.5) / FPS)
            segments.append((["-ss", f"{ss:.6f}", "-t", f"{3 / FPS:.6f}"],
                             f"fps={FPS},format=rgb24,trim=end_frame=1,"
                             f"loop=loop={length - 1}:size=1:start=0,"
                             f"{look}{dim if dimmed else ''}", off))
        for in_args, chain, off in segments:
            args += in_args + ["-i", c.path]
            # timestamps in whole frames (timebase 1/FPS): N-th frame lands exactly at
            # off+N. Float second offsets got truncated a frame early and left gaps.
            graph.append(f"[{n}:v]{chain},settb=1/{FPS},setpts=N+{off}[v{n}]")
            graph.append(
                f"[{last}][v{n}]overlay=x={round(c.x)}:y={round(c.y)}"
                f":eof_action=pass:format=auto[o{n}]")
            last = f"o{n}"
            n += 1
    graph.append(f"[{last}]format=yuv420p[out]")

    fd, script = tempfile.mkstemp(prefix="quickcut_", suffix=".txt")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(";\n".join(graph))
    args += ["-/filter_complex", script, "-map", "[out]",
             "-frames:v", str(total), "-r", str(FPS),
             "-c:v", "libx264", "-preset", "slow", "-crf", str(crf),
             "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", out_path]
    return args, script, total
