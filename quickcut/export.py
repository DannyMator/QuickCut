"""Turn a Project into an ffmpeg command that renders from the original files."""
from __future__ import annotations

import os
import tempfile

from .media import ffmpeg_path
from .model import DIM_FACTOR, FPS, Clip, Project


def _even(v: float) -> int:
    return max(2, int(round(v / 2.0)) * 2)


def occurrences(c: Clip, comp_in: int, comp_out: int):
    """Yield (src_start, length, out_offset) segments of clip c inside the comp range."""
    d = c.length
    k = 0 if not c.loop else max(0, (comp_in - c.start) // d)
    while True:
        occ = c.start + k * d
        if occ >= comp_out:
            break
        a, b = max(occ, comp_in), min(occ + d, comp_out)
        if b > a:
            yield c.trim_in + (a - occ), b - a, a - comp_in
        if not c.loop:
            break
        k += 1


def holds(c: Clip, comp_in: int, comp_out: int):
    """Yield (src_frame, length, out_offset) for held-frame spans inside the comp range."""
    if c.outside not in ("hold", "hold_dim"):
        return
    spans = [(c.trim_in, comp_in, min(c.start, comp_out))]
    if not c.loop:
        spans.append((c.trim_out - 1, max(c.end(), comp_in), comp_out))
    for src, a, b in spans:
        a = max(a, comp_in)
        if b > a:
            yield src, b - a, a - comp_in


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
        for src_a, length, off in occurrences(c, p.comp_in, p.comp_out):
            # decode a little extra, then cut to exactly `length` frames; clone the last
            # frame if the source comes up short (GIF delays don't align with 1/30 s)
            segments.append((["-ss", f"{src_a / FPS:.6f}", "-t", f"{(length + 2) / FPS:.6f}"],
                             f"fps={FPS},format=rgb24,tpad=stop_mode=clone:stop=3,"
                             f"trim=end_frame={length},{look}", off))
        dim = (f",colorchannelmixer=rr={1 - DIM_FACTOR}:gg={1 - DIM_FACTOR}:bb={1 - DIM_FACTOR}"
               if c.outside == "hold_dim" else "")
        for src, length, off in holds(c, p.comp_in, p.comp_out):
            # grab one frame (seek half a frame early so the last frame is never missed)
            # and repeat it for the held span
            ss = max(0.0, (src - 0.5) / FPS)
            segments.append((["-ss", f"{ss:.6f}", "-t", f"{3 / FPS:.6f}"],
                             f"fps={FPS},format=rgb24,trim=end_frame=1,"
                             f"loop=loop={length - 1}:size=1:start=0,"
                             f"{look}{dim}", off))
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
