"""Text clips: drawing, editing, saving and export."""
import json
import os

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from quickcut.model import Clip, Project, TextStyle
from quickcut.text import MAX_SIDE, TextImages, draw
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


# ---- drawing --------------------------------------------------------------------
def test_draw(qapp):  # noqa: F811
    img = draw(TextStyle("Hi", color="#ff0000"))
    assert img.width() % 2 == img.height() % 2 == 0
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


def test_empty_and_huge_texts(qapp):  # noqa: F811
    assert not draw(TextStyle("")).isNull()
    img = draw(TextStyle("W" * 60, size=1000))
    assert not img.isNull() and img.width() <= MAX_SIDE + 2


# ---- export -----------------------------------------------------------------------
def test_text_fades_in_the_export(qapp, render, tmp_path):  # noqa: F811
    """White letters over red, blended in and out; the background never changes."""
    import test_images
    from PySide6.QtGui import QColor, QImage
    red = tmp_path / "red.png"
    img = QImage(400, 200, QImage.Format_RGB32)
    img.fill(QColor("red"))
    img.save(str(red))
    images = TextImages()
    path, info = images.get(TextStyle("I", size=150, bold=True))
    x, y = info.w // 2, info.h // 2          # inside the stem
    assert QImage(path).pixelColor(x, y).alpha() == 255
    c = Clip(path=path, src_w=info.w, src_h=info.h, src_frames=1, w=info.w, h=info.h, trim_out=40,
             trans_in="blend", trans_in_len=10, trans_out="blend", trans_out_len=10,
             text=TextStyle("I", size=150, bold=True))
    out, _ = render(Project(width=400, height=200, comp_auto=False, comp_out=40,
                            clips=[test_images.still(str(red), 400, 200, trim_out=40), c]))
    for n, g in ((0, 0), (5, 128), (20, 255), (34, 128), (39, 0)):
        got = frame(out, n, tmp_path)
        near(got, x, y, (255, g, g), 20)
        near(got, 395, 195, (255, 0, 0))
    images.close()
    assert not os.path.exists(path)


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
    assert not w.canvas.items_by_id[c.id].image.isNull()
    w.select_clip(w.project.clips[0].id)
    assert not w.text_box.isVisible()
    w.undo()
    assert len(w.project.clips) == 1


def test_typing_does_not_trigger_shortcuts(titled, qapp):  # noqa: F811
    """Space, S, M, I, O, Delete and the arrows are shortcuts everywhere else."""
    w, c = titled
    w.activateWindow()
    w.text_box.start_typing()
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


def test_resizing_redraws_at_the_new_size(titled):
    w, c = titled
    d = Drag(w)
    d.c, d.item = c, w.canvas.items_by_id[c.id]
    x, y, wide, size = c.x, c.y, c.w, c.text.size
    d(QPointF(c.x + c.w, c.y + c.h), QPointF(c.w, 0))
    assert c.text.size == pytest.approx(2 * size, abs=2) and (c.x, c.y) == (x, y)
    assert c.w == c.src_w == pytest.approx(2 * wide, rel=0.03) and c.h == c.src_h
    assert w.text_box.size.value() == c.text.size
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
    assert w.proxies.frame(d.path, 0) is not None
    folder = w.texts.dir.name
    w.saved_state = w.project.dumps()
    w.close()
    assert not os.path.exists(folder)


def test_duplicate_is_independent(titled):
    w, c = titled
    w.duplicate_clip()
    w.text_box.words.setPlainText("Other")
    assert [x.name for x in w.project.clips[1:]] == ["Text", "Other"]
    assert not w.timeline.grab().isNull() and still("a.png").text is None
