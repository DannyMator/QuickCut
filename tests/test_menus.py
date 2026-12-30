"""Right-click menus of the clip list, the canvas and the timeline."""

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QContextMenuEvent, QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit

from quickcut import applog
from quickcut.model import AudioClip, Clip, Project
from quickcut.timeline import LABEL_W, RULER_H
from test_gui import qapp, window  # noqa: F401  (fixtures)
from test_images import still
from test_timeline import row_y


def item(menu, *path):
    """The action with this text; more texts look in submenus."""
    for text in path:
        a = next(a for a in menu.actions() if a.text().split("\t")[0] == text)
        menu = a.menu()
    return a


def texts(menu):
    return [a.text().split("\t")[0] for a in menu.actions() if not a.isSeparator()]


@pytest.fixture
def shown(window, monkeypatch):  # noqa: F811
    """Right-click somewhere and get the menu, without showing it."""
    menus = []
    monkeypatch.setattr(window.menus, "popup", lambda m, at: menus.append(m))

    def click(widget, x, y):
        menus.clear()
        at = QPoint(round(x), round(y))
        QTest.mousePress(widget, Qt.RightButton, Qt.NoModifier, at)
        QApplication.sendEvent(widget, QContextMenuEvent(QContextMenuEvent.Mouse, at,
                                                         widget.mapToGlobal(at)))
        QTest.mouseRelease(widget, Qt.RightButton, Qt.NoModifier, at)
        return menus[0] if menus else None

    return click


def on_canvas(w, x, y):
    at = w.canvas.mapFromScene(QPointF(x, y))
    return w.canvas.viewport(), at.x(), at.y()


def add_sound(w, name="a.mp3"):
    a = AudioClip(path=name, src_frames=60, trim_out=60)
    w.project.audio.append(a)
    w.refresh_all(a.id)
    w.edited(True)
    return a


# ---- layers -------------------------------------------------------------------
def test_move_layers():
    a, b, c = (still(f"{n}.png") for n in "abc")          # c is on top
    x, y = (AudioClip(path=f"{n}.mp3", src_frames=9, trim_out=9) for n in "xy")   # x is on top
    p = Project(clips=[a, b, c], audio=[x, y])
    assert [p.can_move(i) for i in (a, b, c, x, y)] == [
        (True, False), (True, True), (False, True), (False, True), (True, False)]
    for clip, where, want in ((a, "top", [b, c, a]), (a, "down", [b, a, c]), (b, "up", [a, b, c]),
                              (c, "bottom", [c, a, b]), (b, "up", [c, a, b])):
        p.move_layer(clip, where)
        assert [i.id for i in p.clips] == [i.id for i in want]
    for clip, where, want in ((x, "down", [y, x]), (x, "top", [x, y]), (y, "up", [y, x]),
                              (y, "bottom", [x, y])):
        p.move_layer(clip, where)
        assert [i.id for i in p.audio] == [i.id for i in want]


# ---- clip list ------------------------------------------------------------------
@pytest.mark.gui
@pytest.mark.ffmpeg
def test_list_menu(window, shown, monkeypatch):  # noqa: F811
    w = window
    c = w.project.clips[0]
    w.duplicate_clip()
    box = w.clip_list.visualItemRect(w.clip_list.item(0)).center()
    m = shown(w.clip_list.viewport(), box.x(), box.y())
    assert w.selected() is c
    assert texts(m) == ["Disable", "Rename", "Duplicate", "Show in File Explorer", "Delete"]
    opened = []
    monkeypatch.setattr(applog, "open_folder", lambda path, select: opened.append((path, select)))
    item(m, "Show in File Explorer").trigger()
    assert opened == [(c.path, True)]
    item(m, "Disable").trigger()
    assert not c.visible
    m = shown(w.clip_list.viewport(), box.x(), box.y())
    item(m, "Enable").trigger()
    assert c.visible
    item(m, "Delete").trigger()
    assert c not in w.project.clips and len(w.project.clips) == 1
    m = shown(w.clip_list.viewport(), 20, w.clip_list.viewport().height() - 5)
    assert texts(m) == ["Import…", "Import Audio…", "Add Text"]


