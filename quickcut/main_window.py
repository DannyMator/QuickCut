"""Main window: clip list, canvas, properties, transport, timeline, file + export."""
from __future__ import annotations

import copy
import html
import os
import subprocess
import tempfile

from PySide6 import __version__ as PYSIDE_VERSION
from PySide6.QtCore import QElapsedTimer, QProcess, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow,
    QMessageBox, QPlainTextEdit,
    QProgressDialog, QPushButton, QScrollArea, QSlider, QSpinBox, QSplitter, QToolButton,
    QVBoxLayout, QWidget,
)

from . import __version__, applog, audio, paths, selfupdate, updates
from . import export as exporter
from .applog import log
from .canvas import CanvasView
from .media import (
    AUDIO_FILTER, MEDIA_EXTS, MEDIA_FILTER, ProxyManager, ffmpeg_path, ffmpeg_version, probe,
    probe_audio,
)
from .model import (
    AFTER_MODES, BEFORE_MODES, FPS, STILL_FRAMES, MAX_TEXT_SIZE, STILL_MODES, TRANSITIONS,
    AudioClip, Clip, Project, TextStyle, fmt_time, is_audio, is_image, new_id,
)
from .menus import ContextMenus
from .sound_panel import SoundPanel
from .text import absorb_scale, fit_clip
from .text_panel import TextPanel
from .timeline import Timeline
from .widgets import ClipList, ColorButton, NameEditor, ShortcutsDialog, TimeSpin, UpdateBar

RESOURCES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources")
MAX_RECENT = 10


def app_icon() -> QIcon:
    return QIcon(os.path.join(RESOURCES, "quickcut.ico"))


PRESETS = [("1920 × 1080 (16:9)", 1920, 1080), ("1080 × 1080 (1:1)", 1080, 1080),
           ("1080 × 1350 (4:5)", 1080, 1350), ("1080 × 1920 (9:16)", 1080, 1920),
           ("1280 × 720 (16:9)", 1280, 720), ("Custom", 0, 0)]


