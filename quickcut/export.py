"""Turn a Project into an ffmpeg command that renders from the original files."""
from __future__ import annotations

import os
import tempfile

from .media import PREMULTIPLY, UNPREMULTIPLY, ffmpeg_path
from .model import DIM_FACTOR, FPS, HOLD_MODES, MIN_DB, Clip, Project
from .text import render

RATE = 48000               # audio sample rate of exports and the preview
SPF = RATE // FPS          # samples per frame: a whole number, so audio cuts are frame-exact
AUDIO_ARGS = ["-c:a", "aac", "-b:a", "256k", "-ar", str(RATE), "-ac", "2"]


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


def transition_chain(c: Clip, p: Project, name: str, off: int, length: int) -> str:
    """Filters for the part of clip c's transitions inside one segment, which shows from frame
    `off` of the export. They go after setpts, so times count from the start of the export."""
    shown = c.transitions(p.comp_in, p.comp_out)
    if not shown:
        return ""
    a, b, n_in, n_out = shown[0] - p.comp_in, shown[1] - p.comp_in, *shown[2:]
    n_in = n_in if off < a + n_in else 0
    n_out = n_out if off + length > b - 1 - n_out else 0
    chain = ""
    if "blur" in (c.trans_in if n_in else "", c.trans_out if n_out else ""):
        # the blur changes every frame: sendcmd sets its strength just before each one
        steps, last = [], 0.0
        for f in range(off, off + length):
            kind, amount = c.transition_at(f + p.comp_in, p.comp_in, p.comp_out)
            sigma = c.blur * (1 - amount) if kind == "blur" else 0.0
            if sigma != last:
                steps.append((f, sigma))
            last = sigma
        # (sigmaV, the vertical strength, doesn't follow sigma once the filter runs)
        cmds = ";".join(f"{max(0, f - 0.5) / FPS:.4f} gblur@{name} sigma {max(s, 0.01):.3f},"
                        f"gblur@{name} sigmaV {max(s, 0.01):.3f}" for f, s in steps)
        on = "+".join(f"between(t,{x / FPS:.4f},{y / FPS:.4f})" for kind, n, x, y in (
            (c.trans_in, n_in, a - 0.5, a + n_in - 0.5),
            (c.trans_out, n_out, b - n_out - 0.5, b)) if kind == "blur" and n)
        chain += (f",format=gbrap,premultiply=inplace=1,sendcmd=c='{cmds}',"
                  f"gblur@{name}=sigma=0.01:steps=2:enable='{on}',{UNPREMULTIPLY}")
    for way, n, at in (("in", n_in, a), ("out", n_out, b - 1 - n_out)):
        if n:
            chain += f",format=gbrap,fade=t={way}:st={at / FPS:.6f}:d={n / FPS:.6f}:alpha=1"
    return chain


