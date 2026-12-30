"""Properties of a text clip: the words and how they look."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QFontComboBox, QFormLayout, QGroupBox, QHBoxLayout,
    QPlainTextEdit, QPushButton, QSpinBox, QToolButton,
)

from .model import MAX_TEXT_SIZE, Clip


class ColorButton(QPushButton):
    picked = Signal()

    def __init__(self, tip: str):
        super().__init__()
        self.setToolTip(tip)
        self.setFixedWidth(44)
        self.color = "#ffffff"
        self.clicked.connect(self._pick)

    def set_color(self, color: str):
        self.color = color
        self.setStyleSheet(f"background:{color}; border:1px solid #777; min-height:18px")

    def _pick(self):
        c = QColorDialog.getColor(QColor(self.color), self.window(), self.toolTip())
        if c.isValid():
            self.set_color(c.name())
            self.picked.emit()


class TextPanel(QGroupBox):
    """Edits the clip given to load() directly, then says so."""
    edited = Signal()

    def __init__(self, parent=None):
        super().__init__("Text", parent)
        self.clip: Clip | None = None
        f = QFormLayout(self)
        self.words = QPlainTextEdit()
        self.words.setPlaceholderText("Type here. Enter starts a new line.")
        self.words.setTabChangesFocus(True)
        self.words.setFixedHeight(76)
        self.words.setAcceptDrops(False)       # the main window handles dropped files
        self.words.textChanged.connect(self._apply)
        f.addRow(self.words)
        self.font_box = QFontComboBox()
        self.font_box.setMinimumWidth(80)
        self.font_box.currentFontChanged.connect(self._apply)
        f.addRow("Font", self.font_box)
        self.size = QSpinBox()
        self.size.setRange(4, MAX_TEXT_SIZE)
        self.size.setSuffix(" px")
        self.size.setKeyboardTracking(False)
        self.size.valueChanged.connect(self._apply)
        self.bold, self.italic = QToolButton(), QToolButton()
        self.color = ColorButton("Text colour")
        row = QHBoxLayout()
        row.addWidget(self.size, 1)
        for b, text, tip, css in ((self.bold, "B", "Bold", "font-weight:bold"),
                                  (self.italic, "I", "Italic", "font-style:italic")):
            b.setText(text)
            b.setToolTip(tip)
            b.setStyleSheet(css)
            b.setCheckable(True)
            b.toggled.connect(self._apply)
            row.addWidget(b)
        self.color.picked.connect(self._apply)
        row.addWidget(self.color)
        f.addRow("Size", row)
        self.align = QComboBox()
        for value in ("left", "center", "right"):
            self.align.addItem(value.capitalize(), value)
        self.align.setToolTip("How lines line up, and which side stays put while you type")
        self.align.currentIndexChanged.connect(self._apply)
        f.addRow("Align", self.align)
        self.outline = QSpinBox()
        self.outline.setRange(0, 100)
        self.outline.setSuffix(" px")
        self.outline.setSpecialValueText("None")
        self.outline.setKeyboardTracking(False)
        self.outline.valueChanged.connect(self._apply)
        self.outline_color = ColorButton("Outline colour")
        self.outline_color.picked.connect(self._apply)
        row = QHBoxLayout()
        row.addWidget(self.outline, 1)
        row.addWidget(self.outline_color)
        f.addRow("Outline", row)
        self.shadow = QCheckBox("Shadow")
        self.shadow.toggled.connect(self._apply)
        f.addRow("", self.shadow)
        self.hide()

    def load(self, clip: Clip | None):
        """Show a clip; hidden for anything that isn't text."""
        self.clip = None               # so filling the fields edits nothing
        s = clip.text if clip else None
        self.setVisible(s is not None)
        if s is None:
            return
        if self.words.toPlainText() != s.text:     # or the cursor would jump while typing
            self.words.setPlainText(s.text)
        if self.font_box.currentFont().family() != s.font:
            self.font_box.setCurrentFont(QFont(s.font))
        self.size.setValue(s.size)
        self.bold.setChecked(s.bold)
        self.italic.setChecked(s.italic)
        self.color.set_color(s.color)
        self.align.setCurrentIndex(self.align.findData(s.align))
        self.outline.setValue(s.outline)
        self.outline_color.set_color(s.outline_color)
        self.shadow.setChecked(s.shadow)
        self.clip = clip

    def _apply(self, *_):
        if self.clip is None:
            return
        s = self.clip.text
        s.text = self.words.toPlainText()
        if self.sender() is self.font_box:     # a font missing on this PC isn't replaced
            s.font = self.font_box.currentFont().family()
        s.size, s.outline = self.size.value(), self.outline.value()
        s.bold, s.italic = self.bold.isChecked(), self.italic.isChecked()
        s.color, s.outline_color = self.color.color, self.outline_color.color
        s.align, s.shadow = self.align.currentData(), self.shadow.isChecked()
        self.edited.emit()

    def start_typing(self):
        self.words.setFocus()
        self.words.selectAll()
