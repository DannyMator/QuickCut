"""Image clips (PNG, JPEG, ...) and files dropped on the window."""
import os
import shutil
import subprocess
import time

import pytest
from PySide6.QtCore import QEvent, QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QColor, QDragEnterEvent, QDragMoveEvent, QDropEvent, QImage
from PySide6.QtWidgets import QApplication, QLineEdit, QMessageBox

from quickcut.export import build_command
from quickcut.media import probe
from quickcut.model import Clip, Project
from quickcut.timeline import LABEL_W
from test_gui import qapp, window  # noqa: F401  (fixtures)
from test_timeline import drag, row_y

pytestmark = [pytest.mark.gui, pytest.mark.ffmpeg,
              pytest.mark.filterwarnings("ignore:Function. .QDrag:DeprecationWarning")]


def exif_rotated(jpg: bytes) -> bytes:
    """The same JPEG, marked "rotate 90° clockwise to view"."""
    tiff = (b"Exif\0\0MM\0*\0\0\0\x08" b"\0\x01" b"\x01\x12\0\x03\0\0\0\x01\0\x06\0\0" b"\0\0\0\0")
    return jpg[:2] + b"\xff\xe1" + (len(tiff) + 2).to_bytes(2, "big") + tiff + jpg[2:]


@pytest.fixture
def images(tmp_path):
    """logo: 200x100, left half white, right half transparent (stored as black).
    photo: 200x100 on disk with a red left half; upright it's 100x200, red on top."""
    d = tmp_path / "ímages 100%d"
    d.mkdir()
    logo = QImage(200, 100, QImage.Format_ARGB32)
    logo.fill(QColor(0, 0, 0, 0))
    photo = QImage(200, 100, QImage.Format_RGB32)
    photo.fill(QColor("blue"))
    for x in range(100):
        for y in range(100):
            logo.setPixelColor(x, y, QColor("white"))
            photo.setPixelColor(x, y, QColor("red"))
    logo.save(str(d / "logo.png"))
    photo.save(str(d / "photo.jpg"), quality=95)
    raw = (d / "photo.jpg").read_bytes()
    (d / "photo.jpg").write_bytes(exif_rotated(raw))
    return {"logo": str(d / "logo.png"), "photo": str(d / "photo.jpg"), "dir": d}


def still(path, w=200, h=100, **kw):
    return Clip(**{**dict(path=path, src_w=w, src_h=h, src_frames=1, w=w, h=h, trim_out=150), **kw})


def frame(video, n, tmp_path) -> QImage:
    out = str(tmp_path / f"f{n}.png")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", video, "-vf", f"select=eq(n\\,{n})",
                    "-frames:v", "1", out], check=True)
    return QImage(out)


def near(img, x, y, rgb, tol=12):
    c = img.pixelColor(x, y)
    got = c.red(), c.green(), c.blue()
    assert all(abs(a - b) <= tol for a, b in zip(got, rgb)), f"{got} != {rgb} at {x},{y}"


def settle(w):
    deadline = time.time() + 60
    while w.proxies.pending and time.time() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)
    assert not w.proxies.pending


# ---- model ----------------------------------------------------------------
def test_image_has_no_source_limit():
    c = still("a.PNG", start=30)
    assert c.is_still and not c.is_cut
    c.set_trim(0, 1_000_000)
    assert c.length == 1_000_000 and c.trim_in == 0
    c.set_trim(10, 5)
    assert (c.trim_in, c.trim_out) == (0, 1)
    v = Clip(path="a.mp4", src_w=2, src_h=2, src_frames=90, trim_out=90)
    v.set_trim(20, 500)
    assert (v.trim_in, v.trim_out) == (20, 90)


# ---- probing and rendering --------------------------------------------------
def test_probe_uses_the_upright_size(images):
    assert probe(images["logo"]) == {"w": 200, "h": 100, "frames": 1}
    assert probe(images["photo"]) == {"w": 100, "h": 200, "frames": 1}


@pytest.mark.parametrize("ext", ["jpeg", "webp", "bmp", "tif", "tiff", "jfif"])
def test_other_formats(images, tmp_path, ext):
    out = tmp_path / f"x.{ext}"
    if ext == "jfif":
        shutil.copy(images["photo"], out)
    else:
        assert QImage(images["logo"]).convertToFormat(QImage.Format_RGB32).save(str(out))
    assert probe(str(out))["frames"] == 1


