"""Properties of a text clip: the words and how they look."""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFontComboBox, QFormLayout, QGroupBox,
    QHBoxLayout, QPlainTextEdit, QSpinBox, QToolButton,
)

from .model import MAX_TEXT_SIZE, Clip
from .text import utf16_len
from .widgets import ColorButton


class WordsEdit(QPlainTextEdit):
    """The words of a text. The canvas types in the same document.
    Ctrl+Z and Ctrl+Y go to the window, whose undo covers the words, style and position."""

    def __init__(self):
        super().__init__()
        self.setUndoRedoEnabled(False)

    def event(self, e):
        if (e.type() == QEvent.ShortcutOverride and e.modifiers() & Qt.ControlModifier
                and e.key() in (Qt.Key_Z, Qt.Key_Y)):
            e.ignore()
            return False
        return super().event(e)

    def change_to(self, text: str):
        """Replace only what's different, so cursors stay where they are."""
        old = self.toPlainText()
        if old == text:
            return
        short = min(len(old), len(text))
        a = next((i for i in range(short) if old[i] != text[i]), short)
        b = next((i for i in range(short - a) if old[-1 - i] != text[-1 - i]), short - a)
        cur = QTextCursor(self.document())
        cur.setPosition(utf16_len(old[:a]))
        cur.setPosition(utf16_len(old[:len(old) - b]), QTextCursor.KeepAnchor)
        cur.insertText(text[a:len(text) - b])


class TextPanel(QGroupBox):
    """Edits the clip given to load() directly, then says so."""
    edited = Signal()

    def __init__(self, parent=None):
        super().__init__("Text", parent)
        self.clip: Clip | None = None
        f = QFormLayout(self)
        self.words = WordsEdit()
        self.words.setPlaceholderText("Type here. Enter starts a new line.")
        self.words.setTabChangesFocus(True)
        self.words.setFixedHeight(76)
        self.words.setAcceptDrops(False)       # the main window handles dropped files
        self.words.textChanged.connect(
            lambda: self._put(text=self.words.toPlainText()))
        f.addRow(self.words)
        self.font_box = QFontComboBox()
        self.font_box.setMinimumWidth(80)
        self.font_box.currentFontChanged.connect(lambda font: self._put(font=font.family()))
        f.addRow("Font", self.font_box)
        self.size = QSpinBox()
        self.size.setRange(1, MAX_TEXT_SIZE)
        self.size.setSuffix(" px")
        self.size.setKeyboardTracking(False)
        self.size.valueChanged.connect(lambda v: self._put(size=v))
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
            row.addWidget(b)
        self.bold.toggled.connect(lambda on: self._put(bold=on))
        self.italic.toggled.connect(lambda on: self._put(italic=on))
        self.color.picked.connect(lambda: self._put(color=self.color.color))
        row.addWidget(self.color)
        f.addRow("Size", row)
        self.align = QComboBox()
        for value in ("left", "center", "right"):
            self.align.addItem(value.capitalize(), value)
        self.align.setToolTip("How lines line up, and which side stays put while you type")
        self.align.currentIndexChanged.connect(
            lambda _: self._put(align=self.align.currentData()))
        f.addRow("Align", self.align)
        self.outline = QDoubleSpinBox()
        self.outline.setDecimals(1)
        self.outline.setRange(0, 999)
        self.outline.setSuffix(" px")
        self.outline.setSpecialValueText("None")
        self.outline.setKeyboardTracking(False)
        self.outline.valueChanged.connect(lambda v: self._put(outline=v))
        self.outline_color = ColorButton("Outline colour")
        self.outline_color.picked.connect(
            lambda: self._put(outline_color=self.outline_color.color))
        row = QHBoxLayout()
        row.addWidget(self.outline, 1)
        row.addWidget(self.outline_color)
        f.addRow("Outline", row)
        self.shadow = QCheckBox("Shadow")
        self.shadow.toggled.connect(lambda on: self._put(shadow=on))
        f.addRow("", self.shadow)
        self.hide()

    def load(self, clip: Clip | None):
        """Show a clip; hidden for anything that isn't text."""
        self.clip = None               # so filling the fields edits nothing
        s = clip.text if clip else None
        self.setVisible(s is not None)
        if s is None:
            return
        self.words.change_to(s.text)
        if self.font_box.currentFont().family() != s.font:
            self.font_box.setCurrentFont(QFont(s.font))
        self.size.setValue(round(s.size))
        self.bold.setChecked(s.bold)
        self.italic.setChecked(s.italic)
        self.color.set_color(s.color)
        self.align.setCurrentIndex(self.align.findData(s.align))
        self.outline.setValue(s.outline)
        self.outline_color.set_color(s.outline_color)
        self.shadow.setChecked(s.shadow)
        self.clip = clip

    def _put(self, **changes):
        """Change just what was edited: fields show rounded sizes, and a missing font as another."""
        if self.clip is None:
            return
        for name, value in changes.items():
            setattr(self.clip.text, name, value)
        self.edited.emit()
