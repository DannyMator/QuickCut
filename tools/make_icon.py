"""Draw the QuickCut icon and write quickcut/resources/quickcut.ico (+ a 256 px PNG).

Run: .venv\\Scripts\\python tools\\make_icon.py
Two overlapping clip frames in the editor's colours (blue = resize, orange = mask).
"""
from __future__ import annotations

import os
import struct
import sys

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPen

SIZES = [16, 24, 32, 48, 64, 128, 256]
OUT = os.path.join(os.path.dirname(__file__), "..", "quickcut", "resources")


def render(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 256.0

    # background tile
    g = QLinearGradient(0, 0, 0, size)
    g.setColorAt(0, QColor("#2c3442"))
    g.setColorAt(1, QColor("#16191f"))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(g))
    p.drawRoundedRect(QRectF(8 * s, 8 * s, 240 * s, 240 * s), 52 * s, 52 * s)

    # back frame (blue)
    stroke = max(1.5, 16 * s)
    p.setBrush(QColor(56, 168, 255, 70))
    p.setPen(QPen(QColor("#38a8ff"), stroke))
    p.drawRoundedRect(QRectF(44 * s, 52 * s, 120 * s, 96 * s), 14 * s, 14 * s)

    # front frame (orange)
    p.setBrush(QColor(255, 176, 32, 90))
    p.setPen(QPen(QColor("#ffb020"), stroke))
    p.drawRoundedRect(QRectF(92 * s, 108 * s, 120 * s, 96 * s), 14 * s, 14 * s)

    # play triangle in the front frame (dropped at tiny sizes)
    if size >= 32:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ffffff"))
        cx, cy, r = 152 * s, 156 * s, 24 * s
        from PySide6.QtCore import QPointF
        p.drawPolygon([QPointF(cx - r * 0.7, cy - r), QPointF(cx - r * 0.7, cy + r),
                       QPointF(cx + r, cy)])
    p.end()
    return img


def png_bytes(img: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


def write_ico(path: str, images: list[QImage]):
    """ICO with PNG-compressed entries (supported since Windows Vista)."""
    blobs = [png_bytes(i) for i in images]
    header = struct.pack("<HHH", 0, 1, len(blobs))
    offset = 6 + 16 * len(blobs)
    entries = b""
    for img, blob in zip(images, blobs):
        w = img.width() if img.width() < 256 else 0
        entries += struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
    with open(path, "wb") as f:
        f.write(header + entries + b"".join(blobs))


def main():
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)  # noqa: F841
    os.makedirs(OUT, exist_ok=True)
    images = [render(sz) for sz in SIZES]
    write_ico(os.path.join(OUT, "quickcut.ico"), images)
    images[-1].save(os.path.join(OUT, "quickcut.png"))
    print("wrote", os.path.abspath(OUT))


if __name__ == "__main__":
    main()
