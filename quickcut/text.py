"""Draws text clips. The canvas and the export both go through compose(), so they look the same.
Texts are laid out once at a fixed size and scaled from there: nothing depends on the zoom."""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import replace
from functools import lru_cache

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen, QTextLayout, QTextOption,
    QTransform,
)

from .model import Clip, TextStyle

REF = 256                  # font size (pixels) that lines are laid out at
SHARE = {"left": 0, "center": 0.5, "right": 1}
SHADOW_ALPHA = 190 / 255
STAMP_AREA = 2_000_000     # pixels; bigger lines aren't kept
STAMP_BYTES = 128 * 1024 * 1024
COLOR_TABLES = ("COLR", "CBDT", "sbix", "SVG ")       # fonts with these have coloured glyphs


def utf16_len(t: str) -> int:
    """Length as Qt counts it: an emoji is two."""
    return len(t.encode("utf-16-le", "surrogatepass")) // 2


def _font(family: str, bold: bool, italic: bool) -> QFont:
    f = QFont(family)
    f.setPixelSize(REF)
    f.setBold(bold)
    f.setItalic(italic)
    f.setHintingPreference(QFont.PreferNoHinting)
    f.setStyleStrategy(QFont.StyleStrategy(QFont.PreferAntialias.value
                                           | QFont.NoSubpixelAntialias.value))
    return f


class _Line:
    """One line at the reference size, with its baseline at y = 0."""

    def __init__(self, text: str, font: QFont):
        self.length = utf16_len(text)
        self.layout = QTextLayout(text, font)
        option = QTextOption(Qt.AlignLeft | Qt.AlignAbsolute)
        option.setWrapMode(QTextOption.NoWrap)
        self.layout.setTextOption(option)
        self.layout.beginLayout()
        line = self.layout.createLine()
        line.setLineWidth(1e7)
        self.layout.endLayout()
        self.width = line.horizontalAdvance()
        self.base = line.ascent()
        self.fill = QPainterPath()         # letters in the text's colour
        self.shape = QPainterPath()        # everything, for the outline and shadow
        self.special = []                  # glyph runs that paths can't show: colour emoji
        for run in self.layout.glyphRuns():
            raw, path = run.rawFont(), QPainterPath()
            for glyph, at in zip(run.glyphIndexes(), run.positions()):
                path.addPath(raw.pathForGlyph(glyph).translated(at.x(), at.y() - self.base))
            self.shape.addPath(path)
            if (any(raw.fontTable(t).size() for t in COLOR_TABLES)
                    or path.isEmpty() and not run.boundingRect().isEmpty()):
                self.special.append(run)
            else:
                self.fill.addPath(path)
        self.bounds = self.shape.boundingRect()
        for run in self.special:
            self.bounds |= run.boundingRect().translated(0, -self.base)
        self.fill.setFillRule(Qt.WindingFill)
        self.shape.setFillRule(Qt.WindingFill)

    def x(self, pos: int) -> float:
        got = self.layout.lineAt(0).cursorToX(min(max(0, pos), self.length))
        return got[0] if isinstance(got, tuple) else got

    def cursor(self, x: float) -> int:
        return self.layout.lineAt(0).xToCursor(x)


@lru_cache(maxsize=4096)
def _line(family: str, bold: bool, italic: bool, text: str) -> _Line:
    return _Line(text, _font(family, bold, italic))


@lru_cache(maxsize=64)
def _metrics(family: str, bold: bool, italic: bool) -> tuple[float, float, float]:
    m = QFontMetricsF(_font(family, bold, italic))
    return m.ascent(), m.height(), m.lineSpacing()