@pytest.mark.gui
@pytest.mark.ffmpeg
def test_missing_file_and_text(window):  # noqa: F811
    w = window
    a = add_sound(w, "gone.mp3")
    show = item(w.menus.asset_menu(a), "Show in File Explorer")
    assert not show.isEnabled() and "gone.mp3" in show.toolTip()
    w.add_text()
    w.canvas.stop_editing()
    t = w.selected()
    m = w.menus.asset_menu(t)
    assert "Show in File Explorer" not in texts(m)
    item(m, "Edit Text").trigger()
    assert w.canvas.editing == t.id
    w.canvas.stop_editing()
    w.toggle_clip(t.id)
    assert not item(w.menus.asset_menu(t), "Edit Text").isEnabled()


# ---- canvas -----------------------------------------------------------------------
@pytest.mark.gui
@pytest.mark.ffmpeg
def test_canvas_menu(window, shown):  # noqa: F811
    w = window
    a = w.project.clips[0]
    w.duplicate_clip()
    b = w.project.clips[1]
    mid = b.x + b.w / 2, b.y + b.h / 2
    w.select_clip(a.id)
    m = shown(*on_canvas(w, *mid))             # the selected clip, though b is in front
    assert w.selected() is a
    assert texts(m) == ["Fit", "Fill", "100%", "Center", "Reset Crop", "Bring to Front",
                        "Bring Forward", "Send Backward", "Send to Back", "Disable", "Rename",
                        "Duplicate", "Delete"]
    assert [item(m, t).isEnabled() for t in ("Reset Crop", "Bring to Front", "Send to Back")] == [
        False, True, False]
    item(m, "Bring to Front").trigger()
    assert w.project.clips == [b, a] and w.selected() is a
    assert w.canvas.items_by_id[a.id].zValue() > w.canvas.items_by_id[b.id].zValue()
    item(m, "Fill").trigger()
    assert a.w >= w.project.width and a.h >= w.project.height
    a.crop_l = 10
    item(w.menus.canvas_menu(a), "Reset Crop").trigger()
    assert a.crop_l == 0
    item(m, "100%").trigger()
    w.select_clip(None)
    shown(*on_canvas(w, *mid))                 # nothing selected: the front one
    assert w.selected() is a
    m = shown(*on_canvas(w, 5, 5))             # empty: the selection stays
    assert texts(m) == ["Import…", "Import Audio…", "Add Text", "Fit View"]
    assert w.selected() is a


@pytest.mark.gui
@pytest.mark.ffmpeg
def test_menu_while_typing(window, shown):  # noqa: F811
    w = window
    w.add_text()
    c, view = w.selected(), w.canvas
    mid = c.x + c.w / 2, c.y + c.h / 2
    m = shown(*on_canvas(w, *mid))
    assert view.editing == c.id and texts(m) == ["Cut", "Copy", "Paste", "Delete", "Select All"]
    assert view.text_cursor.selectedText() == "Text"
    item(m, "Cut").trigger()
    assert c.text.text == "" and QGuiApplication.clipboard().text() == "Text"
    m = w.menus.typing_menu()
    assert [item(m, t).isEnabled() for t in ("Cut", "Paste", "Select All")] == [False, True, False]
    item(m, "Paste").trigger()
    assert c.text.text == "Text" and not view.text_cursor.hasSelection()
    item(w.menus.typing_menu(), "Select All").trigger()
    item(w.menus.typing_menu(), "Delete").trigger()
    assert c.text.text == "" and view.editing == c.id
    m = shown(*on_canvas(w, 5, 5))             # outside: the typing ends
    assert view.editing is None and "Import…" in texts(m)


