"""Main window and canvas interactions, driven headlessly (Qt offscreen)."""
import time

import pytest
from PySide6.QtCore import QEvent, QPointF, QSettings, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QFileDialog, QGraphicsSceneMouseEvent, QMessageBox

pytestmark = [pytest.mark.gui, pytest.mark.ffmpeg]


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, media, tmp_path, monkeypatch):
    """A MainWindow with one 320x240 clip loaded, isolated from real settings/cache."""
    from quickcut import main_window, media as media_mod

    monkeypatch.setattr(media_mod, "CACHE_DIR", str(tmp_path / "cache"))
    ini = str(tmp_path / "settings.ini")
    monkeypatch.setattr(main_window, "QSettings", lambda *a: QSettings(ini, QSettings.IniFormat))
    monkeypatch.setattr(QFileDialog, "getOpenFileNames",
                        staticmethod(lambda *a, **k: ([media["mp4"]], "")))
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: QMessageBox.Discard))

    w = main_window.MainWindow()
    w.resize(1400, 900)
    w.show()
    w.add_clips()
    deadline = time.time() + 60
    while w.proxies.pending and time.time() < deadline:
        qapp.processEvents()
        time.sleep(0.02)
    assert not w.proxies.pending, "preview proxy took too long"
    c = w.project.clips[0]
    w.select_clip(c.id)
    w.size_preset("native")
    w.canvas.fit()
    qapp.processEvents()
    yield w
    w.close()


class Drag:
    """Send press/move/release to a clip item in scene coordinates."""

    def __init__(self, window):
        self.w = window
        self.c = window.project.clips[0]
        self.item = window.canvas.items_by_id[self.c.id]
        self.item.active = True

    def _ev(self, kind, pos, mods):
        e = QGraphicsSceneMouseEvent(kind)
        e.setButton(Qt.LeftButton)
        e.setButtons(Qt.LeftButton)
        e.setScenePos(pos)
        e.setPos(self.item.mapFromScene(pos))
        e.setModifiers(mods)
        return e

    def __call__(self, start: QPointF, delta: QPointF, mods=Qt.NoModifier) -> str:
        mods |= Qt.AltModifier  # no snapping, so results are exact
        self.item.mousePressEvent(self._ev(QEvent.GraphicsSceneMousePress, start, mods))
        mode = self.item.drag["mode"]
        self.item.mouseMoveEvent(self._ev(QEvent.GraphicsSceneMouseMove, start + delta, mods))
        self.item.mouseReleaseEvent(self._ev(QEvent.GraphicsSceneMouseRelease, start + delta, mods))
        return mode


def set_crop(window, c, *ltrb):
    window.set_crop(c, *ltrb)
    window.canvas.items_by_id[c.id].sync()   # what the UI's crop controls do


def state(c):
    return (c.x, c.y, c.w, c.h, c.crop_l, c.crop_t, c.crop_r, c.crop_b)


def test_clip_loaded_with_proxy(window):
    c = window.project.clips[0]
    assert (c.src_w, c.src_h, c.src_frames, c.trim_out) == (320, 240, 90, 90)
    assert window.proxies.info(c.path).count == 90
    assert window.project.comp_out == 90


def test_move(window):
    d = Drag(window)
    c = d.c
    x, y = c.x, c.y
    assert d(QPointF(c.x + 100, c.y + 100), QPointF(50, 20)) == "move"
    assert (c.x, c.y) == (x + 50, y + 20)


def test_corner_resize_keeps_aspect(window):
    d = Drag(window)
    c = d.c
    assert d(QPointF(c.x + c.w, c.y + c.h), QPointF(-160, 0)) == "resize"
    assert (c.w, c.h) == (160, 120)


def test_edge_masks_without_moving_content(window):
    d = Drag(window)
    c = d.c
    x0 = c.x
    assert d(QPointF(c.x + c.w, c.y + c.h / 2), QPointF(-100, 0)) == "crop"
    assert d(QPointF(c.x, c.y + c.h / 2), QPointF(20, 0)) == "crop"
    assert state(c) == (x0 + 20, c.y, 200, 240, 20, 0, 100, 0)


def test_ctrl_drag_pans_inside_mask_and_clamps(window):
    d = Drag(window)
    c = d.c
    set_crop(window, c, 50, 40, 50, 40)
    rect = (c.x, c.y, c.w, c.h)
    assert d(QPointF(c.x + 50, c.y + 50), QPointF(30, -10), Qt.ControlModifier) == "pan"
    assert (c.x, c.y, c.w, c.h) == rect
    assert (c.crop_l, c.crop_r, c.crop_t, c.crop_b) == (20, 80, 50, 30)
    d(QPointF(c.x + 50, c.y + 50), QPointF(-999, -999), Qt.ControlModifier)
    assert (c.crop_l, c.crop_r, c.crop_t, c.crop_b) == (100, 0, 80, 0)


def test_ctrl_corner_scales_inside_mask(window):
    d = Drag(window)
    c = d.c
    set_crop(window, c, 60, 40, 60, 40)          # mask 200x160 at scale 1
    rect = (c.x, c.y, c.w, c.h)
    assert d(QPointF(c.x + c.w, c.y + c.h), QPointF(100, 0), Qt.ControlModifier) == "scale_in"
    assert (c.x, c.y, c.w, c.h) == rect          # mask didn't move
    assert c.w / c.crop_w == pytest.approx(1.5, abs=0.02)
    assert (c.crop_l, c.crop_t) == (60, 40)      # anchored on the top-left corner
    # shrinking stops once the image just covers the mask
    d(QPointF(c.x + c.w, c.y + c.h), QPointF(-999, -999), Qt.ControlModifier)
    assert c.crop_w <= c.src_w and c.crop_h <= c.src_h
    assert min(c.crop_l, c.crop_r, c.crop_t, c.crop_b) >= 0
    assert c.crop_w == c.src_w or c.crop_h == c.src_h


def test_ctrl_recolors_corner_handles(window, qapp):
    QApplication.sendEvent(window.canvas, QKeyEvent(QEvent.KeyPress, Qt.Key_Control, Qt.ControlModifier))
    assert window.canvas.ctrl_held
    QApplication.sendEvent(window.canvas, QKeyEvent(QEvent.KeyRelease, Qt.Key_Control, Qt.NoModifier))
    assert not window.canvas.ctrl_held


def test_outside_playback_dropdown_and_undo(window):
    c = window.project.clips[0]
    c.start = 30
    window.edited(True)
    window.set_time(10)
    item = window.canvas.items_by_id[c.id]
    assert not item.active
    window.cmb_outside.setCurrentIndex(window.cmb_outside.findData("hold_dim"))
    window.set_time(10)
    assert c.outside == "hold_dim" and item.active and item.dim
    window.commit()
    window.undo()
    assert window.project.clips[0].outside == "hidden"
    window.redo()
    assert window.project.clips[0].outside == "hold_dim"


def test_save_and_reopen(window, tmp_path):
    from quickcut.model import Project
    c = window.project.clips[0]
    c.loop = True
    window.edited(True)
    path = tmp_path / "p.json"
    window.project_path = str(path)
    assert window.save_project()
    assert not window.is_dirty()
    assert Project.load(str(path)).dumps() == window.project.dumps()
