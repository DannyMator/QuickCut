"""Properties of a sound: an audio track, or the sound of the selected video."""
from __future__ import annotations

import html

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton,
    QSlider, QToolButton,
)

from .model import FPS, MAX_DB, MIN_DB, AudioClip, Clip
from .widgets import TimeSpin


class VolumeSpin(QDoubleSpinBox):
    """dB; the lowest value is silence."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRange(MIN_DB, MAX_DB)
        self.setDecimals(1)
        self.setSingleStep(0.5)
        self.setSuffix(" dB")
        self.setSpecialValueText("Silent")
        self.setKeyboardTracking(False)


class SoundPanel(QGroupBox):
    """Edits the item given to load() directly, then says so."""
    edited = Signal()
    timing = Signal(str)         # "start" / "in" / "out": use the playhead
    split = Signal()
    normalize = Signal()
    detach = Signal()

    def __init__(self, parent=None):
        super().__init__("Audio", parent)
        self.item: Clip | AudioClip | None = None
        self.form = f = QFormLayout(self)
        self.lbl_name, self.lbl_src = QLabel(), QLabel()
        self.lbl_name.setWordWrap(True)
        self.lbl_src.setStyleSheet("color:#999")
        f.addRow(self.lbl_name)
        f.addRow(self.lbl_src)
        self.play = QCheckBox("Use the video's sound")
        self.play.toggled.connect(self._apply)
        f.addRow(self.play)

        self.volume = VolumeSpin()
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(round(MIN_DB), round(MAX_DB))
        self.slider.setToolTip("Volume. 0 dB leaves the sound as it is.")
        self.slider.valueChanged.connect(self.volume.setValue)
        self.volume.valueChanged.connect(self._apply)
        f.addRow("Volume", self.volume)
        f.addRow(self.slider)
        row = QHBoxLayout()
        self.btn_reset = self._button("0 dB", "Back to the original volume",
                                      lambda: self.volume.setValue(0))
        self.btn_norm = self._button("Normalize", "Set the volume so the loudest moment of the "
                                     "trimmed part is just below full scale", self.normalize)
        self.btn_detach = self._button("Detach", "Move the video's sound to an audio track of "
                                       "its own", self.detach)
        for b in (self.btn_reset, self.btn_norm, self.btn_detach):
            row.addWidget(b)
        f.addRow(row)
        self.fade_in, self.fade_out = TimeSpin(), TimeSpin()
        for s, label, tip in (
                (self.fade_in, "Fade in", "Fades in from the start of the sound, or from the "
                 "composition in point if that's later."),
                (self.fade_out, "Fade out", "Fades out to the end of the sound, or to the "
                 "composition out point if that's earlier.")):
            s.setToolTip(tip)
            s.valueChanged.connect(self._apply)
            f.addRow(label, s)

        # audio tracks only; videos have these in the Clip box
        self.start, self.trim_in, self.trim_out = TimeSpin(), TimeSpin(), TimeSpin()
        for s, label in ((self.start, "Starts at"), (self.trim_in, "Trim in"),
                         (self.trim_out, "Trim out")):
            s.valueChanged.connect(self._apply)
            f.addRow(label, s)
        self.lbl_len = QLabel()
        self.lbl_len.setStyleSheet("color:#999")
        f.addRow("Length", self.lbl_len)
        self.loop = QCheckBox("Loop until comp end")
        self.loop.toggled.connect(self._apply)
        f.addRow("", self.loop)
        self.tools = QHBoxLayout()
        for text, tip, fn in (
                ("To playhead", "Move the start to the playhead", lambda: self.timing.emit("start")),
                ("Cut in", "Trim in at playhead", lambda: self.timing.emit("in")),
                ("Cut out", "Trim out at playhead", lambda: self.timing.emit("out")),
                ("Split", "Split at playhead (S)", self.split)):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            self.tools.addWidget(b)
        f.addRow(self.tools)
        self.hide()

    @staticmethod
    def _button(text, tip, fn) -> QPushButton:
        b = QPushButton(text)
        b.setToolTip(tip)
        b.clicked.connect(fn)
        return b

    def load(self, item: Clip | AudioClip | None):
        """Show an item; hidden for anything without sound."""
        track = isinstance(item, AudioClip)
        self.item = item if track or (item and item.has_audio) else None
        self.setVisible(self.item is not None)
        if self.item is None:
            return
        for row in (self.lbl_name, self.lbl_src, self.start, self.trim_in, self.trim_out,
                    self.lbl_len, self.loop, self.tools):
            self.form.setRowVisible(row, track)
        self.form.setRowVisible(self.play, not track)
        self.btn_detach.setVisible(not track)
        values = [(self.volume, item.volume), (self.slider, round(item.volume)),
                  (self.fade_in, item.fade_in), (self.fade_out, item.fade_out)]
        if track:
            self.lbl_name.setText(f"<b>{html.escape(item.name)}</b>")
            self.lbl_src.setText(f"Source {item.src_frames / FPS:.2f}s")
            self.lbl_len.setText(f"{item.length / FPS:.2f}s ({item.length} frames)")
            values += [(self.start, item.start), (self.trim_in, item.trim_in),
                       (self.trim_out, item.trim_out)]
        for w, v in values:
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)
        for w, on in ((self.play, not track and not item.muted), (self.loop, item.loops)):
            w.blockSignals(True)
            w.setChecked(on)
            w.blockSignals(False)
        for w in (self.volume, self.slider, self.btn_reset, self.btn_norm, self.btn_detach,
                  self.fade_in, self.fade_out):
            w.setEnabled(track or not item.muted)

    def _apply(self):
        c = self.item
        if c is None:
            return
        c.volume = round(self.volume.value(), 1)
        c.fade_in, c.fade_out = self.fade_in.value(), self.fade_out.value()
        if isinstance(c, AudioClip):
            c.start = self.start.value()
            c.set_trim(self.trim_in.value(), self.trim_out.value())
            c.loop = self.loop.isChecked()
        else:
            c.muted = not self.play.isChecked()
        self.edited.emit()
