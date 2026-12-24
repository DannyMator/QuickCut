"""Small reusable widgets."""
from __future__ import annotations

import re

from PySide6.QtCore import Signal
from PySide6.QtGui import QValidator
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSpinBox,
    QToolButton, QVBoxLayout,
)

from .model import FPS, fmt_time


class TimeSpin(QSpinBox):
    """Integer frames shown as mm:ss:ff. Accepts 'mm:ss:ff', 'ss:ff' or seconds ('1.5')."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRange(0, FPS * 60 * 60 * 24)
        self.setKeyboardTracking(False)
        self.setAccelerated(True)

    def textFromValue(self, v: int) -> str:
        return fmt_time(v)

    def valueFromText(self, text: str) -> int:
        text = text.strip()
        try:
            if ":" in text:
                parts = [int(p or 0) for p in text.split(":")]
                while len(parts) < 3:
                    parts.insert(0, 0)
                m, s, f = parts[-3:]
                return (m * 60 + s) * FPS + f
            return round(float(text) * FPS)
        except ValueError:
            return self.value()

    def validate(self, text, pos):
        if re.fullmatch(r"[\d:.]*", text.strip()):
            return QValidator.Acceptable, text, pos
        return QValidator.Invalid, text, pos


class UpdateBar(QFrame):
    """Non-blocking strip shown above the editor when a newer version is available."""
    download = Signal()
    whats_new = Signal()
    skip = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("UpdateBar")
        self.setStyleSheet("#UpdateBar { background: #1f4f7a; border-bottom: 1px solid #2f7fc8; }"
                           "#UpdateBar QLabel { color: #ffffff; }")
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 4, 6, 4)
        self.label = QLabel()
        h.addWidget(self.label, 1)
        self.btn_download = QPushButton("Download")
        self.btn_notes = QPushButton("What's New")
        self.btn_skip = QPushButton("Skip This Version")
        for b, sig in ((self.btn_download, self.download), (self.btn_notes, self.whats_new),
                       (self.btn_skip, self.skip)):
            b.clicked.connect(sig)
            h.addWidget(b)
        close = QToolButton()
        close.setText("✕")
        close.setToolTip("Hide until next start")
        close.setAutoRaise(True)
        close.clicked.connect(self.hide)
        h.addWidget(close)
        self.hide()

    def show_update(self, version: str, current: str):
        self.label.setText(f"<b>QuickCut {version}</b> is available. You have {current}.")
        self.show()


# columns of (section, [(keys or gesture, what it does)])
SHORTCUTS = [
    [("Canvas", [
        ("Drag a clip", "Move it"),
        ("Drag a blue corner", "Resize, keeping the aspect ratio"),
        ("Shift + drag a corner", "Resize freely"),
        ("Drag an orange edge", "Mask (crop) that side"),
        ("Ctrl + drag a clip", "Move the image inside its mask"),
        ("Ctrl + drag a corner", "Scale the image inside its mask"),
        ("Alt while dragging", "Turn off snapping"),
        ("Wheel", "Zoom"),
        ("Middle-drag", "Pan"),
        ("F", "Fit the canvas in view"),
     ]),
     ("Project", [
        ("Ctrl + N", "New project"),
        ("Ctrl + O", "Open project"),
        ("Ctrl + S", "Save"),
        ("Ctrl + Shift + S", "Save as"),
        ("Ctrl + E", "Export MP4"),
     ])],
    [("Timeline", [
        ("Drag a clip sideways", "Change when it starts"),
        ("Drag a clip or its name up/down", "Change its layer"),
        ("Drag a clip's ends", "Trim it, or change how long an image shows"),
        ("Alt while dragging", "Turn off snapping"),
        ("Checkbox by the name", "Turn the track on or off"),
        ("Wheel", "Zoom at the mouse"),
        ("Wheel over the names", "Scroll the tracks"),
        ("Shift + wheel, or middle-drag", "Pan"),
        ("F, mouse over the timeline", "Fit the composition range in view"),
     ]),
     ("Playback", [
        ("Space", "Play or pause"),
        ("← / →", "Step one frame"),
        ("Shift + ← / →", "Step ten frames"),
        ("Home", "Go to the composition in point"),
        ("I / O", "Set composition in / out at the playhead"),
     ]),
     ("Editing", [
        ("Ctrl + I", "Add clips"),
        ("Drop files on the window", "Add them, starting at 0"),
        ("Drop files on the timeline", "Add them, starting at the mouse"),
        ("Ctrl + D", "Duplicate the selected clip"),
        ("Delete", "Remove the selected clip"),
        ("Ctrl + Z", "Undo"),
        ("Ctrl + Y, or Ctrl + Shift + Z", "Redo"),
     ])],
]


class ShortcutsDialog(QDialog):
    """Help > Keyboard & Mouse Shortcuts. Non-modal, so it can stay open while editing."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Keyboard & Mouse Shortcuts")
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 24, 28, 20)
        v.setSpacing(20)
        cols = QHBoxLayout()
        cols.setSpacing(56)
        for sections in SHORTCUTS:
            g = QGridLayout()
            g.setHorizontalSpacing(28)
            g.setVerticalSpacing(9)
            row = 0
            for title, items in sections:
                if row:
                    g.setRowMinimumHeight(row, 16)
                    row += 1
                head = QLabel(title)
                head.setStyleSheet("font-size: 15px; font-weight: bold; color: #7fd0ff;")
                g.addWidget(head, row, 0, 1, 2)
                row += 1
                for keys, what in items:
                    k = QLabel(keys)
                    k.setStyleSheet("font-weight: bold;")
                    g.addWidget(k, row, 0)
                    g.addWidget(QLabel(what), row, 1)
                    row += 1
            g.setRowStretch(row, 1)
            g.setColumnStretch(1, 1)
            cols.addLayout(g)
        v.addLayout(cols)
        box = QDialogButtonBox(QDialogButtonBox.Close)
        box.rejected.connect(self.close)
        v.addWidget(box)
