"""Timeline view (zoom/pan/fit) and track interactions, driven with real mouse events."""
import copy

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication, QToolBar

from quickcut.timeline import LABEL_W, ROW_H, RULER_H
from test_gui import qapp, window  # noqa: F401  (fixtures)

pytestmark = [pytest.mark.gui, pytest.mark.ffmpeg]


@pytest.fixture
def three(window):  # noqa: F811
    """Three clips named by id: a (bottom, added first), b, c (top)."""
    p = window.project
    a = p.clips[0]
    a.id = "a"
    p.added = ["a"]
    for i in "bc":
        d = copy.deepcopy(a)
        d.id = i
        p.add_clip(d)
    window.refresh_all("a")
    window.commit()
    window.timeline.fit()
    return window


def row_y(row):
    return RULER_H + row * ROW_H + ROW_H / 2


def mouse(w, kind, x, y, button=Qt.LeftButton, mods=Qt.NoModifier):
    pos = QPointF(x, y)
    held = Qt.NoButton if kind == QEvent.MouseButtonRelease else button
    QApplication.sendEvent(w, QMouseEvent(kind, pos, w.mapToGlobal(pos), button, held, mods))


def drag(w, *points, button=Qt.LeftButton, mods=Qt.NoModifier):
    mouse(w, QEvent.MouseButtonPress, *points[0], button, mods)
    for pt in points[1:]:
        mouse(w, QEvent.MouseMove, *pt, button, mods)
    mouse(w, QEvent.MouseButtonRelease, *points[-1], button, mods)


def double_click(w, x, y):
    for kind in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease,
                 QEvent.MouseButtonDblClick, QEvent.MouseButtonRelease):
        mouse(w, kind, x, y)


def check(w, row):
    drag(w, (15, row_y(row)))


def wheel(w, x, y, delta, mods=Qt.NoModifier):
    pos = QPointF(x, y)
    e = QWheelEvent(pos, w.mapToGlobal(pos), QPoint(), QPoint(0, delta), Qt.NoButton, mods,
                    Qt.NoScrollPhase, False)
    QApplication.sendEvent(w, e)
    return e


def order(w):
    return "".join(c.id for c in w.project.clips)   # bottom -> top


def test_wheel_zooms_at_the_mouse(three):
    tl = three.timeline
    x = LABEL_W + 400
    f, pps = (x - LABEL_W) / tl.pps() + tl.view0, tl.pps()
    wheel(tl, x, row_y(0), 240)
    assert tl.pps() > pps
    assert tl.fx(f) == pytest.approx(x)
    for _ in range(100):
        wheel(tl, x, row_y(0), 120)
    assert tl.span == 10
    for _ in range(200):
        wheel(tl, x, row_y(0), -120)
    assert tl.span == tl.max_span()


def test_wheel_over_names_leaves_zoom_alone(three):
    tl = three.timeline
    span = tl.span
    wheel(tl, 20, row_y(0), 120)
    assert tl.span == span


def test_shift_wheel_and_middle_drag_pan(three):
    tl = three.timeline
    wheel(tl, LABEL_W + 100, row_y(0), 480)
    span, v0 = tl.span, tl.view0
    wheel(tl, LABEL_W + 100, row_y(0), -120, Qt.ShiftModifier)
    v1 = tl.view0
    assert v1 > v0
    drag(tl, (500, 40), (560, 40), button=Qt.MiddleButton)
    assert tl.view0 < v1 and tl.span == span


def test_f_fits_the_view_under_the_mouse(three, monkeypatch):
    tl, p = three.timeline, three.project
    p.comp_in, p.comp_out, p.comp_auto = 20, 60, False
    calls = []
    monkeypatch.setattr(three.canvas, "fit", lambda: calls.append("canvas"))
    monkeypatch.setattr(tl, "underMouse", lambda: True)
    three.fit_view()
    assert calls == []
    assert tl.view0 < 20 and tl.view0 + tl.span > 60 and tl.span < 45
    monkeypatch.setattr(tl, "underMouse", lambda: False)
    three.fit_view()
    assert calls == ["canvas"]