# ---- timeline -----------------------------------------------------------------------
@pytest.mark.gui
@pytest.mark.ffmpeg
def test_name_and_bar_menus(window, shown):  # noqa: F811
    w, tl = window, window.timeline
    c = w.project.clips[0]
    c.has_audio = True
    layers = ["Move to Top", "Move Up", "Move Down", "Move to Bottom"]
    common = ["Disable", "Rename", "Duplicate", "Show in File Explorer"]
    assert texts(shown(tl, 60, row_y(0))) == [*common, *layers, "Delete"]
    m = shown(tl, tl.fx(30), row_y(0))
    assert texts(m) == [*common, "Split Here", "Cut In Here", "Cut Out Here", "Move to Playhead",
                        *layers, "Set Outside Playback", "Set Transition", "Detach Audio",
                        "Delete"]
    a = add_sound(w)
    m = shown(tl, tl.fx(30), row_y(1))
    assert w.selected() is a and texts(m) == [
        *common, "Split Here", "Cut In Here", "Cut Out Here", "Move to Playhead", *layers,
        "Delete"]
    assert not any(item(m, t).isEnabled() for t in layers)       # it's the only audio track


@pytest.mark.gui
@pytest.mark.ffmpeg
def test_cutting_at_the_mouse(window, shown):  # noqa: F811
    w, tl = window, window.timeline
    c = w.project.clips[0]
    w.set_time(5)
    f = tl.xf(round(tl.fx(40)))
    item(shown(tl, tl.fx(40), row_y(0)), "Cut Out Here").trigger()
    assert c.end() == f + 1 and w.t == 5
    f = tl.xf(round(tl.fx(20)))
    item(shown(tl, tl.fx(20), row_y(0)), "Cut In Here").trigger()
    assert (c.start, c.trim_in) == (f, f)
    f = tl.xf(round(tl.fx(30)))
    item(shown(tl, tl.fx(30), row_y(0)), "Split Here").trigger()
    first, second = w.project.clips
    assert first.end() == second.start == f and w.selected() is second and w.t == 5
    m = w.menus.bar_menu(first, first.start)
    assert [item(m, t).isEnabled() for t in ("Split Here", "Cut In Here", "Cut Out Here")] == [
        False, False, True]
    assert not item(w.menus.bar_menu(first, first.end()), "Cut Out Here").isEnabled()
    first.visible = False                      # works on a disabled clip too
    w.select_clip(first.id)
    item(w.menus.bar_menu(first, first.start + 2), "Cut Out Here").trigger()
    assert first.length == 3


@pytest.mark.gui
@pytest.mark.ffmpeg
def test_playback_and_transition_choices(window):  # noqa: F811
    w = window
    c = w.project.clips[0]
    m = w.menus.bar_menu(c, 10)
    sub = item(m, "Set Outside Playback").menu()
    assert texts(sub) == ["Before", "Hidden", "Hold first frame", "Hold first frame, dimmed",
                          "After", "Hidden", "Hold last frame", "Hold last frame, dimmed",
                          "Loop until comp end"]
    assert [a.text() for a in sub.actions() if a.isChecked()] == ["Hidden", "Hidden"]
    item(sub, "Hold first frame").trigger()
    item(sub, "Loop until comp end").trigger()
    assert (c.before, c.after) == ("hold", "loop") and w.cmb_after.currentData() == "loop"
    sub = item(m, "Set Transition").menu()
    assert texts(sub) == ["In", "None", "Blend", "Blur blend", "Out", "None", "Blend", "Blur blend"]
    [a for a in sub.actions() if a.text() == "Blend"][1].trigger()
    assert (c.trans_in, c.trans_out) == ("none", "blend")
    w.undo()
    assert w.project.clips[0].trans_out == "none" and w.project.clips[0].after == "loop"
    s = still("a.png")
    w.project.add_clip(s)
    w.refresh_all(s.id)
    assert "Show image" in texts(item(w.menus.bar_menu(s, 1), "Set Outside Playback").menu())


