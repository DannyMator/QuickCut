"""Clip transitions: dip to black, blend and blur blend."""
import pytest
from PySide6.QtGui import QColor, QImage, QPainter

from conftest import region_luma
from quickcut.model import Clip, Project
from test_gui import qapp, window  # noqa: F401  (fixtures)
from test_images import frame, near, still

ffmpeg = pytest.mark.ffmpeg


def clip(**kw):
    return still("a.png", trim_out=40, **kw)


def test_timing():
    c = clip(start=10, trans_in="dip", trans_in_len=10, trans_out="blend", trans_out_len=5)
    at = lambda t: c.transition_at(t, 0, 100)  # noqa: E731
    assert at(10) == ("dip", 0) and at(15) == ("dip", 0.5) and at(20) == ("none", 1)
    assert at(44) == ("none", 1) and at(45) == ("blend", 0.8) and at(49) == ("blend", 0)
    assert at(9) == at(50) == ("none", 1)
    # ends where the composition does, and a hold or loop counts as part of the clip
    assert c.transition_at(29, 0, 30) == ("blend", 0)
    c.before = c.after = "hold"
    assert at(0) == ("dip", 0) and at(10) == ("none", 1) and at(99) == ("blend", 0)


def test_long_transitions_share_the_clip():
    c = clip(trans_in="dip", trans_in_len=30, trans_out="dip", trans_out_len=30)
    assert c.transitions(0, 100) == (0, 40, 30, 9)
    c.visible = False
    assert c.transitions(0, 100) is None


@pytest.fixture
def pictures(tmp_path):
    """white and red are flat; edge is black on the left half, white on the right."""
    out = {}
    for name, colour in (("white", "white"), ("red", "red"), ("edge", "black")):
        img = QImage(200, 100, QImage.Format_RGB32)
        img.fill(QColor(colour))
        if name == "edge":
            p = QPainter(img)
            p.fillRect(100, 0, 100, 100, QColor("white"))
            p.end()
        out[name] = str(tmp_path / f"{name}.png")
        img.save(out[name])
    return out


def project(*clips, frames=40):
    return Project(width=200, height=100, comp_auto=False, comp_out=frames, clips=list(clips))


@ffmpeg
def test_dip_to_black(pictures, render):
    """Two clips in a row: out to black, then in from black. What's below stays covered."""
    a = still(pictures["white"], trim_out=20, trans_out="dip", trans_out_len=10)
    b = still(pictures["white"], trim_out=20, start=20, trans_in="dip", trans_in_len=10)
    out, _ = render(project(still(pictures["red"], trim_out=40), a, b))
    v = region_luma(out, 200, 100, 0, 0)
    assert v[5] > 230 and v[35] > 230
    assert v[19] < 20 and v[20] < 20
    assert v[14] == pytest.approx(16 + 219 / 2, abs=8) == v[25]


@ffmpeg
def test_blend_over_the_clip_below(pictures, render, tmp_path):
    top = still(pictures["white"], trim_out=20, start=10, trans_in="blend", trans_in_len=10)
    out, _ = render(project(still(pictures["red"], trim_out=40), top))
    near(frame(out, 10, tmp_path), 100, 50, (255, 0, 0))
    near(frame(out, 15, tmp_path), 100, 50, (255, 128, 128), 16)
    near(frame(out, 25, tmp_path), 100, 50, (255, 255, 255))


@ffmpeg
@pytest.mark.parametrize("upright", [True, False])
def test_blur_blend_sharpens_as_it_appears(pictures, render, tmp_path, upright):
    """Both across and down: the edge runs either way."""
    if not upright:
        turned = QImage(200, 100, QImage.Format_RGB32)
        turned.fill(QColor("black"))
        p = QPainter(turned)
        p.fillRect(0, 50, 200, 50, QColor("white"))
        p.end()
        turned.save(pictures["edge"])
    c = still(pictures["edge"], w=400, h=200, trim_out=40, trans_in="blur", trans_in_len=20,
              trans_out="blur", trans_out_len=10)
    c.src_w, c.src_h = 200, 100
    p = project(c)
    p.width, p.height = 400, 200
    out, _ = render(p)

    def edge(n):
        """How many columns (or rows) are neither dark nor bright, relative to the frame's white."""
        img = frame(out, n, tmp_path)
        row = ([img.pixelColor(x, 100).red() for x in range(400)] if upright
               else [img.pixelColor(200, y).red() for y in range(200)])
        return sum(0.1 * max(row) < v < 0.9 * max(row) for v in row)

    assert edge(8) > edge(14) > edge(25) and edge(8) >= 8
    assert edge(25) <= 4 and edge(35) > edge(25)


@ffmpeg
def test_transitions_run_across_loops_and_comp_in(media, render):
    """The transition is longer than one pass, so it covers several segments."""
    c = Clip(path=media["mp4"], src_w=320, src_h=240, src_frames=90, w=320, h=240, trim_out=8,
             after="loop", trans_in="blend", trans_in_len=20, trans_out="blur", trans_out_len=20)
    p = Project(width=320, height=240, comp_auto=False, comp_in=3, comp_out=63, clips=[c])
    faded, _ = render(p, "a.mp4")
    c.trans_in = c.trans_out = "none"
    plain, _ = render(p, "b.mp4")
    v, full = (region_luma(f, 320, 240, 0, 0) for f in (faded, plain))
    share = [(x - 16) / (y - 16) for x, y in zip(v, full)]
    for n in (0, 5, 10, 15):
        assert share[n] == pytest.approx(n / 20, abs=0.04)
        assert share[59 - n] == pytest.approx(n / 20, abs=0.04)
    assert share[30] == pytest.approx(1, abs=0.02)


@pytest.mark.gui
@ffmpeg
def test_panel_and_preview(window):  # noqa: F811
    w = window
    c = w.project.clips[0]
    assert not w.s_tin.isEnabled()
    w.cmb_tin.setCurrentIndex(w.cmb_tin.findData("blend"))
    w.s_tin.setValue(20)
    w.cmb_tout.setCurrentIndex(w.cmb_tout.findData("blur"))
    assert (c.trans_in, c.trans_in_len, c.trans_out, c.trans_out_len) == ("blend", 20, "blur", 15)
    assert w.s_tin.isEnabled()
    item = w.canvas.items_by_id[c.id]
    w.set_time(5)
    img, opacity = item._shown()
    assert opacity == 0.25 and img is item.image
    w.set_time(80)
    img, opacity = item._shown()
    assert 0 < opacity < 1 and img is not item.image and img.size() == item.image.size()
    c.trans_in = "dip"
    w.set_time(5)
    img, opacity = item._shown()
    assert opacity == 1
    assert img.pixelColor(50, 50).red() == pytest.approx(
        item.image.pixelColor(50, 50).red() / 4, abs=3)
    assert not w.canvas.grab().isNull() and not w.timeline.grab().isNull()
    w.commit()
    w.undo()
    assert w.project.clips[0].trans_in == "none"
