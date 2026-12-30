"""Names, splitting, the background, and dragging transitions on the timeline."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QColorDialog, QLineEdit, QPushButton

from conftest import region_luma
from quickcut.model import AudioClip, Clip, Project
from test_gui import qapp, window  # noqa: F401  (fixtures)
from test_images import still
from test_text import text_clip
from test_timeline import drag, row_y


# ---- splitting ----------------------------------------------------------------
def test_split_a_video():
    c = Clip(path="a.mp4", src_w=2, src_h=2, src_frames=90, trim_in=10, trim_out=70, start=5,
             before="hold", after="hold_dim", trans_in="blend", trans_in_len=8, trans_out="blur",
             trans_out_len=9, fade_in=3, fade_out=50, label="Mine", x=7)
    p = Project(clips=[c, still("top.png")])
    assert p.split_clip(c, 5) is None and p.split_clip(c, 65) is None
    d = p.split_clip(c, 25)
    assert [x.id for x in p.clips][:2] == [c.id, d.id] == p.added[:2] and c.id != d.id
    assert (c.start, c.trim_in, c.trim_out, d.start, d.trim_in, d.trim_out) == (5, 10, 30, 25, 30, 70)
    assert (c.before, c.after, d.before, d.after) == ("hold", "hidden", "hidden", "hold_dim")
    assert (c.trans_in, c.trans_out, d.trans_in, d.trans_out) == ("blend", "none", "none", "blur")
    assert (c.fade_in, c.fade_out, d.fade_in, d.fade_out) == (3, 0, 0, 40)
    assert (c.name, d.name) == ("Mine", "Mine_002") and d.x == 7


@pytest.mark.parametrize("make", [lambda: still("a.png"), lambda: text_clip("Hi")])
def test_split_a_still(qapp, make):  # noqa: F811
    c = make()
    c.start, c.trim_out = 10, 100
    d = Project(clips=[c]).split_clip(c, 40)
    assert (c.start, c.trim_in, c.trim_out, d.start, d.trim_in, d.trim_out) == (10, 0, 30, 40, 0, 70)
    if c.text:
        d.text.text = "Other"
        assert c.text.text == "Hi"


def test_split_inside_a_transition_shortens_it():
    c = still("a.png", trans_in="blend", trans_in_len=30, trans_out="blend", trans_out_len=30)
    c.trim_out = 60
    d = c.split(10)
    assert c.trans_in_len == 9 and c.transition_at(9, 0, 99) == ("none", 1.0)
    assert d.trans_out_len == 30
    e = d.split(50)
    assert e.trans_out_len == 9 and d.trans_out == "none"


def test_only_the_second_part_goes_on_looping():
    c = Clip(path="a.gif", src_w=2, src_h=2, src_frames=40, trim_out=40, after="loop")
    d = c.split(15)
    assert not c.loops and d.loops and d.source_frame_at(40) == 15
    a = AudioClip(path="a.mp3", src_frames=40, trim_out=40, loop=True)
    b = a.split(15)
    assert not a.loop and b.loop


@pytest.mark.ffmpeg
def test_a_split_does_not_change_the_video(media, render):
    c = Clip(path=media["mp4"], src_w=320, src_h=240, src_frames=90, w=320, h=240, trim_in=5,
             trim_out=65)
    p = Project(width=320, height=240, comp_auto=False, comp_out=60, clips=[c])
    whole = region_luma(render(p, "a.mp4")[0], 32, 32, 40, 100)
    p.split_clip(c, 23)
    parts = region_luma(render(p, "b.mp4")[0], 32, 32, 40, 100)
    assert len(parts) == 60 and parts == pytest.approx(whole, abs=2)


@pytest.mark.gui
@pytest.mark.ffmpeg
def test_split_key(window):  # noqa: F811
    w = window
    w.set_time(30)
    w.timeline.setFocus()
    QTest.keyClick(w.timeline, Qt.Key_S)
    a, b = w.project.clips
    assert (a.end(), b.start, b.end()) == (30, 30, 90) and w.selected() is b
    assert b.name == a.name.replace(".mp4", "_002.mp4")
    w.duplicate_clip()
    assert w.selected().name == a.name.replace(".mp4", "_003.mp4")
    w.undo()
    w.undo()
    assert len(w.project.clips) == 1


# ---- names ----------------------------------------------------------------------
def test_names_are_only_labels(qapp, tmp_path):  # noqa: F811
    c, t = still(str(tmp_path / "photo.png")), text_clip("word " * 50)
    a = AudioClip(path="a.mp3", src_frames=9, trim_out=9)
    assert len(t.name) <= 40 and t.name.endswith("…")
    for x in (c, t, a):
        own, path = x.name, x.path
        x.rename("  New\nname ")
        assert x.name == "New name" and x.path == path
        x.rename("x" * 99)
        assert len(x.name) == 40
        x.rename(" ")
        assert x.name == own and x.label == ""
    t.rename("Title")
    t.text.text = "changed"
    p = Project(clips=[c, t], audio=[a], background="#123456")
    q = Project.loads(p.dumps())
    assert q.clips[1].name == "Title" and q.background == "#123456"
    assert Project.from_dict({"clips": []}).background == "#000000"


def test_copies_are_numbered(qapp):  # noqa: F811
    c = Clip(path="C:/a/clip.mp4", src_w=2, src_h=2, src_frames=90, trim_out=90)
    p = Project(clips=[c])
    d = p.split_clip(c, 30)
    e = p.split_clip(d, 60)
    assert [x.name for x in (c, d, e)] == ["clip.mp4", "clip_002.mp4", "clip_003.mp4"]
    assert e.path == c.path and Project.loads(p.dumps()).clips[2].name == "clip_003.mp4"
    d.rename("clip_004.mp4")                        # a name that's taken is skipped
    assert p.split_clip(c, 10).name == "clip_005.mp4"
    e.rename("Intro v1.2")
    assert p.split_clip(e, 70).name == "Intro v1.2_002"
    e.rename("")
    assert e.name == "clip.mp4"
    # another file that already has the number
    p = Project(clips=[still("a.png"), still("a_002.png")])
    assert p.split_clip(p.clips[0], 9).name == "a_003.png"
    # texts still follow their words, and stay short
    t = text_clip("Hi")
    u = Project(clips=[t]).split_clip(t, 1)
    assert u.name == "Hi_002"
    u.text.text = "Bye"
    assert u.name == "Bye_002"
    u.text.text = "word " * 50
    assert len(u.name) <= 40 and u.name.endswith("_002")


def rename(w, name, end=Qt.Key_Return):
    QTest.keyClick(w, Qt.Key_F2)
    edit = QApplication.focusWidget()
    assert isinstance(edit, QLineEdit) and edit.isVisible()
    assert edit.text() == w.selected().name and edit.selectedText() == edit.text()
    QTest.keyClicks(edit, name)
    QTest.keyClick(edit, end)
    QApplication.processEvents()


@pytest.mark.gui
@pytest.mark.ffmpeg
def test_f2_renames(window, qapp):  # noqa: F811
    w = window
    c = w.project.clips[0]
    path, own = c.path, c.name
    rename(w, "Six Im sos")                # keys that are shortcuts elsewhere
    assert c.name == "Six Im sos" and c.path == path and len(w.project.clips) == 1
    assert w.clip_list.currentItem().text() == "Six Im sos" and "Six Im sos" in w.lbl_name.text()
    rename(w, "No", Qt.Key_Escape)
    assert c.name == "Six Im sos"
    w.undo()
    assert w.project.clips[0].name == own and w.clip_list.item(0).text() == own
    w.add_text()                           # while typing on the canvas
    t = w.selected()
    rename(w, "Title")
    assert w.canvas.editing is None and t.text.text == "Text"
    assert w.clip_list.currentItem().text() == "T  Title"
    t.text.text = "Hello"
    w.on_text_edited()
    assert t.name == "Title" and w.clip_list.currentItem().text() == "T  Title"
    w.select_clip(None)
    QTest.keyClick(w, Qt.Key_F2)           # nothing selected


# ---- menus, background --------------------------------------------------------------
@pytest.mark.gui
@pytest.mark.ffmpeg
def test_menus(window):  # noqa: F811
    menus = {a.text(): [x.text() for x in a.menu().actions()] for a in window.menuBar().actions()}
    i = menus["&File"].index("Import…")
    assert menus["&File"][i - 1:i + 4] == ["", "Import…", "Import Audio…", "Add Text", ""]
    assert menus["&Edit"][-4:] == ["Duplicate", "Split at Playhead", "Rename", "Remove Clip"]
    row = window.clip_list.parentWidget().findChildren(QPushButton)
    assert [b.text() for b in row] == ["Import", "Add Text"]
    QTest.keyClick(window, Qt.Key_Delete)
    assert not window.project.clips


@pytest.mark.gui
@pytest.mark.ffmpeg
def test_background(window, monkeypatch):  # noqa: F811
    w = window
    monkeypatch.setattr(QColorDialog, "getColor", staticmethod(lambda *a: QColor("#2060c0")))
    w.background.click()
    assert w.project.background == "#2060c0"
    w.project.clips[0].visible = False
    w.edited(True)
    img = w.canvas.viewport().grab().toImage()
    assert img.pixelColor(img.rect().center()).name() == "#2060c0"
    w.undo()
    w.undo()
    assert w.project.background == w.background.color == "#000000"


# ---- transitions on the timeline -------------------------------------------------------
@pytest.mark.gui
@pytest.mark.ffmpeg
def test_drag_transitions(window):  # noqa: F811
    w, tl = window, window.timeline
    c = w.project.clips[0]
    assert tl.transition_bars(c) == {}
    c.trans_in, c.trans_in_len, c.trans_out, c.trans_out_len = "blend", 20, "blur", 20
    w.edited(True)
    y = row_y(0)
    move = lambda f0, f1, mods=Qt.AltModifier: drag(                         # noqa: E731
        tl, (tl.fx(f0), y), (tl.fx((f0 + f1) / 2), y), (tl.fx(f1), y), mods=mods)
    move(20, 35)
    assert (c.trans_in_len, c.start, c.trim_in, c.trim_out) == (35, 0, 0, 90)
    assert w.s_tin.value() == 35
    move(70, 50)
    assert c.trans_out_len == 40
    move(50, 10)                           # they can't cross
    assert c.trans_out_len == 54 and sum(c.transitions(0, 90)[2:]) == 89
    w.undo()
    c = w.project.clips[0]
    assert c.trans_out_len == 40
    move(35, -20)                          # stays one frame long, and can be dragged back
    assert c.trans_in_len == 1 and c.start == 0
    x = tl.transition_bars(c)["trans_in"]
    drag(tl, (x, y), (x + 40, y), (x + 80, y), mods=Qt.AltModifier)
    assert c.trans_in_len == 1 + round(80 / tl.pps())
    w.set_time(30)
    n = c.trans_in_len
    move(n, 30 + 4 / tl.pps(), Qt.NoModifier)       # snaps to the playhead
    assert c.trans_in_len == 30
    drag(tl, (tl.fx(0) + 2, y), (tl.fx(5), y), (tl.fx(10), y), mods=Qt.AltModifier)
    assert c.trim_in > 0                   # the ends still trim
