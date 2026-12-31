"""Small reusable widgets."""
from __future__ import annotations

import re

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QContextMenuEvent, QValidator
from PySide6.QtWidgets import (
    QColorDialog, QDialog, QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QProgressBar,
    QPushButton, QSpinBox, QStyledItemDelegate, QTextBrowser, QToolButton,
    QVBoxLayout,
)

from .model import FPS, MAX_NAME, fmt_time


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


class ClipList(QListWidget):
    menu = Signal(QPoint, str)     # right-click: where on the screen, clip id ("": empty space)

    def contextMenuEvent(self, e):
        if e.reason() == QContextMenuEvent.Keyboard:
            it = self.currentItem()
            at = self.visualItemRect(it).center() if it else self.viewport().rect().center()
        else:
            at = e.pos()
            it = self.itemAt(at)
        self.menu.emit(self.viewport().mapToGlobal(at), it.data(Qt.UserRole) if it else "")


class NameEditor(QStyledItemDelegate):
    """Renames a clip in the clip list of the main window. The marks in front of the names
    ("T", a note) aren't part of them."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window

    def createEditor(self, parent, option, index):
        edit = QLineEdit(parent)
        edit.setAcceptDrops(False)       # the main window handles dropped files
        return edit

    def setEditorData(self, edit, index):
        c = self.window.project.find(index.data(Qt.UserRole))
        if c:
            edit.setMaxLength(max(MAX_NAME, len(c.name)))     # file names can be longer
            edit.setText(c.name)
            edit.selectAll()

    def setModelData(self, edit, model, index):
        self.window.set_clip_name(self.window.clip_list.item(index.row()), edit.text())


class UpdateBar(QFrame):
    """Non-blocking strip above the editor that takes an update from notice to install."""
    download = Signal()
    whats_new = Signal()
    skip = Signal()
    cancel = Signal()
    restart = Signal()
    later = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("UpdateBar")
        self.setStyleSheet("#UpdateBar { background: #1f4f7a; border-bottom: 1px solid #2f7fc8; }"
                           "#UpdateBar QLabel { color: #ffffff; }")
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 4, 6, 4)
        self.label = QLabel()
        h.addWidget(self.label, 1)
        self.progress = QProgressBar()
        self.progress.setFixedWidth(260)
        h.addWidget(self.progress)
        self.btn_download = QPushButton()
        self.btn_notes = QPushButton("What's New")
        self.btn_skip = QPushButton("Skip This Version")
        self.btn_cancel = QPushButton("Cancel")
        self.btn_restart = QPushButton("Restart to Update")
        self.btn_restart.setToolTip("Close QuickCut, install the update and reopen this project")
        self.btn_later = QPushButton("Later")
        self.btn_later.setToolTip("Install the update when you close QuickCut")
        for b, sig in ((self.btn_download, self.download), (self.btn_restart, self.restart),
                       (self.btn_later, self.later), (self.btn_notes, self.whats_new),
                       (self.btn_skip, self.skip), (self.btn_cancel, self.cancel)):
            b.clicked.connect(sig)
            h.addWidget(b)
        self.btn_close = QToolButton()
        self.btn_close.setText("✕")
        self.btn_close.setToolTip("Hide until next start")
        self.btn_close.setAutoRaise(True)
        self.btn_close.clicked.connect(self.hide)
        h.addWidget(self.btn_close)
        self.hide()

    def _state(self, text: str, *shown):
        self.label.setText(text)
        for w in (self.progress, self.btn_download, self.btn_restart, self.btn_later,
                  self.btn_notes, self.btn_skip, self.btn_cancel, self.btn_close):
            w.setVisible(w in shown)
        self.show()

    def show_update(self, version: str, current: str, in_app: bool = False):
        """in_app: QuickCut can install it itself; otherwise the browser downloads it."""
        self.btn_download.setText("Update" if in_app else "Download")
        self._state(f"<b>QuickCut {version}</b> is available. You have {current}.",
                    self.btn_download, self.btn_notes, self.btn_skip, self.btn_close)

    def show_downloading(self, version: str):
        self.set_progress(0)
        self._state(f"Downloading <b>QuickCut {version}</b>. You can keep working.",
                    self.progress, self.btn_cancel)

    def set_progress(self, percent: int):
        self.progress.setRange(0, 100 if percent >= 0 else 0)
        self.progress.setValue(max(0, percent))

    def show_ready(self, version: str):
        self._state(f"<b>QuickCut {version}</b> is ready to install.",
                    self.btn_restart, self.btn_later, self.btn_notes, self.btn_close)

    def show_failed(self, version: str):
        self.btn_download.setText("Try Again")
        self._state(f"Couldn't download <b>QuickCut {version}</b>.",
                    self.btn_download, self.btn_close)


class NotesDialog(QDialog):
    """Release notes, in a view that scrolls when they're long."""

    def __init__(self, title: str, notes: str, accept: str = "", parent=None):
        """accept: text of an extra button that closes the dialog as accepted."""
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(620, 560)
        v = QVBoxLayout(self)
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(True)
        self.view.setMarkdown(notes)
        v.addWidget(self.view)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        if accept:
            buttons.addButton(accept, QDialogButtonBox.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        v.addWidget(buttons)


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
        ("Double-click a text", "Type in it; Esc or a click outside ends"),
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
        ("Drag the thin line in a clip", "Change how long its transition takes"),
        ("Drag the dots on an audio track", "Fade in and out"),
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
        ("M", "Mute the preview"),
     ]),
     ("Editing", [
        ("Right-click", "Actions for what's under the mouse"),
        ("Ctrl + I", "Import clips"),
        ("Ctrl + Shift + I", "Import audio, or the sound of a video"),
        ("Ctrl + T", "Add text at the playhead"),
        ("S", "Split the selected clip or audio track at the playhead"),
        ("F2", "Rename the selected clip (not its file)"),
        ("Drop files on the window", "Import them, starting at 0"),
        ("Drop files on the timeline", "Import them, starting at the mouse"),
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
