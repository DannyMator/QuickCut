"""Real ffmpeg renders, checked pixel by pixel."""
import pytest

from conftest import frame_count, region_luma, run_ffmpeg
from quickcut.model import Clip, Project

pytestmark = pytest.mark.ffmpeg

BLACK = 20  # YAVG below this = black (video black is 16)


def gif_clip(media, **kw):
    base = dict(path=media["gif"], src_w=200, src_h=120, src_frames=43,
                w=200, h=120, trim_in=0, trim_out=43)
    base.update(kw)
    return Clip(**base)


def mp4_clip(media, **kw):
    base = dict(path=media["mp4"], src_w=320, src_h=240, src_frames=90,
                w=320, h=240, trim_in=0, trim_out=90)
    base.update(kw)
    return Clip(**base)


def test_probe(media):
    from quickcut.media import probe
    assert probe(media["mp4"]) == {"w": 320, "h": 240, "frames": 90}
    gif = probe(media["gif"])
    assert (gif["w"], gif["h"]) == (200, 120)
    assert abs(gif["frames"] - 43) <= 2   # GIF delays are rounded to 10 ms


@pytest.mark.parametrize("turn, size", [(90, (240, 320)), (-90, (240, 320)), (180, (320, 240))])
def test_rotated_phone_video(media, render, tmp_path, turn, size):
    """Phones store video sideways plus a rotation; ffmpeg turns it upright when decoding."""
    from quickcut.media import probe
    path = str(tmp_path / "phone.mp4")
    run_ffmpeg("-display_rotation", str(turn), "-i", media["mp4"], "-c", "copy", path)
    m = probe(path)
    assert (m["w"], m["h"], m["frames"]) == (*size, 90)
    w, h = size
    out, _ = render(Project(width=w, height=h, comp_auto=False, comp_out=5, clips=[
        Clip(path=path, src_w=w, src_h=h, src_frames=90, w=w, h=h, trim_out=90)]))
    assert all(v > BLACK for v in region_luma(out, w, h, 0, 0))


def test_looped_gif_has_no_black_frames(media, render):
    """Regression: a frame went missing at loop seams, leaving a black flash."""
    p = Project(width=400, height=240, comp_auto=False, comp_out=172,
                clips=[gif_clip(media, after="loop", x=100, y=60)])
    out, total = render(p)
    assert frame_count(out) == total == 172
    luma = region_luma(out, 200, 120, 100, 60)
    black = [i for i, v in enumerate(luma) if v < BLACK]
    assert black == []


def test_trim_offset_and_hidden_outside(media, render):
    p = Project(width=320, height=240, comp_auto=False, comp_out=60,
                clips=[mp4_clip(media, trim_in=10, trim_out=40, start=15)])
    out, _ = render(p)
    luma = region_luma(out, 320, 240, 0, 0)
    assert all(v < BLACK for v in luma[:15])        # before start: nothing
    assert all(v > BLACK for v in luma[15:45])      # playing
    assert all(v < BLACK for v in luma[45:])        # after end: nothing


def test_hold_and_dimmed_hold(media, render):
    def project(mode):
        return Project(width=320, height=240, comp_auto=False, comp_out=60,
                       clips=[mp4_clip(media, trim_in=10, trim_out=40, start=15,
                                       before=mode, after=mode)])
    held, _ = render(project("hold"), "hold.mp4")
    dimmed, _ = render(project("hold_dim"), "dim.mp4")
    a = region_luma(held, 320, 240, 0, 0)
    b = region_luma(dimmed, 320, 240, 0, 0)
    # held frames are visible, and constant (frozen) before the start and after the end
    assert all(v > BLACK for v in a)
    assert max(a[:15]) - min(a[:15]) < 1.0
    assert max(a[46:]) - min(a[46:]) < 1.0
    # dimmed = about half the brightness above video black (16)
    for i in (5, 55):
        assert (b[i] - 16) / (a[i] - 16) == pytest.approx(0.5, abs=0.06)
    # playback in between is not dimmed
    assert b[30] == pytest.approx(a[30], abs=1.0)


def test_crop_and_position(media, render):
    """A masked clip only covers its own rect on the canvas."""
    c = mp4_clip(media, crop_l=100, crop_r=100, w=120, h=240, x=200, y=0)
    p = Project(width=400, height=240, comp_auto=False, comp_out=10, clips=[c])
    out, _ = render(p)
    assert all(v < BLACK for v in region_luma(out, 190, 240, 0, 0))
    assert all(v > BLACK for v in region_luma(out, 120, 240, 200, 0))
    assert all(v < BLACK for v in region_luma(out, 70, 240, 330, 0))


def test_layer_order(media, render):
    """Later clips in the list draw on top."""
    bottom = mp4_clip(media, x=0, y=0)
    top = gif_clip(media, x=0, y=0, w=320, h=240, after="loop")
    p = Project(width=320, height=240, comp_auto=False, comp_out=5, clips=[bottom, top])
    out_a, _ = render(p, "a.mp4")
    p.clips = [top, bottom]
    out_b, _ = render(p, "b.mp4")
    assert region_luma(out_a, 320, 240, 0, 0) != region_luma(out_b, 320, 240, 0, 0)
