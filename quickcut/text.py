"""Draws text clips. A text becomes a transparent PNG, and from there on it's an image clip:
the preview and the export both use that file, so they look the same."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import asdict

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen

from .media import ProxyInfo
from .model import Clip, TextStyle

MAX_SIDE = 16000           # pixels; longer texts are drawn smaller


def _font(s: TextStyle, size: float) -> QFont:
    f = QFont(s.font)
    f.setPixelSize(max(1, round(size)))
    f.setBold(s.bold)
    f.setItalic(s.italic)
    f.setHintingPreference(QFont.PreferNoHinting)
    f.setStyleStrategy(QFont.StyleStrategy(QFont.PreferAntialias.value
                                           | QFont.NoSubpixelAntialias.value))
    return f


def draw(s: TextStyle) -> QImage:
    """The text on a transparent background, cropped to its lines plus room for the effects."""
    lines = s.text.split("\n")
    size = float(s.size)
    while True:
        font = _font(s, size)
        fm = QFontMetricsF(font)
        shift = max(1.0, size * 0.05) if s.shadow else 0.0
        # letters may lean out of their line (italics), so leave a little room
        pad = size * 0.12 + s.outline + 2 * shift
        text_w = max(fm.horizontalAdvance(t) for t in lines)
        w, h = text_w + 2 * pad, fm.height() + fm.lineSpacing() * (len(lines) - 1) + 2 * pad
        if max(w, h) <= MAX_SIDE or size <= 1:
            break
        size = max(1.0, size * MAX_SIDE / max(w, h) * 0.98)
    # even, so the export doesn't have to resample it
    img = QImage(int(w / 2 + 1) * 2, int(h / 2 + 1) * 2, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)

    placed, path = [], QPainterPath()
    for i, t in enumerate(lines):
        spare = text_w - fm.horizontalAdvance(t)
        at = QPointF(pad + spare * {"left": 0, "center": 0.5, "right": 1}[s.align],
                     pad + fm.ascent() + i * fm.lineSpacing())
        placed.append((at, t))
        path.addText(at, font, t)
    path.setFillRule(Qt.WindingFill)
    pen = QPen(QColor(s.outline_color), 2 * s.outline, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)

    if s.shadow:
        shade = QImage(img.size(), QImage.Format_ARGB32_Premultiplied)
        shade.fill(Qt.transparent)
        p = QPainter(shade)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(shift, shift)
        dark = QColor(0, 0, 0, 190)
        p.fillPath(path, dark)
        if s.outline:
            p.setCompositionMode(QPainter.CompositionMode_Source)    # don't darken twice
            p.strokePath(path, QPen(dark, 2 * s.outline, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.end()
        k = max(1.0, shift / 2)                    # soften: down and smoothly back up
        how = Qt.IgnoreAspectRatio, Qt.SmoothTransformation
        shade = shade.scaled(max(1, round(img.width() / k)), max(1, round(img.height() / k)),
                             *how).scaled(img.size(), *how)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    if s.shadow:
        p.drawImage(0, 0, shade)
    if s.outline:
        p.strokePath(path, pen)
    p.setFont(font)                                # drawText, as paths have no colour emoji
    p.setPen(QColor(s.color))
    for at, t in placed:
        p.drawText(at, t)
    p.end()
    return img


class TextImages:
    """Keeps the drawn texts of this session as files, one folder per look."""

    def __init__(self):
        self.dir: tempfile.TemporaryDirectory | None = None

    def get(self, s: TextStyle) -> tuple[str, ProxyInfo]:
        """(image file, preview info) of a text, drawn if it wasn't yet."""
        if self.dir is None:
            self.dir = tempfile.TemporaryDirectory(prefix="quickcut-text-",
                                                   ignore_cleanup_errors=True)
        key = hashlib.sha1(json.dumps(asdict(s), sort_keys=True).encode()).hexdigest()[:16]
        folder = os.path.join(self.dir.name, key)
        path = os.path.join(folder, "000000.png")      # the name ProxyInfo looks for
        img = QImage(path) if os.path.exists(path) else QImage()
        if img.isNull():
            os.makedirs(folder, exist_ok=True)
            img = draw(s)
            if not img.save(path):
                raise OSError(f"Couldn't write {path}")
        return path, ProxyInfo(folder, 1, img.width(), img.height(), "png")

    def close(self):
        if self.dir:
            self.dir.cleanup()
            self.dir = None


def fit_clip(c: Clip, w: int, h: int):
    """Give a text clip its new image size, keeping its scale and the side it's aligned to."""
    if (w, h) == (c.src_w, c.src_h):
        return
    kx, ky = c.w / c.crop_w, c.h / c.crop_h
    c.crop_l = c.crop_t = c.crop_r = c.crop_b = 0      # the old mask would cut the new text
    nw, nh = round(w * kx), round(h * ky)
    c.x = round(c.x + (c.w - nw) * {"left": 0, "center": 0.5, "right": 1}[c.text.align])
    c.y = round(c.y + (c.h - nh) / 2)
    c.src_w, c.src_h, c.w, c.h = w, h, nw, nh
