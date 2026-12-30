"""Right-click menus of the clip list, the canvas and the timeline.

Each *_menu function returns a menu that's ready to show; popup() shows it. Items act on the
clip or frame that was clicked, not on the playhead."""
from __future__ import annotations

import os

from PySide6.QtCore import QPoint
from PySide6.QtGui import QActionGroup, QGuiApplication, QTextCursor
from PySide6.QtWidgets import QMenu

from . import applog
from .model import AFTER_MODES, BEFORE_MODES, STILL_MODES, TRANSITIONS, AudioClip, Clip


class ContextMenus:
    def __init__(self, window):
        self.w = window

    def popup(self, menu: QMenu, at: QPoint):
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(at)

    # ---- where the clicks come in ----------------------------------------
    def on_list(self, at: QPoint, clip_id: str):
        c = self._pick(clip_id)
        self.popup(self.asset_menu(c) if c else self.empty_menu(), at)

    def on_canvas(self, at: QPoint, clip_id: str):
        if self.w.canvas.editing:
            self.popup(self.typing_menu(), at)
            return
        c = self._pick(clip_id)
        self.popup(self.canvas_menu(c) if c else self.empty_menu(self.w.canvas), at)

    def on_timeline(self, at: QPoint, clip_id: str, part: str, frame: int):
        """part: "name", "bar", "ruler" or "empty". frame: -1 when not over the tracks."""
        c = self._pick(clip_id)
        if c:
            menu = self.bar_menu(c, frame) if part == "bar" else self.name_menu(c)
        elif part == "ruler":
            menu = self.ruler_menu(frame)
        else:
            menu = self.empty_menu(self.w.timeline, frame if frame >= 0 else None)
        self.popup(menu, at)

    def _pick(self, clip_id: str) -> Clip | AudioClip | None:
        c = self.w.project.find(clip_id)
        if c and self.w.selected() is not c:
            self.w.select_clip(c.id)
        return c

    # ---- building blocks ---------------------------------------------------
    def _new(self) -> QMenu:
        m = QMenu(self.w)
        m.setToolTipsVisible(True)
        return m

    @staticmethod
    def _add(m: QMenu, text: str, fn, on: bool = True, tip: str = ""):
        a = m.addAction(text, lambda: fn())
        a.setEnabled(on)
        if tip:
            a.setToolTip(tip)
        return a

    def _toggle(self, m: QMenu, c):
        self._add(m, "Disable" if c.visible else "Enable", lambda: self.w.toggle_clip(c.id))

    def _edit_text(self, m: QMenu, c):
        if isinstance(c, Clip) and c.text:
            self._add(m, "Edit Text", lambda: self.w.canvas.start_editing(c.id), c.visible,
                      "" if c.visible else "Enable the text to edit it")

    def _name_and_copy(self, m: QMenu):
        self._add(m, "Rename\tF2", self.w.rename_clip)
        self._add(m, "Duplicate\tCtrl+D", self.w.duplicate_clip)

    def _show_file(self, m: QMenu, c):
        if isinstance(c, Clip) and c.text:
            return
        there = os.path.exists(c.path)
        self._add(m, "Show in File Explorer", lambda: applog.open_folder(c.path, select=True),
                  there, "" if there else f"The file is missing:\n{c.path}")

    def _delete(self, m: QMenu):
        self._add(m, "Delete\tDel", self.w.remove_clip)

    def _layers(self, m: QMenu, c, names: tuple[str, str, str, str]):
        up, down = self.w.project.can_move(c)
        for text, where, on in zip(names, ("top", "up", "down", "bottom"), (up, up, down, down)):
            self._add(m, text, lambda where=where: self.w.move_layer(c, where), on)

    def _track_layers(self, m: QMenu, c):
        self._layers(m, c, ("Move to Top", "Move Up", "Move Down", "Move to Bottom"))

    def _choices(self, parent: QMenu, title: str, c, parts):
        """A submenu with ticked choices. parts: (heading, field of the clip, {value: label})"""
        m = parent.addMenu(title)
        for heading, field, choices in parts:
            if m.actions():
                m.addSeparator()
            m.addAction(heading).setEnabled(False)
            group = QActionGroup(m)
            for value, label in choices.items():
                a = m.addAction(label, lambda f=field, v=value: self.w.set_clip_field(c, f, v))
                a.setCheckable(True)
                a.setChecked(getattr(c, field) == value)
                group.addAction(a)

    # ---- the menus -----------------------------------------------------------
    def asset_menu(self, c) -> QMenu:
        m = self._new()
        self._toggle(m, c)
        m.addSeparator()
        self._edit_text(m, c)
        self._name_and_copy(m)
        self._show_file(m, c)
        m.addSeparator()
        self._delete(m)
        return m

    def canvas_menu(self, c: Clip) -> QMenu:
        w, m = self.w, self._new()
        if c.text:
            self._edit_text(m, c)
            m.addSeparator()
        for text, kind in (("Fit", "fit"), ("Fill", "fill"), ("100%", "native"),
                           ("Center", "center")):
            self._add(m, text, lambda kind=kind: w.size_preset(kind))
        self._add(m, "Reset Crop", w.reset_crop,
                  bool(c.crop_l or c.crop_t or c.crop_r or c.crop_b))
        m.addSeparator()
        self._layers(m, c, ("Bring to Front", "Bring Forward", "Send Backward", "Send to Back"))
        m.addSeparator()
        self._toggle(m, c)
        self._name_and_copy(m)
        m.addSeparator()
        self._delete(m)
        return m

    def name_menu(self, c) -> QMenu:
        """A track's name."""
        m = self._new()
        self._toggle(m, c)
        m.addSeparator()
        self._edit_text(m, c)
        self._name_and_copy(m)
        self._show_file(m, c)
        m.addSeparator()
        self._track_layers(m, c)
        m.addSeparator()
        self._delete(m)
        return m

    def bar_menu(self, c, frame: int) -> QMenu:
        """A track's bar, clicked at a frame."""
        w, m = self.w, self._new()
        frame = min(max(frame, c.start), c.end() - 1)     # the edges round outwards
        self._toggle(m, c)
        m.addSeparator()
        self._edit_text(m, c)
        self._name_and_copy(m)
        self._show_file(m, c)
        m.addSeparator()
        self._add(m, "Split Here", lambda: w.split_at(frame), c.start < frame)
        self._add(m, "Cut In Here", lambda: w.timing_preset("in", frame), c.start < frame)
        self._add(m, "Cut Out Here", lambda: w.timing_preset("out", frame), frame < c.end() - 1)
        self._add(m, "Move to Playhead", lambda: w.timing_preset("start"), c.start != w.t)
        m.addSeparator()
        self._track_layers(m, c)
        if isinstance(c, Clip):
            m.addSeparator()
            self._choices(m, "Set Outside Playback", c, (
                ("Before", "before", STILL_MODES if c.is_still else BEFORE_MODES),
                ("After", "after", STILL_MODES if c.is_still else AFTER_MODES)))
            self._choices(m, "Set Transition", c, (("In", "trans_in", TRANSITIONS),
                                                   ("Out", "trans_out", TRANSITIONS)))
            if c.has_audio:
                self._add(m, "Detach Audio", w.detach_sound, not c.muted,
                          "The video's sound is off" if c.muted else "")
        m.addSeparator()
        self._delete(m)
        return m

    def ruler_menu(self, frame: int) -> QMenu:
        w, m = self.w, self._new()
        self._add(m, "Set Comp In Here", lambda: w.set_comp_in(frame),
                  frame < w.project.comp_out)
        self._add(m, "Set Comp Out Here", lambda: w.set_comp_out(frame),
                  frame > w.project.comp_in)
        m.addSeparator()
        self._add_items(m, w.timeline, frame)
        return m

    def empty_menu(self, view=None, frame: int | None = None) -> QMenu:
        """view: the canvas or timeline, for Fit View. frame: where new clips start."""
        m = self._new()
        self._add_items(m, view, frame)
        return m

    def _add_items(self, m: QMenu, view, frame: int | None):
        w = self.w
        if frame is None:                        # the same as from the File menu
            self._add(m, "Import…\tCtrl+I", w.add_clips)
            self._add(m, "Import Audio…\tCtrl+Shift+I", w.add_audio)
            self._add(m, "Add Text\tCtrl+T", w.add_text)
        else:
            self._add(m, "Import…", lambda: w.import_clips_at(frame))
            self._add(m, "Import Audio…", lambda: w.import_audio_at(frame))
            self._add(m, "Add Text", lambda: w.add_text_at(frame))
        if view is not None:
            m.addSeparator()
            self._add(m, "Fit View", view.fit)

    def typing_menu(self) -> QMenu:
        """While typing in a text on the canvas."""
        view, m = self.w.canvas, self._new()
        some = view.text_cursor.hasSelection()

        def add(text, fn, on):
            def run():
                if view.editing:
                    fn()
                    view._typed()
            self._add(m, text, run, on)

        add("Cut\tCtrl+X", lambda: view._copy(cut=True), some)
        add("Copy\tCtrl+C", view._copy, some)
        add("Paste\tCtrl+V", view._paste, bool(QGuiApplication.clipboard().text()))
        add("Delete\tDel", lambda: view.text_cursor.removeSelectedText(), some)
        m.addSeparator()
        add("Select All\tCtrl+A", lambda: view.text_cursor.select(QTextCursor.Document),
            not view.document().isEmpty())
        return m
