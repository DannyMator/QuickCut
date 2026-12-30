"""Text clips: drawing, editing, saving and export."""
import json
import os
import time

import pytest
from PySide6.QtCore import QEvent, QPointF, QRect, Qt
from PySide6.QtGui import (
    QColor, QFontDatabase, QGuiApplication, QImage, QInputMethodEvent, QKeyEvent, QPainter,
    QTransform,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from quickcut.model import Clip, Project, TextStyle
from quickcut.text import TextLayout, compose, fit_clip, render as render_text
from test_gui import Drag, qapp, window  # noqa: F401  (fixtures)
from test_images import frame, near, still

pytestmark = [pytest.mark.gui, pytest.mark.ffmpeg]


@pytest.fixture(autouse=True)
def arial(qapp):  # noqa: F811
    """Qt's offscreen mode knows no fonts and would draw every letter as an empty box."""
    fonts = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    ids = [QFontDatabase.addApplicationFont(os.path.join(fonts, f))
           for f in ("arial.ttf", "arialbd.ttf")]
    if -1 in ids:
        pytest.skip("Arial not found")


def pixels(img, test):
    return sum(test(img.pixelColor(x, y)) for x in range(0, img.width(), 2)
               for y in range(0, img.height(), 2))


def solid(rgb):
    return lambda c: c.alpha() > 250 and (c.red(), c.green(), c.blue()) == rgb


def text_clip(text="Hi", x=0, y=0, **style) -> Clip:
    c = Clip(path="", src_w=1, src_h=1, src_frames=1, w=1, h=1, trim_out=40, has_audio=False,
             text=TextStyle(text, **style))
    fit_clip(c)
    c.x, c.y = x, y
    return c


def draw(style: TextStyle) -> QImage:
    c = text_clip(**vars(style))
    return compose(c, TextLayout(c.text), QTransform(), QRect(0, 0, int(c.w) + 1, int(c.h) + 1))


# ---- drawing --------------------------------------------------------------------
def test_draw(qapp):  # noqa: F811
    img = draw(TextStyle("Hi", color="#ff0000"))
    assert img.pixelColor(0, 0).alpha() == 0
    assert pixels(img, solid((255, 0, 0))) > 50
    two = draw(TextStyle("Hi\nHi"))
    assert two.width() == img.width() and two.height() > 1.7 * img.height() - 40
    outlined = draw(TextStyle("Hi", outline=6, outline_color="#00ff00"))
    assert pixels(outlined, solid((0, 255, 0))) > 50 and outlined.width() > img.width()
    plain, shadow = (pixels(draw(TextStyle("Hi", shadow=s)),
                            lambda c: c.alpha() > 60 and c.red() < 60) for s in (False, True))
    assert plain == 0 and shadow > 20


def test_alignment_moves_the_short_line(qapp):  # noqa: F811
    def first(align):
        img = draw(TextStyle("I\nWWWWWW", align=align))
        return min(x for x in range(img.width()) for y in range(0, img.height() // 2 - 10, 2)
                   if img.pixelColor(x, y).alpha() > 128)
    assert first("left") < first("center") < first("right")


def test_layout_grows_in_proportion(qapp):  # noqa: F811
    a = TextLayout(TextStyle("Two\nlines", size=40, outline=2, shadow=True))
    b = TextLayout(TextStyle("Two\nlines", size=100, outline=5, shadow=True))
    assert (b.w, b.h) == pytest.approx((2.5 * a.w, 2.5 * a.h))


def test_cursor_positions(qapp):  # noqa: F811
    t = TextLayout(TextStyle("Hello\n\na😀b"))
    end = 5 + 1 + 0 + 1 + 4                       # the emoji counts as two
    for pos in [*range(9), 10, end]:              # 9 would be inside the emoji
        assert t.hit(t.caret(pos).center()) == pos
    assert [t.line_of(p) for p in (0, 5, 6, 7, end)] == [0, 0, 1, 2, 2]
    assert len(t.selection(3, 8)) == 3 and len(t.selection(0, 5)) == 1


def test_empty_and_huge_texts(qapp):  # noqa: F811
    assert render_text(text_clip(""), 200, 100) is not None
    img, x, y = render_text(text_clip("W" * 200, x=-50000, size=1000), 1920, 1080)
    assert (img.width(), x) == (1920, 0) and img.height() <= 1080      # only what's on the canvas
    assert pixels(img, solid((255, 255, 255))) > 10000
    assert render_text(text_clip("Hi", x=5000), 1920, 1080) is None


# ---- export -----------------------------------------------------------------------
def test_text_fades_in_the_export(qapp, render, tmp_path):  # noqa: F811
    """White letters over red, blended in and out; the background never changes."""
    red = tmp_path / "red.png"
    img = QImage(400, 200, QImage.Format_RGB32)
    img.fill(QColor("red"))
    img.save(str(red))
    c = text_clip("I", size=150, bold=True)
    c.trans_in = c.trans_out = "blend"
    c.trans_in_len = c.trans_out_len = 10
    x, y = round(c.w / 2), round(c.h / 2)          # inside the stem
    out, _ = render(Project(width=400, height=200, comp_auto=False, comp_out=40,
                            clips=[still(str(red), 400, 200, trim_out=40), c]))
    for n, g in ((0, 0), (5, 128), (20, 255), (34, 128), (39, 0)):
        got = frame(out, n, tmp_path)
        near(got, x, y, (255, g, g), 20)
        near(got, 395, 195, (255, 0, 0))


def canvas_at_100(w) -> QImage:
    """What the canvas shows, one pixel per canvas pixel."""
    w.select_clip(None)
    QApplication.processEvents()                 # opening a project fits the view a bit later
    w.canvas.resetTransform()
    w.canvas.show_frame(w.t)
    w.canvas.setFixedSize(w.project.width + 60, w.project.height + 60)
    w.canvas.centerOn(w.project.width / 2, w.project.height / 2)
    assert w.canvas.transform().isIdentity()
    QApplication.processEvents()
    at = w.canvas.mapFromScene(QPointF(0, 0))
    return w.canvas.viewport().grab(QRect(at.x(), at.y(), w.project.width, w.project.height)
                                    ).toImage().convertToFormat(QImage.Format_RGB32)


def difference(a: QImage, b: QImage) -> tuple[int, float]:
    """(largest, average) difference per channel, in 0..255."""
    a, b = (i.convertToFormat(QImage.Format_RGB888) for i in (a, b))
    a, b = bytes(a.constBits()), bytes(b.constBits())
    d = [abs(x - y) for x, y in zip(a, b)]
    return max(d), sum(d) / len(d)


@pytest.mark.parametrize("masked", [False, True])
def test_export_matches_the_canvas(window, render, tmp_path, masked):  # noqa: F811
    """Odd and fractional positions, stretched, outlined, with a shadow and off the edge."""
    p = Project(width=480, height=270, comp_auto=False, comp_out=3)
    a = text_clip("Olá mundo\nAVA", x=31.4, y=17.7, size=61.3, outline=2.4, shadow=True,
                  color="#ffcc00", outline_color="#2040c0")
    b = text_clip("off the edge", x=333.3, y=191, size=40, bold=True)
    b.w *= 1.3
    if masked:
        window.set_crop(a, 30, 40, 50, 21)
    p.clips += [a, b]
    window.set_project(p, None)
    shown = canvas_at_100(window)
    # exactly what the export hands to ffmpeg...
    drawn = QImage(480, 270, QImage.Format_RGB32)
    drawn.fill(Qt.black)
    q = QPainter(drawn)
    for c in p.clips:
        img, x, y = render_text(c, 480, 270)
        assert x % 2 == y % 2 == img.width() % 2 == img.height() % 2 == 0
        q.drawImage(x, y, img)
    q.end()
    # (the canvas draws a line around itself)
    inside = QRect(2, 2, 476, 266)
    assert difference(shown.copy(inside), drawn.copy(inside))[0] <= 3
    # ...and what comes out, after video compression
    video = frame(render(p)[0], 1, tmp_path)
    assert difference(shown.copy(inside), video.copy(inside))[1] < 3


def test_nothing_is_drawn_to_disk_before_the_export(window, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(QImage, "save", lambda *a: pytest.fail("saved an image"))
    window.add_text()
    window.text_box.words.setPlainText("Some words")
    window.commit()
    window.undo()
    assert window.project.clips[-1].path == ""


# ---- editor --------------------------------------------------------------------------
@pytest.fixture
def titled(window):  # noqa: F811
    window.set_time(20)
    window.add_text()
    return window, window.project.clips[-1]


def test_add_text(titled):
    w, c = titled
    assert (c.start, c.length, c.name) == (20, 150, "Text") and w.selected() is c
    assert abs(c.x + c.w / 2 - 960) <= 1 and abs(c.y + c.h / 2 - 540) <= 1
    assert w.text_box.isVisible() and w.clip_box.isVisible() and not w.sound_box.isVisible()
    assert w.canvas.editing == c.id and w.canvas.text_cursor.selectedText() == "Text"
    w.select_clip(w.project.clips[0].id)
    assert not w.text_box.isVisible() and not w.canvas.editing
    w.undo()
    assert len(w.project.clips) == 1


def test_typing_does_not_trigger_shortcuts(titled, qapp):  # noqa: F811
    """Space, S, M, I, O, Delete and the arrows are shortcuts everywhere else."""
    w, c = titled
    w.activateWindow()
    w.text_box.words.setFocus()
    w.text_box.words.selectAll()
    qapp.processEvents()
    comp = w.project.comp_in, w.project.comp_out
    QTest.keyClicks(w.text_box.words, "Miso is  <b>")
    QTest.keyClick(w.text_box.words, Qt.Key_Left)
    QTest.keyClick(w.text_box.words, Qt.Key_Delete)
    assert c.text.text == "Miso is  <b" and c in w.project.clips
    assert w.t == 20 and not w.play_timer.isActive() and not w.btn_mute.isChecked()
    assert (w.project.comp_in, w.project.comp_out) == comp
    assert w.clip_list.item(1).text() == "T  Miso is <b"
    assert "&lt;b" in w.lbl_name.text()


def test_style_edits_keep_the_aligned_side(titled):
    w, c = titled
    box = w.text_box
    middle = c.x + c.w / 2
    box.words.setPlainText("A much longer text")
    assert abs(c.x + c.w / 2 - middle) <= 1
    box.align.setCurrentIndex(box.align.findData("left"))
    x = c.x
    box.size.setValue(60)
    assert c.x == x and c.text.size == 60 and (c.w, c.h) == (c.src_w, c.src_h)
    box.bold.setChecked(True)
    box.outline.setValue(4)
    box.shadow.setChecked(True)
    box.color.set_color("#123456")
    box.color.picked.emit()
    assert (c.text.bold, c.text.outline, c.text.shadow, c.text.color) == (True, 4, True, "#123456")
    w.commit()
    w.undo()
    assert w.project.clips[-1].text == TextStyle(size=97)
    assert w.text_box.words.toPlainText() == "Text"
    w.redo()
    assert w.project.clips[-1].text.color == "#123456"


def test_resizing_changes_the_font_size(titled):
    w, c = titled
    d = Drag(w)
    d.c, d.item = c, w.canvas.items_by_id[c.id]
    x, y, wide, size = c.x, c.y, c.w, c.text.size
    d(QPointF(c.x + c.w, c.y + c.h), QPointF(c.w, 0))
    assert c.text.size == pytest.approx(2 * size, abs=2) and (c.x, c.y) == pytest.approx((x, y), abs=0.6)
    assert c.w == c.src_w == pytest.approx(2 * wide, abs=2) and c.h == c.src_h
    assert w.text_box.size.value() == round(c.text.size)
    w.undo()
    assert w.project.clips[-1].text.size == size


def test_save_reopen_and_clear_cache(titled, tmp_path, monkeypatch):
    w, c = titled
    w.text_box.words.setPlainText("Olá\nmundo")
    c.trans_in = "blend"
    w.commit()
    path = tmp_path / "t.qcut"
    w.project.save(str(path))
    saved = json.loads(path.read_text(encoding="utf-8"))["clips"][-1]
    assert saved["path"] == "" and "rel_path" not in saved     # nothing about this PC
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: warned.append(a)))
    size = c.w, c.h
    assert w.open_project(str(path), ask_save=False)
    d = w.project.clips[-1]
    assert not warned and not w.is_dirty()
    assert d.text.text == "Olá\nmundo" and d.trans_in == "blend" and (d.w, d.h) == size
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    w.clear_preview_cache()
    assert not w.proxies.pending - {w.project.clips[0].path}


def test_duplicate_is_independent(titled):
    w, c = titled
    w.duplicate_clip()
    w.text_box.words.setPlainText("Other")
    assert [x.name for x in w.project.clips[1:]] == ["Text", "Other_002"]
    assert not w.timeline.grab().isNull() and still("a.png").text is None


# ---- typing on the canvas -----------------------------------------------------------------
@pytest.fixture
def typing(titled, qapp):  # noqa: F811
    """The new text, with the focus on the canvas and a sender of key presses."""
    w, c = titled
    w.activateWindow()
    w.canvas.setFocus()
    qapp.processEvents()

    def keys(*what, mods=Qt.NoModifier):
        for k in what:
            if not isinstance(k, str):
                QTest.keyClick(w.canvas, k, mods)
                continue
            for ch in k:                       # QTest can't type accents
                if ch.isascii():
                    QTest.keyClick(w.canvas, ch, mods)
                else:
                    qapp.sendEvent(w.canvas, QKeyEvent(QEvent.KeyPress, 0, mods, ch))
    return w, c, keys


def at(w, pos):
    """Where a cursor position is, in the canvas' window."""
    v = w.canvas
    item = v.items_by_id[v.selected_id()]
    from quickcut.text import text_transform
    return v.mapFromScene(text_transform(item.clip).map(item.layout.caret(pos).center()))


def click(w, where, double=False, mods=Qt.NoModifier):
    vp = w.canvas.viewport()
    (QTest.mouseDClick if double else QTest.mouseClick)(vp, Qt.LeftButton, mods, where)


def test_type_on_the_canvas(typing):
    """Typing replaces the selected placeholder, and window shortcuts stay quiet."""
    w, c, keys = typing
    comp = w.project.comp_in, w.project.comp_out
    keys("Miso is  it", Qt.Key_Return, "olá")
    assert c.text.text == "Miso is  it\nolá" == w.text_box.words.toPlainText()
    assert c in w.project.clips and w.t == 20 and not w.play_timer.isActive()
    assert (w.project.comp_in, w.project.comp_out) == comp
    keys(Qt.Key_Up, Qt.Key_End, Qt.Key_Backspace, Qt.Key_Home, Qt.Key_Delete, "m")
    assert c.text.text == "miso is  i\nolá"
    keys(Qt.Key_Down, Qt.Key_End)
    keys(Qt.Key_Home, mods=Qt.ShiftModifier)
    keys(Qt.Key_X, mods=Qt.ControlModifier)
    assert c.text.text == "miso is  i\n" and QGuiApplication.clipboard().text() == "olá"
    keys(Qt.Key_V, Qt.Key_V, mods=Qt.ControlModifier)
    assert c.text.text == "miso is  i\noláolá"
    keys(Qt.Key_Escape)
    assert not w.canvas.editing and w.selected() is c
    keys(Qt.Key_Delete)
    assert c not in w.project.clips


def test_double_click_then_click_to_move_the_cursor(typing, qapp):  # noqa: F811
    w, c, keys = typing
    keys("Hello world", Qt.Key_Escape)
    click(w, at(w, 5), double=True)
    v = w.canvas
    assert v.editing == c.id and v.text_cursor.position() == 5
    keys(",")
    x = c.x
    click(w, at(w, 0))
    keys("> ")
    assert c.text.text == "> Hello, world"
    click(w, at(w, 14))
    keys("!")
    assert c.text.text == "> Hello, world!" and abs(c.x - x) < 200      # clicks don't drag it
    click(w, at(w, 2))
    click(w, at(w, 7), mods=Qt.ShiftModifier)
    assert v.text_cursor.selectedText() == "Hello"
    click(w, at(w, 11), double=True)
    assert v.text_cursor.selectedText() == "world"
    QTest.mousePress(v.viewport(), Qt.LeftButton, Qt.NoModifier, at(w, 0))
    QTest.mouseMove(v.viewport(), at(w, 7))
    QTest.mouseRelease(v.viewport(), Qt.LeftButton, Qt.NoModifier, at(w, 7))
    assert v.text_cursor.selectedText() == "> Hello"
    click(w, v.mapFromScene(QPointF(5, 5)))
    assert not v.editing and v.text_cursor is None
    text = c.text.text
    keys("x")
    assert c.text.text == text


def test_click_works_when_scaled_stretched_and_masked(typing):
    w, c, keys = typing
    keys("Hello world", Qt.Key_Escape)
    c.w *= 1.7
    c.h *= 0.6
    w.commit()
    w.set_crop(c, 0, 0, c.src_w / 2, 0)
    w.canvas.items_by_id[c.id].sync()
    click(w, at(w, 2), double=True)
    for pos in (0, 3, 9, 11):                    # 9 and 11 are behind the mask
        click(w, at(w, pos))
        assert w.canvas.text_cursor.position() == pos


def test_editing_goes_on_in_the_panel(typing, qapp):  # noqa: F811
    w, c, keys = typing
    keys("Hello", Qt.Key_Left)
    w.text_box.bold.click()
    w.text_box.size.setFocus()
    w.text_box.size.setValue(50)
    assert w.canvas.editing == c.id and c.text.bold and c.text.size == 50
    w.canvas.setFocus()
    keys("_")
    assert c.text.text == "Hell_o"
    w.btn_play.setFocus()
    assert not w.canvas.editing


def test_input_methods(typing, qapp):  # noqa: F811
    w, c, keys = typing
    keys("a")
    assert w.canvas.testAttribute(Qt.WA_InputMethodEnabled)
    assert not w.canvas.inputMethodQuery(Qt.ImCursorRectangle).isNull()
    e = QInputMethodEvent("に", [])
    qapp.sendEvent(w.canvas, e)
    assert c.text.text == "a" and w.canvas._composing == "に" and not w.canvas.grab().isNull()
    e = QInputMethodEvent("", [])
    e.setCommitString("日本")
    qapp.sendEvent(w.canvas, e)
    assert c.text.text == "a日本" and not w.canvas._composing


# ---- used to be known issues ---------------------------------------------------------------
def scale(w, c, f):
    c.w, c.h = round(c.w * f), round(c.h * f)
    w.commit()


def test_shrinking_keeps_the_outline(titled):
    w, c = titled
    w.text_box.outline.setValue(3)
    scale(w, c, 0.1)
    assert 0.25 < c.text.outline < 0.35
    scale(w, c, 10)
    assert c.text.outline == pytest.approx(3, rel=0.08)
    assert c.text.outline / c.text.size == pytest.approx(3 / 97)


def test_no_limit_when_growing(titled):
    w, c = titled
    w.text_box.size.setValue(800)
    want = round(c.w * 2), round(c.h * 2)
    scale(w, c, 2)
    assert (round(c.w), round(c.h)) == want and c.text.size == pytest.approx(1600, abs=2)
    w.text_box.bold.setChecked(True)               # other edits leave the size alone
    assert c.text.size == pytest.approx(1600, abs=2)


@pytest.mark.parametrize("where", ["canvas", "words"])
def test_undo_right_after_adding(titled, qapp, where):  # noqa: F811
    w, c = titled
    w.activateWindow()
    to = w.canvas if where == "canvas" else w.text_box.words
    to.setFocus()
    qapp.processEvents()
    QTest.keyClick(to, Qt.Key_Z, Qt.ControlModifier)
    assert len(w.project.clips) == 1 and not w.canvas.editing
    QTest.keyClick(w, Qt.Key_Y, Qt.ControlModifier)
    assert len(w.project.clips) == 2


def test_undo_covers_style_and_typing(typing):
    w, c, keys = typing
    keys("Hello")
    w.commit()
    w.text_box.shadow.setChecked(True)
    w.commit()
    keys("!")
    now = lambda: w.project.clips[-1].text  # noqa: E731
    for text, shadow in (("Hello", True), ("Hello", False), ("Text", False)):
        keys(Qt.Key_Z, mods=Qt.ControlModifier)
        assert (now().text, now().shadow) == (text, shadow)
    assert w.canvas.editing                        # and typing goes on
    keys(Qt.Key_End, "s")
    assert now().text == "Texts"


def test_typing_is_fast(titled):
    """10 texts in the project, and a long line at 1000 px (60 and 800 ms per key before)."""
    w, c = titled
    for _ in range(9):
        w.duplicate_clip()
    w.text_box.words.setPlainText("A long line of words " * 10)
    w.text_box.size.setValue(1000)
    cursor = w.text_box.words.textCursor()
    times = []
    for _ in range(9):
        t = time.perf_counter()
        cursor.insertText("x")
        QApplication.processEvents()
        times.append(time.perf_counter() - t)
    assert sorted(times)[4] < 0.1


def test_long_texts_have_short_names(titled):
    w, c = titled
    w.text_box.words.setPlainText("word " * 1000)
    assert len(c.name) <= 40 and c.name.endswith("…") and c.text.text == "word " * 1000


def test_editing_keeps_the_mask(titled):
    w, c = titled
    w.set_crop(c, 0, 0, 0, c.src_h / 2)
    x, shown = c.x + c.w / 2, c.crop_h / c.src_h
    w.text_box.words.setPlainText("Something longer")
    w.text_box.size.setValue(40)
    assert c.crop_h / c.src_h == pytest.approx(shown) and c.crop_l == c.crop_r == 0
    assert c.x + c.w / 2 == pytest.approx(x)
    scale(w, c, 2)                                 # and resizing changes the font size here too
    assert c.text.size == pytest.approx(80, abs=2)
    assert c.crop_h / c.src_h == pytest.approx(shown)


def test_rounded_fields_do_not_round_the_text(titled):
    w, c = titled
    scale(w, c, 0.77)
    before = c.text.size, c.w, c.h, c.src_w
    w.sx.setValue(w.sx.value() + 5)
    w.commit()
    w.text_box.color.picked.emit()
    assert (c.text.size, c.w, c.h, c.src_w) == before and c.text.size != round(c.text.size)


@pytest.mark.parametrize("kind", ["blend", "blur", "dimmed"])
def test_transitions_match_the_export(window, render, tmp_path, kind):  # noqa: F811
    p = Project(width=480, height=270, comp_auto=False, comp_out=20)
    c = text_clip("Olá mundo", x=71.4, y=77.7, size=61.3, outline=5, shadow=True,
                  color="#ffcc00", outline_color="#2040c0")
    if kind == "dimmed":
        c.trim_out, c.after = 5, "hold_dim"
    else:
        c.trans_in, c.trans_in_len = kind, 16
    p.clips.append(c)
    window.set_project(p, None)
    window.set_time(8)
    shown = canvas_at_100(window)
    video = frame(render(p)[0], 8, tmp_path)
    inside = QRect(2, 2, 476, 266)
    assert difference(shown.copy(inside), video.copy(inside))[1] < 3
    assert pixels(shown.copy(inside), lambda c: c.red() > 40) > 200


def test_export_button(titled, tmp_path, monkeypatch, qapp):  # noqa: F811
    """The whole way through the window, leaving no temporary files."""
    import tempfile
    from PySide6.QtWidgets import QFileDialog
    w, c = titled
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    out = tmp_path / "out.mp4"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a: (str(out), "")))
    done = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: done.append(box.text()))
    monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a: done.append(a)))
    w.project.comp_auto, w.project.comp_out = False, 25
    w.export()
    end = time.time() + 40
    while not done and time.time() < end:
        qapp.processEvents()
        time.sleep(0.01)
    assert done and "Saved out.mp4" in done[0] and out.stat().st_size > 0
    assert not list(temp.iterdir())