def spin(lo=-20000, hi=20000, suffix=""):
    s = QSpinBox()
    s.setRange(lo, hi)
    s.setKeyboardTracking(False)
    s.setAccelerated(True)
    if suffix:
        s.setSuffix(suffix)
    return s


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = paths.settings()
        paths.migrate_old_settings(self.settings)
        self.setWindowIcon(app_icon())
        self.project = Project()
        self.project_path: str | None = None
        self.t = 0
        self.history: list[str] = []
        self.hist_i = -1
        self.saved_state = None
        self._loading = False

        self.proxies = ProxyManager()
        self.proxies.ready.connect(self.on_proxy_ready)
        self.proxies.failed.connect(self.on_proxy_failed)

        self.play_timer = QTimer(self)
        self.play_timer.setInterval(12)
        self.play_timer.timeout.connect(self.on_tick)
        self.clock = QElapsedTimer()
        self.play_from = 0.0

        self.waves = audio.WaveManager()
        self.player = audio.MixPlayer(self.play_pos, self)
        self.player.failed.connect(self.on_sound_failed)
        self.player.output.connect(self.on_sound_output)
        self.has_output = True         # False: the last try found no audio output

        self.commit_timer = QTimer(self)
        self.commit_timer.setSingleShot(True)
        self.commit_timer.setInterval(350)
        self.commit_timer.timeout.connect(self.commit)

        self.updater = updates.UpdateChecker(self)
        self.updater.found.connect(self.on_update_found)
        self.updater.current.connect(self.on_update_current)
        self.updater.failed.connect(self.on_update_failed)
        self.available_update: updates.Update | None = None
        self.downloader = selfupdate.Downloader(self)
        self.downloader.done.connect(self.on_update_ready)
        self.downloader.failed.connect(self.on_download_failed)
        self.install_on_close = False    # a downloaded update is installed when closing
        self.reopen = False              # ...and QuickCut is opened again afterwards
        self.session_ending = False
        QApplication.instance().commitDataRequest.connect(self.on_session_end)
        self.shortcuts_dialog: ShortcutsDialog | None = None

        self.menus = ContextMenus(self)
        self._build_ui()
        self._build_actions()
        self.setAcceptDrops(True)
        for w in self.findChildren(QLineEdit) + self.findChildren(QPlainTextEdit):   # or fields would take dropped files as text
            w.setAcceptDrops(False)
        self.set_project(Project(), None)
        self.resize(1600, 950)
        QTimer.singleShot(2000, self.prune_preview_cache)
        QTimer.singleShot(3000, self.startup_update_check)

    # =====================================================================
    # UI construction
    # =====================================================================
    def _build_ui(self):
        # --- left: clip list
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(6, 6, 0, 6)
        lv.addWidget(QLabel("<b>Clips</b>"))
        self.clip_list = ClipList()
        self.clip_list.menu.connect(self.menus.on_list)
        self.clip_list.setEditTriggers(QListWidget.NoEditTriggers)     # F2 starts it
        self.clip_list.setItemDelegate(NameEditor(self))
        self.clip_list.currentItemChanged.connect(self.on_list_selection)
        lv.addWidget(self.clip_list, 1)
        row = QHBoxLayout()
        for text, tip, fn in (("Import", "Import clips (Ctrl+I)", self.add_clips),
                              ("Add Text", "Add text at the playhead (Ctrl+T)", self.add_text)):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            row.addWidget(b)
        lv.addLayout(row)

        # --- center: canvas
        self.canvas = CanvasView(self.proxies)
        self.canvas.setFocusPolicy(Qt.ClickFocus)
        self.canvas.clipEdited.connect(self.on_canvas_edited)
        self.canvas.menu.connect(self.menus.on_canvas)
        self.canvas.scene().selectionChanged.connect(self.on_canvas_selection)

        # --- right: properties
        props = QWidget()
        pv = QVBoxLayout(props)
        pv.setContentsMargins(0, 6, 6, 6)

        comp = QGroupBox("Composition")
        cf = QFormLayout(comp)
        self.preset = QComboBox()
        for name, _, _ in PRESETS:
            self.preset.addItem(name)
        self.preset.activated.connect(self.on_preset)
        cf.addRow("Canvas", self.preset)
        self.comp_w, self.comp_h = spin(16, 8192, " px"), spin(16, 8192, " px")
        self.comp_w.valueChanged.connect(self.on_comp_size)
        self.comp_h.valueChanged.connect(self.on_comp_size)
        cf.addRow("Width", self.comp_w)
        cf.addRow("Height", self.comp_h)
        self.background = ColorButton("Background colour")
        self.background.picked.connect(self.on_background)
        cf.addRow("Background", self.background)
        self.comp_in, self.comp_out = TimeSpin(), TimeSpin()
        self.comp_in.valueChanged.connect(self.on_comp_range)
        self.comp_out.valueChanged.connect(self.on_comp_range)
        cf.addRow("In", self.comp_in)
        cf.addRow("Out", self.comp_out)
        self.comp_auto = QCheckBox("Out follows longest clip")
        self.comp_auto.toggled.connect(self.on_comp_auto)
        cf.addRow("", self.comp_auto)
        self.comp_len = QLabel()
        cf.addRow("Length", self.comp_len)
        pv.addWidget(comp)

        self.text_box = TextPanel()
        self.text_box.edited.connect(self.on_text_edited)
        self.canvas.text_panel = self.text_box
        pv.addWidget(self.text_box)
        self.clip_box = QGroupBox("Clip")
        self.clip_form = f = QFormLayout(self.clip_box)
        self.lbl_name = QLabel()
        self.lbl_name.setWordWrap(True)
        f.addRow(self.lbl_name)
        self.lbl_src = QLabel()
        self.lbl_src.setStyleSheet("color:#999")
        f.addRow(self.lbl_src)
        self.sx, self.sy, self.sw, self.sh = spin(), spin(), spin(2), spin(2)
        for s in (self.sx, self.sy, self.sw, self.sh):
            s.valueChanged.connect(self.on_transform_spin)
        f.addRow("X", self.sx)
        f.addRow("Y", self.sy)
        f.addRow("Width", self.sw)
        f.addRow("Height", self.sh)
        self.lock_aspect = QCheckBox("Lock aspect ratio")
        self.lock_aspect.setChecked(True)
        f.addRow("", self.lock_aspect)
        self.lbl_scale = QLabel()
        self.lbl_scale.setStyleSheet("color:#999")
        f.addRow("Scale", self.lbl_scale)
        brow = QHBoxLayout()
        for text, tip, fn in (("Fit", "Fit inside canvas", lambda: self.size_preset("fit")),
                              ("Fill", "Cover the whole canvas", lambda: self.size_preset("fill")),
                              ("100%", "Native size", lambda: self.size_preset("native")),
                              ("Center", "Center on canvas", lambda: self.size_preset("center"))):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            brow.addWidget(b)
        f.addRow(brow)

        self.cl, self.ct, self.cr, self.cb = (spin(0, 20000, " px") for _ in range(4))
        for s in (self.cl, self.ct, self.cr, self.cb):
            s.valueChanged.connect(self.on_crop_spin)
        f.addRow("Crop left", self.cl)
        f.addRow("Crop top", self.ct)
        f.addRow("Crop right", self.cr)
        f.addRow("Crop bottom", self.cb)
        b = QPushButton("Reset crop")
        b.clicked.connect(self.reset_crop)
        f.addRow("", b)

        self.s_start, self.s_in, self.s_out = TimeSpin(), TimeSpin(), TimeSpin()
        self.s_start.valueChanged.connect(self.on_timing_spin)
        self.s_in.valueChanged.connect(self.on_timing_spin)
        self.s_out.valueChanged.connect(self.on_timing_spin)
        f.addRow("Starts at", self.s_start)
        f.addRow("Trim in", self.s_in)
        f.addRow("Trim out", self.s_out)
        self.lbl_len = QLabel()
        self.lbl_len.setStyleSheet("color:#999")
        f.addRow("Length", self.lbl_len)
        f.addRow(QLabel("Outside playback"))
        self.cmb_before, self.cmb_after = QComboBox(), QComboBox()
        for cmb, label, tip in (
                (self.cmb_before, "   Before",
                 "What the clip shows before it starts:\nHidden: nothing.\n"
                 "Hold first frame: freeze on the trim in frame.\n"
                 "Dimmed: the same freeze with a 50% black overlay."),
                (self.cmb_after, "   After",
                 "What the clip shows after it ends:\nHidden: nothing.\n"
                 "Hold last frame: freeze on the trim out frame.\n"
                 "Dimmed: the same freeze with a 50% black overlay.\n"
                 "Loop until comp end: repeat the trimmed clip.")):
            cmb.setToolTip(tip)
            cmb.currentIndexChanged.connect(self.on_timing_spin)
            f.addRow(label, cmb)
        self.show_clip_kind(still=False)
        f.addRow(QLabel("Transitions"))
        self.cmb_tin, self.cmb_tout = QComboBox(), QComboBox()
        self.s_tin, self.s_tout = TimeSpin(), TimeSpin()
        for cmb, length, label in ((self.cmb_tin, self.s_tin, "   In"),
                                   (self.cmb_tout, self.s_tout, "   Out")):
            for value, text in TRANSITIONS.items():
                cmb.addItem(text, value)
            cmb.setToolTip(
                "How the clip appears or disappears:\n"
                "Blend: from or to whatever is below it, or the background. Overlap two clips to "
                "blend one into the other.\nBlur blend: the same, going out of focus.")
            length.setMinimum(1)
            length.setToolTip("How long the transition takes. You can also drag its line on the "
                              "timeline.")
            cmb.currentIndexChanged.connect(self.on_transition)
            length.valueChanged.connect(self.on_transition)
            row = QHBoxLayout()
            row.addWidget(cmb, 1)
            row.addWidget(length)
            f.addRow(label, row)
        trow = QHBoxLayout()
        for text, tip, fn in (("To playhead", "Move clip start to the playhead",
                               lambda: self.timing_preset("start")),
                              ("Cut in", "Trim in at playhead", lambda: self.timing_preset("in")),
                              ("Cut out", "Trim out at playhead", lambda: self.timing_preset("out")),
                              ("Split", "Split at playhead (S)", self.split_clip)):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            trow.addWidget(b)
        f.addRow(trow)
        pv.addWidget(self.clip_box)
        self.sound_box = SoundPanel()
        self.sound_box.edited.connect(self.on_sound_edited)
        self.sound_box.timing.connect(self.timing_preset)
        self.sound_box.split.connect(self.split_clip)
        self.sound_box.normalize.connect(self.normalize_sound)
        self.sound_box.detach.connect(self.detach_sound)
        pv.addWidget(self.sound_box)
        pv.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidget(props)
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(290)

        # --- bottom: transport + timeline
        bottom = QWidget()
        bv = QVBoxLayout(bottom)
        bv.setContentsMargins(6, 0, 6, 6)
        tr = QHBoxLayout()
        self.btn_play = QPushButton("▶  Play")
        self.btn_play.setFixedWidth(90)
        self.btn_play.clicked.connect(self.toggle_play)
        for text, tip, fn in (("⏮", "Go to comp in (Home)", self.go_start),
                              ("◀|", "Previous frame (←)", lambda: self.step(-1)),
                              ("|▶", "Next frame (→)", lambda: self.step(1))):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            tr.addWidget(b)
        tr.insertWidget(1, self.btn_play)
        self.lbl_time = QLabel()
        self.lbl_time.setStyleSheet("font-family: Consolas, monospace; font-size: 13px; padding-left:8px")
        tr.addWidget(self.lbl_time)
        tr.addStretch(1)
        self.lbl_status = QLabel()
        self.lbl_status.setStyleSheet("color:#aaa")
        tr.addWidget(self.lbl_status)
        self.btn_mute = QToolButton()
        self.btn_mute.setCheckable(True)
        self.level = QSlider(Qt.Horizontal)
        self.level.setRange(0, 100)
        self.level.setFixedWidth(90)
        self.level.setToolTip("Preview loudness. Doesn't change the export.")
        self.level.setValue(int(self.settings.value("preview_level", 100)))
        self.level.valueChanged.connect(self.on_level)
        self.btn_mute.toggled.connect(self.on_level)
        self.on_level()
        tr.addWidget(self.btn_mute)
        tr.addWidget(self.level)
        self.btn_export = QPushButton("Export")
        self.btn_export.setToolTip("Export MP4 (Ctrl+E)")
        self.btn_export.setFixedWidth(90)
        self.btn_export.setStyleSheet("font-weight:bold; color:#7fd0ff")
        self.btn_export.clicked.connect(self.export)
        tr.addWidget(self.btn_export)
        bv.addLayout(tr)
        self.timeline = Timeline()
        self.timeline.setFocusPolicy(Qt.ClickFocus)
        self.timeline.waves = self.waves
        self.waves.ready.connect(lambda _path: self.timeline.update())
        self.timeline.seek.connect(self.seek)
        self.timeline.selected.connect(self.select_clip)
        self.timeline.edited.connect(self.on_timeline_edited)
        self.timeline.toggled.connect(self.toggle_clip)
        self.timeline.restacked.connect(self.on_restacked)
        self.timeline.menu.connect(self.menus.on_timeline)
        self.tscroll = tscroll = QScrollArea()
        tscroll.setWidget(self.timeline)
        tscroll.setWidgetResizable(True)
        tscroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        bv.addWidget(tscroll, 1)

        hsplit = QSplitter(Qt.Horizontal)
        hsplit.addWidget(left)
        hsplit.addWidget(self.canvas)
        hsplit.addWidget(scroll)
        hsplit.setStretchFactor(1, 1)
        hsplit.setSizes([240, 1050, 310])
        vsplit = QSplitter(Qt.Vertical)
        vsplit.addWidget(hsplit)
        vsplit.addWidget(bottom)
        vsplit.setStretchFactor(0, 1)
        vsplit.setSizes([690, 260])

        self.update_bar = UpdateBar()
        self.update_bar.download.connect(self.download_update)
        self.update_bar.whats_new.connect(self.show_update_notes)
        self.update_bar.skip.connect(self.skip_update)
        self.update_bar.cancel.connect(self.cancel_download)
        self.update_bar.restart.connect(self.restart_to_update)
        self.update_bar.later.connect(self.update_later)
        self.downloader.progress.connect(self.update_bar.set_progress)
        central = QWidget()
        cv = QVBoxLayout(central)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)
        cv.addWidget(self.update_bar)
        cv.addWidget(vsplit, 1)
        self.setCentralWidget(central)

    def _build_actions(self):
        def act(text, shortcut, fn, checkable=False, tip=None):
            a = QAction(text, self)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
                a.setShortcutContext(Qt.WindowShortcut)
            a.setCheckable(checkable)
            a.triggered.connect(fn)
            a.setToolTip(f"{tip or text} ({shortcut})" if shortcut else (tip or text))
            self.addAction(a)
            return a

        a_new = act("New", "Ctrl+N", self.new_project)
        a_open = act("Open…", "Ctrl+O", lambda: self.open_project())
        a_save = act("Save", "Ctrl+S", self.save_project)
        a_save_as = act("Save As…", "Ctrl+Shift+S", self.save_project_as)
        a_undo = act("Undo", "Ctrl+Z", self.undo)
        a_redo = act("Redo", "Ctrl+Y", self.redo)
        act("Redo", "Ctrl+Shift+Z", self.redo)
        a_add = act("Import…", "Ctrl+I", self.add_clips)
        a_add_audio = act("Import Audio…", "Ctrl+Shift+I", self.add_audio)
        a_add_text = act("Add Text", "Ctrl+T", self.add_text)
        a_dup = act("Duplicate", "Ctrl+D", self.duplicate_clip)
        a_split = act("Split at Playhead", "S", self.split_clip)
        a_rename = act("Rename", "F2", self.rename_clip)
        a_remove = act("Remove Clip", "Delete", self.remove_clip)
        a_fit = act("Fit View", "F", self.fit_view)
        a_export = act("Export MP4…", "Ctrl+E", self.export)

        # menu bar
        mb = self.menuBar()
        m = mb.addMenu("&File")
        m.addActions([a_new, a_open])
        self.recent_menu = m.addMenu("Open &Recent")
        self.recent_menu.aboutToShow.connect(self.fill_recent_menu)
        m.addSeparator()
        m.addActions([a_add, a_add_audio, a_add_text])
        m.addSeparator()
        m.addActions([a_save, a_save_as])
        m.addSeparator()
        m.addAction(a_export)
        m.addSeparator()
        m.addAction("E&xit", self.close)
        m = mb.addMenu("&Edit")
        m.addActions([a_undo, a_redo])
        m.addSeparator()
        m.addActions([a_dup, a_split, a_rename, a_remove])
        m = mb.addMenu("&View")
        m.addAction(a_fit)
        m = mb.addMenu("&Tools")
        m.addAction("Clear Preview Cache…", self.clear_preview_cache)
        m.addAction("Preview Cache Limit…", self.set_cache_limit)
        m.addSeparator()
        m.addAction("Open Log Folder", lambda: applog.open_folder(paths.log_dir()))
        m = mb.addMenu("&Help")
        m.addAction(act("Keyboard && Mouse Shortcuts", "F1", self.show_shortcuts))
        m.addSeparator()
        m.addAction("Check for &Updates…", lambda: self.check_for_updates(manual=True))
        self.a_check_start = m.addAction("Check for Updates on Startup")
        self.a_check_start.setCheckable(True)
        self.a_check_start.setChecked(self.update_check_on_start())
        self.a_check_start.toggled.connect(
            lambda on: self.settings.setValue("updates/check_on_start", on))
        m.addSeparator()
        m.addAction(f"&About {paths.APP_NAME}", self.show_about)

        for key, fn in (("Space", self.toggle_play), ("Left", lambda: self.step(-1)),
                        ("Right", lambda: self.step(1)), ("Shift+Left", lambda: self.step(-10)),
                        ("Shift+Right", lambda: self.step(10)), ("Home", self.go_start),
                        ("I", self.set_in_here),
                        ("O", self.set_out_here), ("M", self.btn_mute.toggle)):
            QShortcut(QKeySequence(key), self, fn)

    # =====================================================================
    # Project / state plumbing
    # =====================================================================
    def set_project(self, project: Project, path: str | None):
        self.stop()
        self.find_sound(project)
        self.fit_texts(project)
        self.project = project
        self.project_path = path
        self.canvas.set_project(project)
        self.timeline.set_project(project)
        self.apply_proxy_counts()
        self.history = [project.dumps()]
        self.hist_i = 0
        self.saved_state = self.history[0]
        self.t = project.comp_in
        self.refresh_all()
        self.request_previews()
        self.update_status()
        self.timeline.fit()
        QTimer.singleShot(0, self.canvas.fit)

    @staticmethod
    def fit_texts(project: Project):
        """Give every text clip the size its text has on this PC."""
        for c in project.clips:
            if c.text:
                fit_clip(c)

    def request_previews(self):
        for c in self.project.clips:
            if not c.text:
                self.proxies.request(c.path)
        for c in self.project.audio:
            self.waves.request(c.path)

    @staticmethod
    def find_sound(project: Project):
        """Projects saved before audio support don't say which clips have sound."""
        for c in project.clips:
            if c.has_audio is None and not c.is_still and os.path.exists(c.path):
                try:
                    c.has_audio = probe_audio(c.path) is not None
                except Exception as e:  # noqa: BLE001
                    log.warning("Can't look for sound in %s: %s", c.path, e)

    def fit_view(self):
        """Fit whichever view the mouse is over; the canvas unless it's the timeline."""
        (self.timeline if self.timeline.underMouse() else self.canvas).fit()

    def refresh_all(self, keep_sel: str | None = None):
        sel = keep_sel or self.selected_id()
        self.canvas.project = self.project
        self.timeline.project = self.project
        self.canvas.rebuild()
        self.timeline.relayout()
        self.rebuild_list()
        self.select_clip(sel if self.project.find(sel) else None)
        self.load_comp_props()
        self.set_time(self.t)
        self.player.update(self.project)
        self.update_title()

    def selected_id(self) -> str | None:
        if not self.canvas.project:
            return None
        # the canvas can't select audio or a deactivated clip, so the timeline remembers it
        return self.canvas.selected_id() or self._hidden_selection()

    def _hidden_selection(self) -> str | None:
        c = self.project.find(self.timeline.selected_id)
        return c.id if c and (isinstance(c, AudioClip) or not c.visible) else None

    def selected(self) -> Clip | AudioClip | None:
        return self.project.find(self.selected_id())

    def selected_clip(self) -> Clip | None:
        """The selection, if it's something on the canvas."""
        c = self.selected()
        return c if isinstance(c, Clip) else None

    def commit_later(self):
        self.commit_timer.start()

    def commit(self):
        self.commit_timer.stop()
        self.absorb_text_scales()
        s = self.project.dumps()
        if self.history and self.history[self.hist_i] == s:
            return
        del self.history[self.hist_i + 1:]
        self.history.append(s)
        if len(self.history) > 200:
            self.history.pop(0)
        self.hist_i = len(self.history) - 1
        self.update_title()

    def _restore(self, s: str):
        sel = self.selected_id()
        self.project = Project.loads(s)
        self.apply_proxy_counts()
        self.refresh_all(sel)

    def undo(self):
        self.commit()
        if self.hist_i > 0:
            self.hist_i -= 1
            self._restore(self.history[self.hist_i])

    def redo(self):
        if self.hist_i < len(self.history) - 1:
            self.hist_i += 1
            self._restore(self.history[self.hist_i])

    def is_dirty(self) -> bool:
        return self.project.dumps() != self.saved_state

    def update_title(self):
        name = os.path.basename(self.project_path) if self.project_path else "Untitled"
        self.setWindowTitle(f"{'• ' if self.is_dirty() else ''}{name} — QuickCut")

    def edited(self, finished: bool):
        """Common refresh after any model edit."""
        if self.project.comp_auto:
            self.project.refresh_auto()
        self.canvas.show_frame(self.t)
        self.canvas.viewport().update()
        self.timeline.update()
        self.load_clip_props()
        self.load_comp_props()
        self.update_time_label()
        self.player.update(self.project)
        if finished:
            self.commit()
        else:
            self.update_title()

    # =====================================================================
    # Proxies
    # =====================================================================
    def apply_proxy_counts(self):
        for c in self.project.clips:
            info = self.proxies.info(c.path)
            if info and not c.is_still and info.count != c.src_frames:
                if c.trim_out >= c.src_frames or c.trim_out > info.count:
                    c.trim_out = info.count
                c.trim_in = min(c.trim_in, c.trim_out - 1)
                c.src_frames = info.count

    def on_proxy_ready(self, path: str):
        was_clean = not self.is_dirty()
        self.apply_proxy_counts()
        if self.project.comp_auto:
            self.project.refresh_auto()
        # proxy metadata isn't a user edit: fold it into the current history entry
        if self.history:
            self.history[self.hist_i] = self.project.dumps()
        if was_clean:
            self.saved_state = self.project.dumps()
        self.edited(False)
        self.update_status()

    def on_proxy_failed(self, path: str, msg: str):
        log.warning("Preview failed for %s: %s", path, msg)
        QMessageBox.warning(self, "Preview failed",
                            f"Couldn't build a preview for:\n{path}\n\n{msg}")
        self.update_status()

    def update_status(self):
        n = len(self.proxies.pending)
        self.lbl_status.setText(f"Building previews… ({n} left)" if n else "")

    # =====================================================================
    # Clip list
    # =====================================================================
    def rebuild_list(self):
        self._loading = True
        self.clip_list.clear()
        for c in self.project.clips_by_added():
            self._list_item(c)
        for c in self.project.audio:
            self._list_item(c)
        self._loading = False

    def _list_item(self, c: Clip | AudioClip):
        it = QListWidgetItem()
        it.setFlags(it.flags() | Qt.ItemIsEditable)
        it.setData(Qt.UserRole, c.id)
        self.clip_list.addItem(it)
        self._name_item(it, c)

    @staticmethod
    def _name_item(it: QListWidgetItem, c: Clip | AudioClip):
        text = getattr(c, "text", None)
        it.setText(("♪ " if isinstance(c, AudioClip) else "T  " if text else "") + c.name)
        it.setToolTip(text.text if text else c.path)

    def rename_clip(self):
        """Type a new name for the selected clip, in the list."""
        self.canvas.stop_editing()
        it = self.clip_list.currentItem()
        if it:
            self.clip_list.scrollToItem(it)
            self.clip_list.editItem(it)

    def set_clip_name(self, it: QListWidgetItem, name: str):
        c = self.project.find(it.data(Qt.UserRole))
        if not c or name == c.name:
            return
        c.rename(name)
        self._name_item(it, c)
        self.edited(True)

    def on_list_selection(self, cur, _prev):
        if self._loading or cur is None:
            return
        self.select_clip(cur.data(Qt.UserRole))

    def select_clip(self, clip_id: str | None):
        self.canvas.select(clip_id)
        self.timeline.selected_id = clip_id
        self.timeline.update()
        self._loading = True
        for i in range(self.clip_list.count()):
            if self.clip_list.item(i).data(Qt.UserRole) == clip_id:
                self.clip_list.setCurrentRow(i)
                break
        else:
            self.clip_list.setCurrentRow(-1)
        self._loading = False
        self.load_clip_props()

    def on_canvas_selection(self):
        cid = self.selected_id()
        self.timeline.selected_id = cid
        self.timeline.update()
        self._loading = True
        for i in range(self.clip_list.count()):
            if self.clip_list.item(i).data(Qt.UserRole) == cid:
                self.clip_list.setCurrentRow(i)
        self._loading = False
        self.load_clip_props()

    # =====================================================================
    # Clip operations
    # =====================================================================
    def toggle_clip(self, clip_id: str):
        """Activate/deactivate a clip without changing the selection."""
        c = self.project.find(clip_id)
        if c:
            sel = self.selected_id()
            c.visible = not c.visible
            self.timeline.selected_id = sel
            self.edited(True)
            self.select_clip(sel)

    def move_layer(self, c: Clip | AudioClip, where: str):
        """where: "top", "up", "down" or "bottom", as seen on the timeline."""
        self.project.move_layer(c, where)
        self.refresh_all(c.id)
        self.edited(True)
        self.on_restacked()

    def set_clip_field(self, c: Clip, field: str, value: str):
        setattr(c, field, value)
        self.edited(True)

    def add_clips(self):
        self.import_clips_at(0)

    def import_clips_at(self, start: int):
        start_dir = paths.last_dir(self.settings, "clip_dir", "clips")
        files, _ = QFileDialog.getOpenFileNames(self, "Import", start_dir, MEDIA_FILTER)
        if not files:
            return
        self.settings.setValue("clip_dir", os.path.dirname(files[0]))
        self.import_files(files, start)

    def add_audio(self):
        self.import_audio_at(0)

    def import_audio_at(self, start: int):
        """Import audio files, or just the sound of videos, as audio tracks."""
        start_dir = paths.last_dir(self.settings, "audio_dir", "audio")
        files, _ = QFileDialog.getOpenFileNames(self, "Import audio", start_dir, AUDIO_FILTER)
        if not files:
            return
        self.settings.setValue("audio_dir", os.path.dirname(files[0]))
        self.import_files(files, start, sound_only=True)

    def import_files(self, files: list[str], start: int = 0, skipped: list[str] = (),
                     sound_only: bool = False):
        """Add files as clips that all start at `start`, each on its own layer or audio track.
        `skipped` holds lines about files the caller already left out."""
        problems = list(skipped)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self._add_files(files, start, problems, sound_only)
        finally:
            QApplication.restoreOverrideCursor()
        if problems:
            more = len(problems) - 12
            QMessageBox.warning(self, "Some files weren't imported", "\n\n".join(
                problems[:12] + ([f"…and {more} more"] if more > 0 else [])))

    def _add_files(self, files: list[str], start: int, problems: list[str], sound_only: bool):
        W, H = self.project.width, self.project.height
        was_empty = not self.project.clips
        last = None
        for path in files:
            try:
                sound = None if is_image(path) else probe_audio(path)
                if sound_only or is_audio(path):
                    if sound is None:
                        problems.append(f"{path}\nThere's no sound in this file.")
                        continue
                    a = AudioClip(path=os.path.abspath(path), src_frames=sound, trim_out=sound,
                                  start=start)
                    self.project.audio.append(a)
                    self.waves.request(a.path)
                    last = a.id
                    continue
                m = probe(path)
            except Exception as e:  # noqa: BLE001
                log.warning("Can't read clip %s: %s", path, e)
                why = (getattr(e, "stderr", None) or "").strip()[-300:]
                problems.append(f"{path}\nCan't be read. {why}".rstrip())
                continue
            length = STILL_FRAMES if is_image(path) else m["frames"]
            k = min(1.0, W / m["w"], H / m["h"])
            w, h = round(m["w"] * k), round(m["h"] * k)
            c = Clip(path=os.path.abspath(path), src_w=m["w"], src_h=m["h"],
                     src_frames=m["frames"], x=round((W - w) / 2), y=round((H - h) / 2),
                     w=w, h=h, trim_out=length, start=start, has_audio=sound is not None,
                     after="loop" if path.lower().endswith(".gif") else "hidden")
            self.project.add_clip(c)
            self.proxies.request(c.path)
            last = c.id
        if last is None:
            return
        self.apply_proxy_counts()
        self.project.refresh_auto()
        if was_empty:
            self.timeline.fit()
        self.refresh_all(last)
        self.commit()
        self.update_status()

    # ---- files dropped from Explorer --------------------------------------
    @staticmethod
    def _dropped_paths(mime) -> list[str]:
        return [os.path.normpath(u.toLocalFile()) for u in mime.urls() if u.isLocalFile()]

    @staticmethod
    def _is_project(path: str) -> bool:
        return path.lower().endswith((paths.PROJECT_EXT, ".json")) and os.path.isfile(path)

    def _drop_frame(self, pos) -> int | None:
        """Timeline frame under a window position, or None outside the visible tracks."""
        view = self.tscroll.viewport()
        if not view.rect().contains(view.mapFrom(self, pos)):
            return None
        return self.timeline.drop_frame(self.timeline.mapFrom(self, pos))

    def dragEnterEvent(self, e):
        # a dialog may be open: don't change the project behind it
        if QApplication.activeModalWidget() is None and any(
                p.lower().endswith(MEDIA_EXTS) or self._is_project(p) or os.path.isdir(p)
                for p in self._dropped_paths(e.mimeData())):
            self._accept_copy(e)

    def dragMoveEvent(self, e):
        self.timeline.show_drop(self._drop_frame(e.position().toPoint()))
        self._accept_copy(e)

    def dragLeaveEvent(self, _):
        self.timeline.show_drop(None)

    def dropEvent(self, e):
        start = self._drop_frame(e.position().toPoint()) or 0
        self.timeline.show_drop(None)
        self._accept_copy(e)
        files = self._dropped_paths(e.mimeData())
        # Explorer waits until this returns, so do the work (and any dialogs) afterwards
        QTimer.singleShot(0, lambda: self.drop_files(files, start))

    @staticmethod
    def _accept_copy(e):
        """Accept as a copy: after a "move", Explorer would delete the original."""
        e.setDropAction(Qt.CopyAction)
        e.accept()

    def drop_files(self, dropped: list[str], start: int = 0):
        """Open a dropped project, or add dropped files and the files directly in folders."""
        self.raise_()
        self.activateWindow()
        if len(dropped) == 1 and self._is_project(dropped[0]):
            self.open_project(dropped[0])
            return
        files, skipped = [], []
        for path in dropped:
            if os.path.isdir(path):
                try:
                    inside = [os.path.join(path, n) for n in sorted(os.listdir(path), key=str.lower)
                              if n.lower().endswith(MEDIA_EXTS)]
                except OSError as err:
                    skipped.append(f"{path}\nCan't open this folder. {err.strerror or ''}".rstrip())
                    continue
                inside = [p for p in inside if os.path.isfile(p)]
                files += inside
                if not inside:
                    skipped.append(f"{path}\nNo videos, images or audio directly in this folder.")
            elif path.lower().endswith(MEDIA_EXTS):
                files.append(path)
            elif self._is_project(path):
                skipped.append(f"{path}\nTo open a project, drop it on its own.")
            else:
                skipped.append(f"{path}\nNot a supported video, image or audio file.")
        self.import_files(files, start, skipped)

    def remove_clip(self):
        c = self.selected()
        if not c:
            return
        self.project.remove_clip(c)
        self.refresh_all()
        self.select_clip(None)
        self.edited(True)

    def duplicate_clip(self):
        c = self.selected()
        if not c:
            return
        d = copy.deepcopy(c)
        d.id = new_id()
        self.project.number_copy(d)
        if isinstance(c, AudioClip):
            self.project.audio.insert(self.project.audio.index(c) + 1, d)
        else:
            d.x += 20
            d.y += 20
            self.project.add_clip(d, self.project.clips.index(c) + 1)
        self.refresh_all(d.id)
        self.edited(True)

    def split_clip(self):
        """Cut the selected clip or audio track in two at the playhead."""
        self.split_at(self.t)

    def split_at(self, t: int):
        c = self.selected()
        d = self.project.split_clip(c, t) if c else None
        if d:
            self.refresh_all(d.id)
            self.edited(True)

    # =====================================================================
    # Text
    # =====================================================================
    def add_text(self):
        """Add a text in the middle of the canvas, starting at the playhead."""
        self.add_text_at(self.t)

    def add_text_at(self, start: int):
        p = self.project
        was_empty = not p.clips
        c = Clip(path="", src_w=1, src_h=1, src_frames=1, x=p.width / 2, y=p.height / 2, w=1, h=1,
                 trim_out=STILL_FRAMES, start=start, has_audio=False,
                 text=TextStyle(size=min(MAX_TEXT_SIZE, max(12, round(p.height * 0.09)))))
        p.add_clip(c)
        fit_clip(c)
        p.refresh_auto()
        if was_empty:
            self.timeline.fit()
        self.refresh_all(c.id)
        self.commit()
        self.canvas.start_editing(c.id)

    def on_text_edited(self):
        c = self.selected_clip()
        if not c or not c.text:
            return
        fit_clip(c)
        self.canvas.items_by_id[c.id].sync()
        for i in range(self.clip_list.count()):
            it = self.clip_list.item(i)
            if it.data(Qt.UserRole) == c.id:
                self._name_item(it, c)
        self.edited(False)
        self.commit_later()

    def absorb_text_scales(self):
        """After resizing a text, give it that font size, so the Text panel shows it."""
        changed = [c for c in self.project.clips if c.text and absorb_scale(c)]
        for c in changed:
            if c.id in self.canvas.items_by_id:
                self.canvas.items_by_id[c.id].sync()
        if changed:
            self.load_clip_props()

    # =====================================================================
    # Sound
    # =====================================================================
    def on_sound_edited(self):
        self.edited(False)
        self.commit_later()

    def normalize_sound(self):
        c = self.selected()
        if not c:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            peak = audio.peak_db(c.path, c.trim_in, c.trim_out)
        except (OSError, subprocess.CalledProcessError) as e:
            log.warning("Measuring %s failed: %s", c.path, getattr(e, "stderr", None) or e)
            peak = None
        finally:
            QApplication.restoreOverrideCursor()
        if peak is None:
            QMessageBox.information(self, "Normalize", "There's nothing to hear in this part "
                                    "of the file.")
            return
        c.volume = audio.normalize_gain(peak)
        self.edited(True)

    def detach_sound(self):
        """Move the selected video's sound to an audio track, where it can be edited apart."""
        c = self.selected_clip()
        if not c or not c.has_audio:
            return
        a = AudioClip(path=c.path, src_frames=c.src_frames, trim_in=c.trim_in,
                      trim_out=c.trim_out, start=c.start, loop=c.loops, volume=c.volume,
                      fade_in=c.fade_in, fade_out=c.fade_out, label=c.label,
                      number=c.number)
        c.muted = True
        self.project.audio.append(a)
        self.waves.request(a.path)
        self.refresh_all(a.id)
        self.edited(True)

    def on_level(self, _=None):
        """Preview loudness and mute."""
        off = self.btn_mute.isChecked()
        if self.has_output:
            self.btn_mute.setText("🔇" if off else "🔊")
            self.btn_mute.setToolTip("Mute the preview (M). Doesn't change the export.")
        else:
            self.btn_mute.setText("🔇 No output")
            self.btn_mute.setToolTip(
                "No usable audio output was found, so the preview is silent. Connect speakers or "
                "headphones, then press Play again. The export still has sound.")
        self.player.set_level(0 if off else self.level.value() / 100)
        self.settings.setValue("preview_level", self.level.value())

    def on_sound_output(self, ok: bool):
        if ok != self.has_output:
            self.has_output = ok
            self.on_level()

    def on_sound_failed(self, _msg: str):
        self.lbl_status.setText("The sound preview couldn't be built (see the log)")

    # =====================================================================
    # Properties panel
    # =====================================================================
    def _set(self, widget, value):
        widget.blockSignals(True)
        widget.setValue(int(round(value)))
        widget.blockSignals(False)

    def load_comp_props(self):
        p = self.project
        self._set(self.comp_w, p.width)
        self._set(self.comp_h, p.height)
        idx = next((i for i, (_, w, h) in enumerate(PRESETS) if (w, h) == (p.width, p.height)),
                   len(PRESETS) - 1)
        self.preset.setCurrentIndex(idx)
        self.background.set_color(p.background)
        self._set(self.comp_in, p.comp_in)
        self._set(self.comp_out, p.comp_out)
        self.comp_auto.blockSignals(True)
        self.comp_auto.setChecked(p.comp_auto)
        self.comp_auto.blockSignals(False)
        self.comp_len.setText(f"{(p.comp_out - p.comp_in) / FPS:.2f}s  "
                              f"({p.comp_out - p.comp_in} frames @ {FPS} fps)")

    def show_clip_kind(self, still: bool):
        """Images have a duration instead of trim points, and no loop."""
        if self.cmb_before.property("still") == still:
            return
        self.clip_form.setRowVisible(self.s_in, not still)
        self.clip_form.labelForField(self.s_out).setText("Duration" if still else "Trim out")
        self.clip_form.setRowVisible(self.lbl_len, not still)
        for cmb, modes in ((self.cmb_before, BEFORE_MODES), (self.cmb_after, AFTER_MODES)):
            cmb.setProperty("still", still)
            cmb.blockSignals(True)
            cmb.clear()
            for value, text in (STILL_MODES if still else modes).items():
                cmb.addItem(text, value)
            cmb.blockSignals(False)

    def load_clip_props(self):
        item = self.selected()
        self.sound_box.load(item)
        self.text_box.load(item if isinstance(item, Clip) else None)
        self.clip_box.setVisible(not isinstance(item, AudioClip))
        c = self.selected_clip()
        self.clip_box.setEnabled(c is not None)
        if not c:
            self.lbl_name.setText("<i>No clip selected</i>")
            self.lbl_src.setText("")
            return
        self.lbl_name.setText(f"<b>{html.escape(c.name)}</b>")
        self.show_clip_kind(c.is_still)
        self.lbl_src.setText("Text" if c.text else f"Source {c.src_w}×{c.src_h}, "
                             + ("image" if c.is_still else f"{c.src_frames / FPS:.2f}s"))
        for w, v in ((self.sx, c.x), (self.sy, c.y), (self.sw, c.w), (self.sh, c.h),
                     (self.cl, c.crop_l), (self.ct, c.crop_t), (self.cr, c.crop_r),
                     (self.cb, c.crop_b), (self.s_start, c.start), (self.s_in, c.trim_in),
                     (self.s_out, c.trim_out)):
            self._set(w, v)
        self.lbl_scale.setText(f"{c.w / c.crop_w * 100:.1f}%")
        self.lbl_len.setText(f"{c.length / FPS:.2f}s ({c.length} frames)")
        self._set(self.s_tin, c.trans_in_len)
        self._set(self.s_tout, c.trans_out_len)
        self.s_tin.setEnabled(c.trans_in != "none")
        self.s_tout.setEnabled(c.trans_out != "none")
        for cmb, v in ((self.cmb_before, c.before), (self.cmb_after, c.after),
                       (self.cmb_tin, c.trans_in), (self.cmb_tout, c.trans_out)):
            cmb.blockSignals(True)
            cmb.setCurrentIndex(max(0, cmb.findData(v)))
            cmb.blockSignals(False)

    def on_transform_spin(self):
        c = self.selected_clip()
        if not c:
            return
        nw, nh = self.sw.value(), self.sh.value()
        if self.lock_aspect.isChecked():
            aspect = c.w / max(1, c.h)
            if nw != round(c.w):
                nh = round(nw / aspect)
            elif nh != round(c.h):
                nw = round(nh * aspect)
        c.x, c.y = self.sx.value(), self.sy.value()
        if (nw, nh) != (round(c.w), round(c.h)):       # texts have fractions; don't lose them
            c.w, c.h = max(2, nw), max(2, nh)
        self.canvas.items_by_id[c.id].sync()
        self.edited(False)
        self.commit_later()

    def set_crop(self, c: Clip, l, t, r, b):
        """Change crop keeping scale and on-canvas content position."""
        l = min(max(0, l), c.src_w - 2)
        r = min(max(0, r), c.src_w - l - 2)
        t = min(max(0, t), c.src_h - 2)
        b = min(max(0, b), c.src_h - t - 2)
        kx, ky = c.w / c.crop_w, c.h / c.crop_h
        c.x += (l - c.crop_l) * kx
        c.y += (t - c.crop_t) * ky
        c.crop_l, c.crop_t, c.crop_r, c.crop_b = l, t, r, b
        c.x, c.y = round(c.x), round(c.y)
        c.w, c.h = round(c.crop_w * kx), round(c.crop_h * ky)

    def on_crop_spin(self):
        c = self.selected_clip()
        if not c:
            return
        # texts have fractions; only take the side that was edited
        self.set_crop(c, *(s.value() if s.value() != round(v) else v for s, v in (
            (self.cl, c.crop_l), (self.ct, c.crop_t), (self.cr, c.crop_r), (self.cb, c.crop_b))))
        self.canvas.items_by_id[c.id].sync()
        self.edited(False)
        self.commit_later()

    def reset_crop(self):
        c = self.selected_clip()
        if c:
            self.set_crop(c, 0, 0, 0, 0)
            self.canvas.items_by_id[c.id].sync()
            self.edited(True)

    def size_preset(self, kind: str):
        c = self.selected_clip()
        if not c:
            return
        W, H = self.project.width, self.project.height
        if kind in ("fit", "fill"):
            f = (min if kind == "fit" else max)(W / c.crop_w, H / c.crop_h)
            c.w, c.h = round(c.crop_w * f), round(c.crop_h * f)
        elif kind == "native":
            c.w, c.h = c.crop_w, c.crop_h
        c.x, c.y = round((W - c.w) / 2), round((H - c.h) / 2)
        self.canvas.items_by_id[c.id].sync()
        self.edited(True)

    def on_timing_spin(self):
        c = self.selected_clip()
        if not c:
            return
        c.start = self.s_start.value()
        c.set_trim(0 if c.is_still else self.s_in.value(), self.s_out.value())
        c.before = self.cmb_before.currentData() or "hidden"
        c.after = self.cmb_after.currentData() or "hidden"
        self.edited(False)
        self.commit_later()

    def on_transition(self):
        c = self.selected_clip()
        if not c:
            return
        c.trans_in, c.trans_in_len = self.cmb_tin.currentData(), self.s_tin.value()
        c.trans_out, c.trans_out_len = self.cmb_tout.currentData(), self.s_tout.value()
        self.edited(False)
        self.commit_later()

    def timing_preset(self, kind: str, t: int | None = None):
        """Move or trim the selection to a frame: the playhead, unless t says otherwise."""
        t = self.t if t is None else t
        c = self.selected()
        if not c:
            return
        if kind == "start":
            c.start = t
        else:
            # source_frame_at has nothing for a deactivated clip, which can be trimmed too
            f = c.trim_in + t - c.start if c.start <= t < c.end() else c.source_frame_at(t)
            if f is None:
                return
            if kind == "in":
                c.start = t
                c.set_trim(f, c.trim_out)
            else:
                c.set_trim(c.trim_in, f + 1)
        self.edited(True)

    def on_preset(self, i: int):
        _, w, h = PRESETS[i]
        if w:
            self.project.width, self.project.height = w, h
            self.canvas.update_scene_rect()
            self.canvas.fit()
            self.edited(True)

    def on_comp_size(self):
        self.project.width, self.project.height = self.comp_w.value(), self.comp_h.value()
        self.canvas.update_scene_rect()
        self.edited(False)
        self.commit_later()

    def on_background(self):
        self.project.background = self.background.color
        self.edited(True)

    def on_comp_range(self):
        p = self.project
        p.comp_in = self.comp_in.value()
        p.comp_out = max(p.comp_in + 1, self.comp_out.value())
        p.comp_auto = False
        self.edited(False)
        self.commit_later()

    def on_comp_auto(self, on: bool):
        self.project.comp_auto = on
        self.edited(True)

    def set_in_here(self):
        self.set_comp_in(self.t)

    def set_out_here(self):
        self.set_comp_out(self.t + 1)          # the frame at the playhead is the last one

    def set_comp_in(self, t: int):
        p = self.project
        p.comp_in = min(t, p.comp_out - 1)
        self.edited(True)

    def set_comp_out(self, t: int):
        p = self.project
        p.comp_out = max(t, p.comp_in + 1)
        p.comp_auto = False
        self.edited(True)

    def on_canvas_edited(self, clip_id: str, finished: bool):
        self.edited(finished)

    def on_restacked(self):
        self.canvas.restack()
        # keep the dragged track on screen when there are more tracks than fit
        self.tscroll.ensureVisible(0, self.timeline.row_y(self.timeline.selected_id), 0, 45)

    def on_timeline_edited(self, finished: bool):
        self.edited(finished)

    # =====================================================================
    # Playback
    # =====================================================================
    def play_pos(self) -> float:
        """The playhead while playing, in frames; it wraps from comp out to comp in."""
        p = self.project
        pos = self.play_from + self.clock.elapsed() * FPS / 1000
        if pos >= p.comp_out:
            wrapped = p.comp_in + (pos - p.comp_out) % max(1, p.comp_out - p.comp_in)
            # count on from this pass, so changing the comp range later doesn't move the playhead
            self.play_from -= pos - wrapped
            pos = wrapped
        return pos

    def seek(self, t: int):
        """Move the playhead; playback carries on from there."""
        self.set_time(t)
        if self.play_timer.isActive():
            self.play_from = self.t
            self.clock.restart()
            self.player.resync()

    def set_time(self, t: int, follow: bool = False):
        """follow: scroll a zoomed-in timeline when the playhead would leave the view."""
        self.t = max(0, int(t))
        self.canvas.show_frame(self.t)
        was_visible = self.timeline.in_view(self.timeline.playhead)
        self.timeline.playhead = self.t
        if follow and was_visible:
            self.timeline.reveal(self.t)
        self.timeline.update()
        self.update_time_label()

    def update_time_label(self):
        p = self.project
        self.lbl_time.setText(f"{fmt_time(self.t)}   /   in {fmt_time(p.comp_in)}  "
                              f"out {fmt_time(p.comp_out)}")

    def toggle_play(self):
        if self.play_timer.isActive():
            self.stop()
            return
        p = self.project
        if not (p.comp_in <= self.t < p.comp_out - 1):
            self.t = p.comp_in
        self.play_from = self.t
        self.clock.start()
        self.player.play()
        self.play_timer.start()
        self.btn_play.setText("❚❚  Pause")

    def stop(self):
        self.play_timer.stop()
        self.player.stop()
        self.btn_play.setText("▶  Play")

    def on_tick(self):
        f = int(self.play_pos())
        if f != self.t:
            self.set_time(f, follow=True)

    def step(self, n: int):
        self.stop()
        self.set_time(self.t + n, follow=True)

    def go_start(self):
        self.stop()
        self.set_time(self.project.comp_in)
        self.timeline.reveal(self.t)

    # =====================================================================
    # Files
    # =====================================================================
    def maybe_save(self) -> bool:
        if not self.is_dirty() or not self.project.tracks():
            return True
        r = QMessageBox.question(self, "Unsaved changes", "Save changes to this project?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save_project()
        return r == QMessageBox.Discard

    def new_project(self):
        if self.maybe_save():
            self.set_project(Project(), None)

    def open_project(self, path: str | None = None, ask_save: bool = True) -> bool:
        """Open a .qcut (or older .json) project; asks for a file when path is None."""
        if ask_save and not self.maybe_save():
            return False
        if not path:
            path, _ = QFileDialog.getOpenFileName(
                self, "Open project", paths.last_dir(self.settings, "project_dir", "projects"),
                paths.PROJECT_FILTER)
            if not path:
                return False
        try:
            p = Project.load(path)
        except Exception as e:  # noqa: BLE001
            log.exception("Opening %s failed", path)
            QMessageBox.critical(self, "Open failed", f"{path}\n\n{e}")
            self.remove_recent(path)
            return False
        missing = [c.path for c in p.tracks()
                   if not getattr(c, "text", None) and not os.path.exists(c.path)]
        if missing:
            log.warning("Missing clips in %s: %s", path, missing)
            QMessageBox.warning(self, "Missing clips", "These files weren't found:\n\n"
                                + "\n".join(missing))
        self.settings.setValue("project_dir", os.path.dirname(path))
        self.add_recent(path)
        self.set_project(p, path)
        log.info("Opened %s", path)
        return True

    def save_project(self) -> bool:
        if not self.project_path:
            return self.save_project_as()
        self.commit()
        try:
            self.project.save(self.project_path)
        except OSError as e:
            log.exception("Saving %s failed", self.project_path)
            QMessageBox.critical(self, "Save failed", f"{self.project_path}\n\n{e}")
            return False
        self.saved_state = self.project.dumps()
        self.add_recent(self.project_path)
        self.update_title()
        return True

    def save_project_as(self) -> bool:
        start = paths.last_dir(self.settings, "project_dir", "projects")
        if self.project_path:   # older .json projects are offered as .qcut
            name = os.path.splitext(os.path.basename(self.project_path))[0]
            start = os.path.join(os.path.dirname(self.project_path), name + paths.PROJECT_EXT)
        path, _ = QFileDialog.getSaveFileName(
            self, "Save project", start, f"QuickCut project (*{paths.PROJECT_EXT})")
        if not path:
            return False
        if not path.lower().endswith(paths.PROJECT_EXT):
            path = os.path.splitext(path)[0] + paths.PROJECT_EXT
        self.settings.setValue("project_dir", os.path.dirname(path))
        self.project_path = path
        return self.save_project()

    # ---- recent files ----------------------------------------------------
    def recent_files(self) -> list[str]:
        v = self.settings.value("recent_files", [])
        if isinstance(v, str):
            v = [v]
        return [p for p in (v or []) if p]

    def add_recent(self, path: str):
        path = os.path.normpath(os.path.abspath(path))
        items = [p for p in self.recent_files() if os.path.normcase(p) != os.path.normcase(path)]
        self.settings.setValue("recent_files", [path] + items[:MAX_RECENT - 1])

    def remove_recent(self, path: str):
        n = os.path.normcase(os.path.normpath(path))
        self.settings.setValue("recent_files", [p for p in self.recent_files()
                                                if os.path.normcase(p) != n])

    def fill_recent_menu(self):
        m = self.recent_menu
        m.clear()
        items = self.recent_files()
        for i, p in enumerate(items, 1):
            a = m.addAction(f"&{i % 10}  {os.path.basename(p)}", lambda p=p: self.open_project(p))
            a.setToolTip(p)
            a.setEnabled(os.path.exists(p))
        if items:
            m.addSeparator()
            m.addAction("Clear List", lambda: self.settings.setValue("recent_files", []))
        else:
            m.addAction("(none)").setEnabled(False)

    # ---- preview cache ---------------------------------------------------
    def cache_limit_bytes(self) -> int:
        gb = float(self.settings.value("cache_limit_gb", paths.DEFAULT_CACHE_LIMIT_GB))
        return int(gb * 1024 ** 3)

    def prune_preview_cache(self):
        try:
            freed = paths.prune_cache(self.cache_limit_bytes(), self.proxies.folders_in_use()
                                      | self.waves.folders_in_use())
            if freed:
                log.info("Pruned %s of old previews", paths.fmt_bytes(freed))
        except OSError:
            log.exception("Pruning the preview cache failed")

    def clear_preview_cache(self):
        size = paths.cache_size()
        r = QMessageBox.question(
            self, "Clear preview cache",
            f"Delete all preview frames ({paths.fmt_bytes(size)})?\n\n"
            "Your clips and projects aren't touched; previews are rebuilt when needed.")
        if r != QMessageBox.Yes:
            return
        self.stop()
        freed = paths.clear_cache()
        self.proxies.forget()
        self.waves.forget()
        log.info("Cleared preview cache (%s)", paths.fmt_bytes(freed))
        self.request_previews()
        self.update_status()
        self.edited(False)

    def set_cache_limit(self):
        gb, ok = QInputDialog.getDouble(
            self, "Preview cache limit",
            f"Keep at most this much preview data (now using "
            f"{paths.fmt_bytes(paths.cache_size())}).\nOlder previews are deleted first.",
            self.cache_limit_bytes() / 1024 ** 3, 0.5, 100.0, 1)
        if ok:
            self.settings.setValue("cache_limit_gb", gb)
            self.prune_preview_cache()

    # ---- help ------------------------------------------------------------
    def show_shortcuts(self):
        if self.shortcuts_dialog is None:
            self.shortcuts_dialog = ShortcutsDialog(self)
        self.shortcuts_dialog.show()
        self.shortcuts_dialog.raise_()
        self.shortcuts_dialog.activateWindow()

    # ---- about -----------------------------------------------------------
    def show_about(self):
        box = QMessageBox(self)
        box.setWindowTitle(f"About {paths.APP_NAME}")
        box.setIconPixmap(app_icon().pixmap(64, 64))
        box.setText(f"<h3>{paths.APP_NAME} {__version__}</h3>"
                    "Compose video, GIF, image and audio clips and export an MP4.")
        box.setInformativeText(
            f"<p><b>ffmpeg</b> {ffmpeg_version()}<br><span style='color:#999'>{ffmpeg_path()}</span></p>"
            f"<p><b>PySide6 / Qt</b> {PYSIDE_VERSION}</p>"
            f"<p><b>Data folder</b><br><span style='color:#999'>{paths.data_dir()}</span></p>"
            "<p style='color:#999'>QuickCut uses FFmpeg (GPL; ffmpeg.org) and Qt for Python "
            "(LGPL; qt.io), each under its own license.</p>")
        box.addButton(QMessageBox.Ok)
        box.exec()

    # ---- updates ---------------------------------------------------------
    def update_check_on_start(self) -> bool:
        return str(self.settings.value("updates/check_on_start", True)).lower() not in ("false", "0")

    def startup_update_check(self):
        if self.update_check_on_start():
            self.check_for_updates(manual=False)

    def check_for_updates(self, manual: bool = False) -> bool:
        started = self.updater.start(manual)
        if started:
            log.info("checking for updates (%s)", "manual" if manual else "startup")
        elif manual and not self.updater.busy:
            QMessageBox.information(self, "Check for Updates", "Update checks are turned off "
                                    "(QUICKCUT_UPDATE_URL=off).")
        return started

    def on_update_found(self, up: updates.Update, manual: bool):
        log.info("update available: %s (have %s)", up.version, __version__)
        skipped = self.settings.value("updates/skip_version", "")
        if not manual and up.version == skipped:
            log.info("update %s was skipped by the user", up.version)
            return
        if self.downloader.busy:
            return
        self.available_update = up
        if not selfupdate.can_install(up):
            self.update_bar.show_update(up.version, __version__)
        elif selfupdate.is_downloaded(up):    # fetched earlier, not installed yet
            self.on_update_ready()
        else:
            self.update_bar.show_update(up.version, __version__, in_app=True)

    def on_update_current(self, latest: str, manual: bool):
        log.info("up to date (latest %s, have %s)", latest, __version__)
        if manual:
            QMessageBox.information(self, "Check for Updates",
                                    f"You have the latest version of {paths.APP_NAME} "
                                    f"({__version__}).")

    def on_update_failed(self, msg: str, manual: bool):
        log.warning("update check failed: %s", msg)
        if manual:
            QMessageBox.warning(self, "Check for Updates",
                                f"Couldn't check for updates.\n\n{msg}")

    def download_update(self):
        up = self.available_update
        if up and selfupdate.can_install(up):
            if selfupdate.is_downloaded(up):
                self.on_update_ready()
            elif not self.downloader.busy:
                log.info("downloading update %s", up.version)
                self.update_bar.show_downloading(up.version)
                self.downloader.start(up)
            return
        # Not an installed copy: the browser downloads the installer.
        QDesktopServices.openUrl(QUrl(up.url if up else updates.DOWNLOADS_PAGE))

    def cancel_download(self):
        self.downloader.cancel()
        if self.available_update:
            self.update_bar.show_update(self.available_update.version, __version__, in_app=True)

    def on_download_failed(self, msg: str):
        log.warning("update download failed: %s", msg)
        self.update_bar.show_failed(self.available_update.version)
        QMessageBox.warning(self, "Update", f"Couldn't download the update.\n\n{msg}")

    def on_update_ready(self):
        log.info("update %s is ready to install", self.available_update.version)
        self.update_bar.show_ready(self.available_update.version)

    def update_later(self):
        self.install_on_close = True
        self.update_bar.hide()

    def restart_to_update(self):
        if selfupdate.running.others():
            QMessageBox.information(self, "Update", "Another QuickCut window is open. "
                                    "Close it first, then restart to update.")
            return
        before = self.install_on_close
        self.install_on_close = self.reopen = True
        if not self.close():                  # the user cancelled at "save changes?"
            self.install_on_close, self.reopen = before, False

    def on_session_end(self, _manager):
        self.session_ending = True            # never start an install while Windows shuts down

    def install_update(self):
        """Hand over to the installer, which waits for QuickCut to exit."""
        up = self.available_update
        if self.session_ending or (not self.reopen and selfupdate.running.others()):
            log.info("update %s left for next time", up.version)
            return
        try:
            selfupdate.launch(up, self.reopen, self.project_path)
            log.info("installing update %s", up.version)
        except (OSError, RuntimeError) as e:
            log.exception("starting the update failed")
            QMessageBox.warning(self, "Update", f"Couldn't start the update.\n\n{e}\n\n"
                                f"You can download it from:\n{updates.DOWNLOADS_PAGE}")

    def show_update_notes(self):
        up = self.available_update
        if not up:
            return
        if not up.notes.strip():
            QDesktopServices.openUrl(QUrl(up.notes_url or updates.DOWNLOADS_PAGE))
            return
        box = QMessageBox(self)
        box.setWindowTitle(f"What's New in {paths.APP_NAME} {up.version}")
        box.setTextFormat(Qt.MarkdownText)
        box.setText(up.notes)
        dl = None
        if self.update_bar.btn_download.isVisible():      # not downloaded yet
            dl = box.addButton(self.update_bar.btn_download.text(), QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Close)
        box.exec()
        if dl and box.clickedButton() is dl:
            self.download_update()

    def skip_update(self):
        if self.available_update:
            self.settings.setValue("updates/skip_version", self.available_update.version)
        self.update_bar.hide()

    def closeEvent(self, e):
        if not self.maybe_save():
            e.ignore()
            return
        e.accept()
        self.stop()
        self.downloader.cancel()
        self.proxies.stop()
        self.waves.stop()
        self.player.close()
        if self.install_on_close:
            self.install_on_close = False
            self.install_update()

    # =====================================================================
    # Export
    # =====================================================================
    def export(self):
        p = self.project
        if not any(c.visible for c in p.clips):
            QMessageBox.information(self, "Nothing to export", "Add at least one visible clip.")
            return
        self.stop()
        default_name = (os.path.splitext(os.path.basename(self.project_path))[0]
                        if self.project_path else "composition") + ".mp4"
        start = os.path.join(paths.last_dir(self.settings, "export_dir", "export"), default_name)
        out, _ = QFileDialog.getSaveFileName(self, "Export MP4", start, "MP4 video (*.mp4)")
        if not out:
            return
        if not out.lower().endswith(".mp4"):
            out += ".mp4"
        self.settings.setValue("export_dir", os.path.dirname(out))

        work = tempfile.TemporaryDirectory(prefix="quickcut-export-", ignore_cleanup_errors=True)
        try:
            args, _, total = exporter.build_command(p, out, work_dir=work.name)
        except OSError as e:
            work.cleanup()
            log.exception("Export to %s failed", out)
            QMessageBox.critical(self, "Export failed", str(e))
            return
        proc = QProcess(self)
        dlg = QProgressDialog("Rendering…", "Cancel", 0, total, self)
        dlg.setWindowTitle("Export")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setValue(0)
        err: list[str] = []
        state = {"cancelled": False}

        def on_out():
            for line in bytes(proc.readAllStandardOutput()).decode(errors="ignore").splitlines():
                if line.startswith("frame="):
                    try:
                        dlg.setValue(min(total, int(line[6:])))
                    except ValueError:
                        pass

        def on_err():
            err.append(bytes(proc.readAllStandardError()).decode(errors="ignore"))

        def on_cancel():
            state["cancelled"] = True
            proc.kill()

        def on_done(code, _status):
            dlg.reset()
            work.cleanup()
            if state["cancelled"]:
                try:
                    os.remove(out)
                except OSError:
                    pass
                return
            if code != 0:
                log.error("Export to %s failed (code %s):\nargs=%s\n%s", out, code, args,
                          "".join(err)[-4000:])
                QMessageBox.critical(self, "Export failed", "".join(err)[-2500:])
                return
            log.info("Exported %s (%d frames)", out, total)
            box = QMessageBox(self)
            box.setWindowTitle("Export finished")
            box.setText(f"Saved {os.path.basename(out)}\n"
                        f"{p.width}×{p.height}, {total / FPS:.2f}s")
            open_btn = box.addButton("Show in folder", QMessageBox.AcceptRole)
            box.addButton(QMessageBox.Close)
            box.exec()
            if box.clickedButton() is open_btn:
                applog.open_folder(out, select=True)

        proc.readyReadStandardOutput.connect(on_out)
        proc.readyReadStandardError.connect(on_err)
        proc.finished.connect(on_done)
        dlg.canceled.connect(on_cancel)
        proc.start(args[0], args[1:])