def test_dragging_comp_out_keeps_the_scale(three):
    tl, p = three.timeline, three.project
    view = tl.view0, tl.span
    x = tl.fx(p.comp_out)
    drag(tl, (x, 5), (x - 200, 5), (x - 300, 5), mods=Qt.AltModifier)
    assert p.comp_out < 90 and not p.comp_auto
    assert (tl.view0, tl.span) == view


@pytest.mark.parametrize("x", [LABEL_W + 300, 40])   # the bar, and the name
def test_vertical_drag_changes_layer_only(three, x):
    tl = three.timeline
    three.project.find("c").start = 0
    drag(tl, (x, row_y(0)), (x + 1, row_y(0) + 6), (x + 80, row_y(2)))
    assert order(three) == "cab"
    assert three.project.find("c").start == 0
    assert three.canvas.items_by_id["c"].zValue() == 0
    assert [three.clip_list.item(i).data(Qt.UserRole) for i in range(3)] == ["a", "b", "c"]
    three.undo()
    assert order(three) == "abc"


def test_horizontal_drag_changes_time_only(three):
    tl = three.timeline
    x = LABEL_W + 300
    drag(tl, (x, row_y(0)), (x + 6, row_y(0) + 1), (x + 200, row_y(2)), mods=Qt.AltModifier)
    assert order(three) == "abc"
    assert three.project.find("c").start == pytest.approx(200 / tl.pps(), abs=1)


def test_checkbox_toggles_and_keeps_selection(three):
    tl = three.timeline
    for sel in "ab":      # another clip selected, then the toggled one
        three.select_clip(sel)
        for visible in (False, True):
            check(tl, 1)
            assert three.project.find("b").visible == visible
            assert three.selected_id() == tl.selected_id == sel
    assert three.canvas.selected_id() == "b"
    check(tl, 1)
    three.undo()
    assert three.project.find("b").visible


def test_double_click_does_not_toggle(three):
    for x in (LABEL_W + 300, 40):
        double_click(three.timeline, x, row_y(1))
        assert three.project.find("b").visible
    double_click(three.timeline, 15, row_y(1))    # two quick clicks on the checkbox
    assert three.project.find("b").visible


def test_deactivated_clip_can_be_removed(three):
    three.select_clip("b")
    check(three.timeline, 1)
    three.remove_clip()
    assert order(three) == "ac"


def test_shortcuts_popup_is_in_the_help_menu(three):
    help_menu = three.menuBar().actions()[-1].menu()
    a = next(a for a in help_menu.actions() if "Shortcuts" in a.text())
    a.trigger()
    dlg = three.shortcuts_dialog
    assert dlg.isVisible() and not dlg.isModal()
    dlg.close()
    a.trigger()
    assert three.shortcuts_dialog is dlg and dlg.isVisible()


def test_playhead_stays_in_view_when_stepping(three):
    tl = three.timeline
    three.set_time(0)
    wheel(tl, LABEL_W + 1, row_y(0), 1200)
    for _ in range(int(tl.span) + 5):
        three.step(1)
    assert tl.in_view(three.t)
    three.step(-60)
    three.go_start()
    assert tl.in_view(0)


def test_paints_every_state_at_any_zoom(three):
    a, b, c = three.project.clips
    a.trim_in, a.trim_out, a.start, a.before, a.after = 20, 40, 30, "hold", "loop"
    b.trim_out, b.after, b.visible = 50, "hold_dim", False
    for delta in (0, 6000, -12000):
        wheel(three.timeline, LABEL_W + 300, row_y(0), delta)
        assert not three.timeline.grab().isNull()


def test_toolbar_is_gone_and_export_button_is_last(three, monkeypatch):
    assert not three.findChildren(QToolBar)
    b = three.btn_export
    assert b.geometry().right() >= three.tscroll.geometry().right() - 1
    shown = [a.text() for m in three.menuBar().actions() for a in m.menu().actions()]
    for name in ("New", "Open…", "Save", "Save As…", "Undo", "Redo", "Add Clips…", "Duplicate",
                 "Fit View", "Export MP4…"):
        assert name in shown