def test_export_length_transparency_and_edges(images, media, render, tmp_path):
    """On white: the logo's scaled edge must not pick up the black behind transparent pixels."""
    white = tmp_path / "white.png"
    img = QImage(400, 200, QImage.Format_RGB32)
    img.fill(QColor("white"))
    img.save(str(white))
    red = tmp_path / "red.bmp"
    img.fill(QColor("red"))
    img.save(str(red))
    p = Project(width=400, height=400, comp_auto=False, comp_out=20, clips=[
        still(str(white), 400, 200, trim_out=20),
        still(str(red), 400, 200, y=200, trim_out=20),
        still(images["logo"], w=400, h=200, start=5, trim_out=10),
        still(images["logo"], w=400, h=200, y=200, start=5, trim_out=10)])
    p.clips[2].w, p.clips[2].h = p.clips[3].w, p.clips[3].h = 400, 200
    for c in p.clips[2:]:
        c.src_w, c.src_h = 200, 100
    out, total = render(p)
    before, during, after = (frame(out, n, tmp_path) for n in (4, 5, 15))
    near(before, 100, 300, (255, 0, 0))
    near(during, 100, 300, (255, 255, 255))
    near(frame(out, 14, tmp_path), 100, 300, (255, 255, 255))
    near(during, 300, 300, (255, 0, 0))          # transparent half
    near(after, 100, 300, (255, 0, 0))
    for x in range(180, 220):
        near(during, x, 100, (255, 255, 255))


def test_export_rotated_photo_and_dimmed_outside(images, render, tmp_path):
    p = Project(width=100, height=200, comp_auto=False, comp_out=30, clips=[
        still(images["photo"], 100, 200, start=10, trim_out=10, before="hold_dim", after="hold")])
    out, _ = render(p)
    play, held, dim = (frame(out, n, tmp_path) for n in (15, 25, 5))
    for img in (play, held):
        near(img, 50, 40, (255, 0, 0), 20)
        near(img, 50, 160, (0, 0, 255), 20)
    near(dim, 50, 40, (128, 0, 0), 20)


def test_long_image_is_one_looped_frame(images):
    p = Project(comp_auto=False, comp_out=10 ** 6, clips=[still(images["logo"], trim_out=10 ** 6)])
    args, script, total = build_command(p, "o.mp4")
    os.remove(script)
    assert total == 10 ** 6 and args.count("-i") == 1


# ---- editor -----------------------------------------------------------------
@pytest.fixture
def with_logo(window, images):  # noqa: F811
    window.import_files([images["logo"]])
    settle(window)
    return window, window.project.clips[-1]


def test_import_defaults_and_preview(with_logo):
    w, c = with_logo
    assert (c.length, c.start, c.after, c.before) == (150, 0, "hidden", "hidden")
    assert w.project.comp_out == 150
    img = w.proxies.frame(c.path, 149)
    assert img.pixelColor(50, 50).alpha() == 255 and img.pixelColor(150, 50).alpha() == 0
    # dimming leaves transparent pixels alone
    item = w.canvas.items_by_id[c.id]
    item.image = img
    d = item._dimmed(item.image)
    assert d.pixelColor(150, 50).alpha() == 0
    assert abs(d.pixelColor(50, 50).red() - 127) <= 2


def test_panel_for_images_and_videos(with_logo):
    w, c = with_logo
    options = lambda cmb: [cmb.itemData(i) for i in range(cmb.count())]  # noqa: E731
    assert not w.clip_form.isRowVisible(w.s_in)
    assert w.clip_form.labelForField(w.s_out).text() == "Duration"
    assert options(w.cmb_after) == ["hidden", "hold", "hold_dim"]
    w.s_out.setValue(30 * 7200)                      # two hours
    assert c.length == 30 * 7200 and w.project.comp_out == 30 * 7200
    w.cmb_after.setCurrentIndex(2)
    assert c.after == "hold_dim"
    w.select_clip(w.project.clips[0].id)
    assert w.clip_form.isRowVisible(w.s_in) and "loop" in options(w.cmb_after)
    assert c.after == "hold_dim"                     # switching clips edits nothing
    w.select_clip(c.id)
    assert w.cmb_after.currentData() == "hold_dim"


def test_drag_both_ends_on_the_timeline(with_logo):
    w, c = with_logo
    c.start = 60
    t = w.timeline
    t.fit()
    y, alt = row_y(0), Qt.AltModifier
    x = t.fx(c.end())
    drag(t, (x, y), (x + 200, y), mods=alt)
    assert c.length > 150 and c.start == 60
    end = c.end()
    x = t.fx(60)
    drag(t, (x, y), (t.fx(20), y), mods=alt)
    assert abs(c.start - 20) <= 1 and c.end() == end and c.trim_in == 0
    x = t.fx(c.start)
    drag(t, (x, y), (x - 5000, y), mods=alt)
    assert c.start == 0 and c.end() == end


def test_cut_at_playhead(with_logo):
    w, c = with_logo
    w.set_time(40)
    w.timing_preset("in")
    assert (c.start, c.end(), c.trim_in) == (40, 150, 0)
    w.set_time(99)
    w.timing_preset("out")
    assert (c.start, c.end()) == (40, 100)