class _Stamps:
    """Lines as they were last drawn, so typing in a long text only draws the line that changed."""

    def __init__(self):
        self.images: OrderedDict[tuple, QImage] = OrderedDict()
        self.bytes = 0

    def get(self, key: tuple, draw) -> QImage:
        img = self.images.get(key)
        if img is None:
            img = self.images[key] = draw()
            self.bytes += img.sizeInBytes()
            while self.bytes > STAMP_BYTES and len(self.images) > 1:
                self.bytes -= self.images.popitem(last=False)[1].sizeInBytes()
        self.images.move_to_end(key)
        return img


_stamps = _Stamps()


class TextLayout:
    """Where everything in a text goes. Coordinates are text pixels: canvas pixels as long as
    the clip isn't stretched. Everything grows in proportion with size and outline."""

    def __init__(self, s: TextStyle):
        self.style = replace(s)            # a copy: the clip's own style changes while editing
        look = s.font, s.bold, s.italic
        self.lines = [_line(*look, t) for t in s.text.split("\n")]
        self.k = s.size / REF
        ascent, height, spacing = (v * self.k for v in _metrics(*look))
        self.ascent, self.line_h, self.spacing = ascent, height, spacing
        self.shift = s.size * 0.05 if s.shadow else 0.0
        # letters may lean out of their line (italics), so leave a little room
        self.pad = s.size * 0.12 + s.outline + 2 * self.shift
        self.text_w = max(ln.width for ln in self.lines) * self.k
        self.w = self.text_w + 2 * self.pad
        self.h = height + spacing * (len(self.lines) - 1) + 2 * self.pad

    def left(self, i: int) -> float:
        spare = self.text_w - self.lines[i].width * self.k
        return self.pad + spare * SHARE[self.style.align]

    def top(self, i: int) -> float:
        return self.pad + i * self.spacing

    # ---- cursor positions, counted like Qt does (UTF-16, line breaks are 1) --------------
    def start(self, i: int) -> int:
        """Position of the first character of a line."""
        return sum(ln.length + 1 for ln in self.lines[:i])

    def line_of(self, pos: int) -> int:
        for i, ln in enumerate(self.lines):
            if pos <= ln.length:
                return i
            pos -= ln.length + 1
        return len(self.lines) - 1

    def caret(self, pos: int) -> QRectF:
        """The cursor in front of a character; its width is 0."""
        i = self.line_of(pos)
        x = self.left(i) + self.lines[i].x(pos - self.start(i)) * self.k
        return QRectF(x, self.top(i), 0, self.line_h)

    def hit(self, at: QPointF) -> int:
        """The cursor position nearest to a point."""
        i = min(max(0, int((at.y() - self.pad) // self.spacing)), len(self.lines) - 1)
        return self.start(i) + self.lines[i].cursor((at.x() - self.left(i)) / self.k)

    def selection(self, a: int, b: int) -> list[QRectF]:
        """Boxes behind the characters from a to b."""
        boxes, start = [], 0
        for i, ln in enumerate(self.lines):
            lo, hi = max(a, start), min(b, start + ln.length)
            if lo <= hi and a <= start + ln.length and b > start:
                x0, x1 = sorted((ln.x(lo - start) * self.k, ln.x(hi - start) * self.k))
                if b > start + ln.length:              # the line break is selected too
                    x1 += self.style.size * 0.2
                boxes.append(QRectF(self.left(i) + x0, self.top(i), x1 - x0, self.spacing))
            start += ln.length + 1
        return boxes

    # ---- painting ------------------------------------------------------------------------
    def _paint_lines(self, p: QPainter, area: QRectF, color: QColor, outline: bool = False,
                     letters: bool = False):
        """Paint the lines that show in the area: their outline, all shapes in one colour, or
        the letters as they are. The painter's coordinates are text pixels."""
        width = 2 * self.style.outline / self.k if outline else 0.0     # reference pixels
        pen = QPen(color, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)

        def draw(q: QPainter, ln: _Line):
            q.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing
                             | QPainter.SmoothPixmapTransform)
            if outline:
                q.strokePath(ln.shape, pen)
            elif letters:
                q.fillPath(ln.fill, color)
                q.setPen(color)
                for run in ln.special:
                    q.drawGlyphRun(QPointF(0, -ln.base), run)
            else:
                q.fillPath(ln.shape, color)

        def stamp(ln: _Line, box: QRect, to_box: QTransform) -> QImage:
            img = QImage(box.size(), QImage.Format_ARGB32_Premultiplied)
            img.fill(Qt.transparent)
            q = QPainter(img)
            q.setTransform(to_box)
            draw(q, ln)
            q.end()
            return img

        room = width / 2 + REF * 0.05
        base = p.transform()
        shown = max(256.0, base.mapRect(area).width())     # wider lines are mostly out of view
        for i, ln in enumerate(self.lines):
            box = ln.bounds.adjusted(-room, -room, room, room)
            place = QTransform(self.k, 0, 0, self.k, self.left(i), self.top(i) + self.ascent)
            if not place.mapRect(box).intersects(area):
                continue
            t = place * base
            # whole pixels, and the rest in steps of 1/8 so stamps can be used again
            x, y = round(t.dx() * 8), round(t.dy() * 8)
            sx, sy = round(t.m11(), 9), round(t.m22(), 9)
            part = QTransform(sx, 0, 0, sy, x % 8 / 8, y % 8 / 8)
            box = part.mapRect(box).toAlignedRect()
            p.save()
            if box.width() * box.height() > STAMP_AREA or box.width() > 2 * shown:
                p.setTransform(part * QTransform.fromTranslate(x // 8, y // 8))
                draw(p, ln)
            else:
                key = (ln, color.rgba(), width, letters, sx, sy, x % 8, y % 8)
                img = _stamps.get(key, lambda: stamp(
                    ln, box, part * QTransform.fromTranslate(-box.x(), -box.y())))
                p.resetTransform()
                p.drawImage(QPoint(x // 8 + box.x(), y // 8 + box.y()), img)
            p.restore()

    def _paint_shadow(self, p: QPainter, area: QRectF):
        """Drawn small, then smoothly scaled up, which softens it. The size of these blocks
        only depends on the text, so the shadow is as soft at any zoom."""
        block = max(1.0, self.shift / 2)
        r = area.intersected(QRectF(0, 0, self.w, self.h))
        if r.isEmpty():
            return
        cells = QRectF(r.x() / block, r.y() / block, r.width() / block, r.height() / block
                       ).toAlignedRect().adjusted(-2, -2, 2, 2)
        small = QImage(cells.size(), QImage.Format_ARGB32_Premultiplied)
        small.fill(Qt.transparent)
        q = QPainter(small)
        q.setRenderHint(QPainter.Antialiasing)
        q.translate(-cells.x(), -cells.y())
        q.scale(1 / block, 1 / block)
        q.translate(self.shift, self.shift)
        around = r.translated(-self.shift, -self.shift).adjusted(-2 * block, -2 * block,
                                                                 2 * block, 2 * block)
        self._paint_lines(q, around, QColor(Qt.black))
        if self.style.outline:
            self._paint_lines(q, around, QColor(Qt.black), outline=True)
        q.end()
        p.save()
        p.setOpacity(SHADOW_ALPHA)
        p.drawImage(QRectF(cells.x() * block, cells.y() * block,
                           cells.width() * block, cells.height() * block), small)
        p.restore()

    def paint(self, p: QPainter, area: QRectF):
        """Paint what shows in the area. The painter's coordinates are text pixels."""
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing
                         | QPainter.SmoothPixmapTransform)
        if self.style.shadow:
            self._paint_shadow(p, area)
        if self.style.outline:
            self._paint_lines(p, area, QColor(self.style.outline_color), outline=True)
        self._paint_lines(p, area, QColor(self.style.color), letters=True)


# ---- text clips -------------------------------------------------------------------------------
def whole_rect(c: Clip) -> QRectF:
    """The uncropped clip on the canvas."""
    kx, ky = c.w / c.crop_w, c.h / c.crop_h
    return QRectF(c.x - c.crop_l * kx, c.y - c.crop_t * ky, c.src_w * kx, c.src_h * ky)


def text_transform(c: Clip) -> QTransform:
    """From text pixels to the canvas."""
    r = whole_rect(c)
    return QTransform(c.w / c.crop_w, 0, 0, c.h / c.crop_h, r.x(), r.y())


def compose(c: Clip, layout: TextLayout, view: QTransform, rect: QRect,
            whole: bool = False) -> QImage:
    """The part of a text clip inside `rect`, on a transparent background. `view` goes from
    the canvas to the pixels rect counts in. whole: leave out the mask."""
    img = QImage(rect.size(), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    to_image = text_transform(c) * view * QTransform.fromTranslate(-rect.x(), -rect.y())
    back, ok = to_image.inverted()
    if not ok or img.isNull():
        return img
    shown = QRectF(0, 0, c.src_w, c.src_h) if whole else QRectF(c.crop_l, c.crop_t,
                                                                c.crop_w, c.crop_h)
    p = QPainter(img)
    p.setTransform(to_image)
    p.setClipRect(shown)
    layout.paint(p, back.mapRect(QRectF(img.rect())).intersected(shown))
    p.end()
    return img


def render(c: Clip, width: int, height: int) -> tuple[QImage, int, int] | None:
    """(image, x, y) of a text clip for the export: just what's on the canvas, pixel for pixel.
    None if nothing is."""
    # a blur blend also picks up what's a little outside
    room = int(4 * c.blur) + 2 if "blur" in (c.trans_in, c.trans_out) else 0
    r = (QRectF(c.x, c.y, c.w, c.h).toAlignedRect()
         .intersected(QRect(-room, -room, width + 2 * room, height + 2 * room)))
    if r.isEmpty():
        return None
    # ffmpeg places overlays on even pixels
    x, y = r.x() // 2 * 2, r.y() // 2 * 2
    r = QRect(x, y, -((x - r.x() - r.width()) // 2) * 2, -((y - r.y() - r.height()) // 2) * 2)
    return compose(c, TextLayout(c.text), QTransform(), r), x, y


def fit_clip(c: Clip):
    """Give a text clip the size of its text. Keeps its scale, the side it's aligned to, and the
    share of it that's masked."""
    t = TextLayout(c.text)
    if abs(t.w - c.src_w) < 0.01 and abs(t.h - c.src_h) < 0.01:
        return
    kx, ky = c.w / c.crop_w, c.h / c.crop_h
    fx, fy = t.w / c.src_w, t.h / c.src_h
    c.crop_l, c.crop_r, c.crop_t, c.crop_b = (c.crop_l * fx, c.crop_r * fx,
                                              c.crop_t * fy, c.crop_b * fy)
    c.src_w, c.src_h = t.w, t.h
    w, h = c.crop_w * kx, c.crop_h * ky
    c.x += (c.w - w) * SHARE[c.text.align]
    c.y += (c.h - h) / 2
    c.w, c.h = w, h


def absorb_scale(c: Clip) -> bool:
    """Turn the scale of a resized text into its font size, without changing how it looks."""
    if abs(c.h - c.crop_h) <= 0.51:            # sizes on the canvas are rounded
        return False
    f = c.h / c.crop_h
    even = abs(c.w - c.crop_w * f) <= 1        # not stretched
    c.text.size *= f
    c.text.outline *= f
    c.src_w, c.src_h = c.src_w * f, c.src_h * f
    c.crop_l, c.crop_r, c.crop_t, c.crop_b = (v * f for v in (c.crop_l, c.crop_r,
                                                              c.crop_t, c.crop_b))
    if even:
        c.w = c.crop_w
    c.h = c.crop_h
    return True