def audio_graph(p: Project, first_input: int = 0) -> tuple[list[str], list[str]]:
    """(input args, filter chains) that mix every sound in the comp range into [aout].
    Both are empty when the project is silent."""
    args: list[str] = []
    graph: list[str] = []
    total = max(1, p.comp_out - p.comp_in)
    labels = []
    for c in p.tracks():
        span = c.sound_span(p.comp_in, p.comp_out)
        if not span or c.volume <= MIN_DB:
            continue
        a, b = span
        skip, length = a - c.start, b - a       # frames into the (looped) clip, and heard
        n = first_input + len(labels)
        args += ["-ss", f"{c.trim_in / FPS:.6f}", "-t", f"{c.length / FPS:.6f}", "-i", c.path]
        chain = [f"[{n}:a:0]aresample={RATE}:async=1:first_pts=0",
                 # mono goes to both sides at full level (ffmpeg's own upmix takes 3 dB off)
                 "aformat=sample_fmts=fltp:channel_layouts=mono|stereo",
                 "pan=stereo|FL=FL+FC|FR=FR+FC",
                 "apad", f"atrim=end_sample={c.length * SPF}"]       # exactly one pass
        passes = -(-(skip + length) // c.length)
        if passes > 1:
            chain.append(f"aloop=loop={passes - 1}:size={c.length * SPF}")
        chain += [f"atrim=start_sample={skip * SPF}:end_sample={(skip + length) * SPF}",
                  "asetpts=N/SR/TB"]
        fade_in, fade_out = c.fades(span)
        if fade_in:
            chain.append(f"afade=t=in:ss=0:ns={fade_in * SPF}")
        if fade_out:
            chain.append(f"afade=t=out:ss={(length - fade_out) * SPF}:ns={fade_out * SPF}")
        if c.volume:
            chain.append(f"volume={c.volume:.2f}dB")
        if a > p.comp_in:
            chain.append(f"adelay=delays={(a - p.comp_in) * SPF}S:all=1")
        graph.append(",".join(chain) + f"[s{n}]")
        labels.append(f"[s{n}]")
    if labels:
        mix = f"amix=inputs={len(labels)}:duration=longest:normalize=0," if len(labels) > 1 else ""
        # the limiter only acts where the tracks add up to more than full scale
        graph.append(f"{''.join(labels)}{mix}apad,atrim=end_sample={total * SPF},"
                     "alimiter=limit=1:level=0:latency=1[aout]")
    return args, graph


def build_mix_command(p: Project, out_path: str) -> list[str] | None:
    """ffmpeg args that write the project's sound as raw 16-bit stereo, or None if silent.
    The preview plays this, so it sounds the same as the export."""
    args, graph = audio_graph(p)
    if not graph:
        return None
    return [ffmpeg_path(), "-y", "-v", "error", "-nostdin", *args,
            "-filter_complex", ";".join(graph), "-map", "[aout]",
            "-f", "s16le", "-c:a", "pcm_s16le", "-ar", str(RATE), "-ac", "2", out_path]


def build_command(p: Project, out_path: str, crf: int = 18,
                  work_dir: str | None = None) -> tuple[list[str], str, int]:
    """Return (ffmpeg args, filter script path, total frames). The script and the images of
    texts go in work_dir (default: the temp folder); delete them after the export."""
    total = max(1, p.comp_out - p.comp_in)
    W, H = _even(p.width), _even(p.height)
    args = [ffmpeg_path(), "-y", "-hide_banner", "-nostats", "-progress", "pipe:1"]
    graph = [f"color=c=0x{p.background.lstrip('#')}:s={W}x{H}:r={FPS}:d={total / FPS:.6f}[base]"]
    last = "base"
    n = 0
    for c in p.clips:  # bottom -> top
        if not c.visible:
            continue
        path, x, y = c.path, round(c.x), round(c.y)
        if c.text:
            drawn = render(c, W, H)
            if not drawn:
                continue
            img, x, y = drawn
            fd, path = tempfile.mkstemp(prefix="quickcut_text_", suffix=".png", dir=work_dir)
            os.close(fd)
            if not img.save(path):
                raise OSError(f"Couldn't write {path}")
            still = "format=gbrap"         # drawn at its final size, mask included
        else:
            cw, ch = c.crop_w, c.crop_h
            ow, oh = _even(c.w), _even(c.h)
            look = (f"crop={cw}:{ch}:{c.crop_l}:{c.crop_t}:exact=1,"
                    f"scale={ow}:{oh}:flags=lanczos")
            still = f"{PREMULTIPLY},{look},{UNPREMULTIPLY}"
        segments = []          # (input args, filters, offset, length)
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
                segments.append(([], f"trim=end_frame=1,{still}"
                                     f"{dim if dimmed else ''},"
                                     f"loop=loop={length - 1}:size=1:start=0", off, length))
        for src_a, length, off in plays:
            # decode a little extra, then cut to exactly `length` frames; clone the last
            # frame if the source comes up short (GIF delays don't align with 1/30 s)
            segments.append((["-ss", f"{src_a / FPS:.6f}", "-t", f"{(length + 2) / FPS:.6f}"],
                             f"fps={FPS},format=rgb24,tpad=stop_mode=clone:stop=3,"
                             f"trim=end_frame={length},{look}", off, length))
        for src, length, off, dimmed in held:
            # grab one frame (seek half a frame early so the last frame is never missed)
            # and repeat it for the held span
            ss = max(0.0, (src - 0.5) / FPS)
            segments.append((["-ss", f"{ss:.6f}", "-t", f"{3 / FPS:.6f}"],
                             f"fps={FPS},format=rgb24,trim=end_frame=1,"
                             f"loop=loop={length - 1}:size=1:start=0,"
                             f"{look}{dim if dimmed else ''}", off, length))
        for in_args, chain, off, length in segments:
            args += in_args + ["-i", path]
            # timestamps in whole frames (timebase 1/FPS): N-th frame lands exactly at
            # off+N. Float second offsets got truncated a frame early and left gaps.
            graph.append(f"[{n}:v]{chain},settb=1/{FPS},setpts=N+{off}"
                         f"{transition_chain(c, p, f'b{n}', off, length)}[v{n}]")
            graph.append(
                f"[{last}][v{n}]overlay=x={x}:y={y}"
                f":eof_action=pass:format=auto[o{n}]")
            last = f"o{n}"
            n += 1
    graph.append(f"[{last}]format=yuv420p[out]")
    audio_args, audio_chains = audio_graph(p, n)
    args += audio_args
    graph += audio_chains
    sound = ["-map", "[aout]", *AUDIO_ARGS] if audio_chains else ["-an"]

    fd, script = tempfile.mkstemp(prefix="quickcut_", suffix=".txt", dir=work_dir)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(";\n".join(graph))
    args += ["-/filter_complex", script, "-map", "[out]",
             "-frames:v", str(total), "-r", str(FPS),
             "-c:v", "libx264", "-preset", "slow", "-crf", str(crf),
             "-pix_fmt", "yuv420p", "-movflags", "+faststart", *sound, out_path]
    return args, script, total