def test_image_survives_save_and_reopen(with_logo, tmp_path):
    w, c = with_logo
    c.set_trim(0, 900)
    path = str(tmp_path / "p.qcut")
    w.project.save(path)
    assert w.open_project(path, ask_save=False)
    settle(w)
    assert w.project.clips[-1].length == 900


# ---- dropping files -----------------------------------------------------------
@pytest.fixture
def warnings(monkeypatch):
    got = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: got.append(a[2])))
    return got


def drop(w, files, target=None, pos=None):
    """Drag files in from outside through Qt's event delivery, and let go. Returns whether
    the window took them. Offers a "move" first, as Explorer does on the same drive."""
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(f)) for f in files])
    target = target or w.canvas.viewport()
    pos = pos or QPointF(target.rect().center())
    acts = Qt.CopyAction | Qt.MoveAction
    enter = QDragEnterEvent(pos.toPoint(), acts, mime, Qt.LeftButton, Qt.NoModifier)
    enter.setDropAction(Qt.MoveAction)
    enter.ignore()
    # like Qt's drag manager: the first widget up the tree that accepts drops gets it
    r = target
    while r is not None and not r.acceptDrops():
        r = r.parentWidget()
    p = QPointF(r.mapFrom(w, target.mapTo(w, pos.toPoint())) if r is not w
                else target.mapTo(w, pos.toPoint()))
    assert r is w, f"{r} would swallow the drop"
    QApplication.sendEvent(r, enter)
    if not enter.isAccepted():
        return False
    move = QDragMoveEvent(p.toPoint(), acts, mime, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(r, move)
    w.shown_drop = w.timeline.drop_at
    ev = QDropEvent(p, acts, mime, Qt.LeftButton, Qt.NoModifier, QEvent.Drop)
    ev.setDropAction(Qt.MoveAction)
    QApplication.sendEvent(r, ev)
    assert ev.dropAction() == Qt.CopyAction, "a move would delete the user's file"
    QApplication.processEvents()
    settle(w)
    return True


def test_drop_adds_everything_at_zero(window, images, media, warnings):  # noqa: F811
    assert drop(window, [images["logo"], media["gif"], images["photo"]])
    new = window.project.clips[1:]
    assert [c.name for c in new] == ["logo.png", "loop [v2].gif", "photo.jpg"]
    assert [c.start for c in new] == [0, 0, 0]
    assert window.shown_drop is None and warnings == []
    window.undo()
    assert len(window.project.clips) == 1            # one undo step


def test_drop_on_timeline_starts_at_the_mouse(window, images):  # noqa: F811
    t = window.timeline
    t.fit()
    f = 47
    assert drop(window, [images["logo"], images["photo"]], t, QPointF(t.fx(f), row_y(1)))
    starts = [c.start for c in window.project.clips[1:]]
    assert starts[0] == starts[1] == window.shown_drop and abs(starts[0] - f) <= 1
    assert t.drop_at is None
    assert drop(window, [images["logo"]], t, QPointF(LABEL_W / 2, row_y(0)))   # over the names
    assert window.project.clips[-1].start == 0


def test_no_child_widget_swallows_drops(window):  # noqa: F811
    assert [e for e in window.findChildren(QLineEdit) if e.acceptDrops()] == []
    assert not window.canvas.viewport().acceptDrops()
    assert not window.clip_list.viewport().acceptDrops()


def test_drop_folder_and_unsupported(window, images, warnings):  # noqa: F811
    d = images["dir"]
    (d / "notes.txt").write_text("x")
    (d / "broken.png").write_bytes(b"not an image")
    (d / "sub").mkdir()
    shutil.copy(images["logo"], d / "sub" / "deep.png")
    empty = d / "empty"
    empty.mkdir()
    assert not drop(window, [d / "notes.txt"])       # nothing usable: refused up front
    assert drop(window, [d, d / "notes.txt", empty])
    assert [c.name for c in window.project.clips[1:]] == ["logo.png", "photo.jpg"]
    assert len(warnings) == 1                        # one message for all of them
    for name in ("broken.png", "notes.txt", "empty"):
        assert name in warnings[0]


def test_drop_project(window, images, warnings, tmp_path):  # noqa: F811
    path = tmp_path / "other.qcut"
    Project(width=640, height=360, clips=[still(images["logo"])]).save(str(path))
    assert drop(window, [path, images["photo"]])     # mixed: files added, project skipped
    assert window.project.clips[-1].name == "photo.jpg" and "other.qcut" in warnings[0]
    assert drop(window, [path])
    assert window.project.width == 640
    assert os.path.normcase(window.project_path) == os.path.normcase(str(path))
