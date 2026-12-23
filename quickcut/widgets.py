"""Small reusable widgets."""
from __future__ import annotations

import re

from PySide6.QtGui import QValidator
from PySide6.QtWidgets import QSpinBox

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
