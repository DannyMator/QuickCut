"""Small reusable widgets."""
from __future__ import annotations

import re

from PySide6.QtCore import Signal
from PySide6.QtGui import QValidator
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSpinBox, QToolButton

from .model import FPS, fmt_time


class TimeSpin(QSpinBox):
    """Integer frames shown as mm:ss:ff. Accepts 'mm:ss:ff', 'ss:ff' or seconds ('1.5')."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRange(0, FPS * 60 * 60)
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