@pytest.mark.gui
@pytest.mark.ffmpeg
def test_empty_timeline_adds_at_the_mouse(window, shown):  # noqa: F811
    w, tl = window, window.timeline
    w.project.comp_out, w.project.comp_auto = 300, False
    tl.fit()
    x = round(tl.fx(200))
    f = tl.xf(x)
    for y in (row_y(0), tl.height() - 3):      # beside a bar, and below the tracks
        m = shown(tl, x, y)
        assert texts(m) == ["Import…", "Import Audio…", "Add Text", "Fit View"]
    item(m, "Import…").trigger()
    assert w.selected().start == f
    item(m, "Add Text").trigger()
    assert w.selected().text and w.selected().start == f
    x = round(tl.fx(3 / tl.pps() + 90))        # snaps to the end of the first clip
    item(shown(tl, x, tl.height() - 3), "Add Text").trigger()
    assert w.selected().start == 90
    w.set_time(12)
    m = shown(tl, 60, tl.height() - 3) if tl.height() - 3 > RULER_H + 28 * 5 else None
    m = m or w.menus.empty_menu(tl)
    item(m, "Import…").trigger()               # over the names: as from the File menu
    assert w.selected().start == 0
    item(m, "Add Text").trigger()
    assert w.selected().start == 12


@pytest.mark.gui
@pytest.mark.ffmpeg
def test_ruler_menu(window, shown):  # noqa: F811
    w, tl = window, window.timeline
    x = tl.fx(60)
    f = tl.xf(round(x))
    m = shown(tl, x, 10)
    assert texts(m)[:2] == ["Set Comp In Here", "Set Comp Out Here"]
    item(m, "Set Comp Out Here").trigger()
    assert w.project.comp_out == f and not w.project.comp_auto
    x = tl.fx(20)
    item(shown(tl, x, 10), "Set Comp In Here").trigger()
    assert w.project.comp_in == tl.xf(round(x))
    assert not item(w.menus.ruler_menu(5), "Set Comp Out Here").isEnabled()
    assert not item(w.menus.ruler_menu(80), "Set Comp In Here").isEnabled()


# ---- for real --------------------------------------------------------------------------
@pytest.mark.gui
@pytest.mark.ffmpeg
def test_choosing_rename_opens_the_name_field(window, qapp):  # noqa: F811
    w, tl = window, window.timeline
    w.activateWindow()
    tl.setFocus()
    QTest.qWait(50)
    at = QPoint(LABEL_W - 40, row_y(0))
    QApplication.sendEvent(tl, QContextMenuEvent(QContextMenuEvent.Mouse, at, tl.mapToGlobal(at)))
    QTest.qWait(50)
    menu = QApplication.activePopupWidget()
    assert menu and "Move Up" in texts(menu)
    QTest.mouseClick(menu, Qt.LeftButton, Qt.NoModifier,
                     menu.actionGeometry(item(menu, "Rename")).center())
    QTest.qWait(50)
    assert QApplication.activePopupWidget() is None
    edit = QApplication.focusWidget()
    assert isinstance(edit, QLineEdit) and w.clip_list.isAncestorOf(edit)
    QTest.keyClicks(edit, "Mine")
    QTest.keyClick(edit, Qt.Key_Return)
    qapp.processEvents()
    assert w.project.clips[0].name == "Mine"


@pytest.mark.gui
@pytest.mark.ffmpeg
def test_menu_key(window, qapp):  # noqa: F811
    w = window
    for view in (w.clip_list, w.canvas, w.timeline):
        for c in (w.project.clips[0], None):
            w.select_clip(c.id if c else None)
            QApplication.sendEvent(view, QContextMenuEvent(QContextMenuEvent.Keyboard, QPoint(0, 0),
                                                           QPoint(0, 0)))
            menu = QApplication.activePopupWidget()
            assert ("Rename" in texts(menu)) == bool(c), view
            menu.close()
            qapp.processEvents()
