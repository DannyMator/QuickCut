"""Timeline: one track per clip (offset/trim/layer), outside playback, comp in/out, playhead.
Audio tracks (waveform, fades) come below the clips.

The visible range is `view0` (first frame) and `span` (frames across the track area). Only
zooming, panning and fit() change it, so edits never rescale the timeline."""
from __future__ import annotations

from PySide6.QtCore import QLineF, QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QContextMenuEvent, QFont, QPainter, QPen, QPolygonF
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QStyle, QStyleOptionButton, QWidget

from .audio import WAVE_PER_FRAME
from .model import FPS, HOLD_MODES, MIN_DB, AudioClip, Clip, fmt_time

LABEL_W = 170
CHECK_PX = 14          # track checkbox size
CHECK_W = 28           # clickable checkbox column, left of the clip name
RULER_H = 26
ROW_H = 28
EDGE_PX = 7
SNAP_PX = 7
DRAG_PX = 4            # mouse travel before a press on a clip becomes a drag
FADE_PX = 5            # half the size of a fade handle
TRANS_PX = 4           # how close to a transition's line the mouse grabs it
FADE_H = 11            # height of the strip at the top of a bar where fades are dragged
FIT_MARGIN = 0.02      # empty space on each side after fit(), as a share of the range
MIN_SPAN = 10          # frames, when zoomed all the way in
TICK_STEPS = [1, 2, 5, 10, 15] + [s * FPS for s in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600)]

COL_BG = QColor(30, 30, 34)
COL_ROW = QColor(40, 40, 46)
COL_ROW_SEL = QColor(52, 58, 72)
COL_BAR = QColor(56, 130, 200)
COL_BAR_SEL = QColor(80, 160, 240)
COL_AUDIO = QColor(38, 112, 88)
COL_AUDIO_SEL = QColor(48, 144, 112)
COL_WAVE = QColor(150, 235, 200)
COL_FADE = QColor(255, 255, 255, 170)
COL_GRIP = QColor(255, 255, 255, 120)
COL_TRANS = QColor(255, 255, 255, 75)       # quieter than the grips at the ends
COL_HIDDEN = QColor(90, 90, 90)
COL_CUT = QColor(66, 66, 70)      # trimmed-away part of the source
COL_PLAY = QColor(240, 70, 70)
COL_COMP = QColor(255, 190, 40)
COL_DROP = QColor(120, 230, 140)


class Timeline(QWidget):
    seek = Signal(int)
    selected = Signal(str)
    edited = Signal(bool)  # finished
    restacked = Signal()   # layer order changed (during a drag)
    toggled = Signal(str)  # clip id: activate/deactivate
    menu = Signal(QPoint, str, str, int)   # right-click: where on the screen, then _menu_target

    def __init__(self, parent=None):
        super().__init__(parent)
        self.project = None
        self.waves = None      # audio.WaveManager, set by the main window
        self._wave_cache = {}  # clip id -> (what it was drawn for, lines)
        self.playhead = 0
        self.selected_id = None
        self.drag = None
        self.drop_at = None    # frame where dragged-in files would start
        self.pan_x = None      # mouse x of the last middle-drag step
        self.view0 = 0.0
        self.span = FPS * 10.0
        self.setMouseTracking(True)
        self.setMinimumHeight(RULER_H + ROW_H * 3 + 6)

    def set_project(self, p):
        self.project = p
        self.relayout()

    def relayout(self):
        n = len(self.project.tracks()) if self.project else 0
        self._wave_cache.clear()
        self.setMinimumHeight(RULER_H + ROW_H * max(3, n) + 6)
        self.update()

    # ---- coordinates ----------------------------------------------------
    def rows(self):
        return [*reversed(self.project.clips), *self.project.audio]  # top layer first

    def row_y(self, clip_id: str) -> int:
        """Vertical centre of a clip's track."""
        i = next((i for i, c in enumerate(self.rows()) if c.id == clip_id), 0)
        return RULER_H + i * ROW_H + ROW_H // 2

    def track_w(self) -> int:
        return max(50, self.width() - LABEL_W)

    def pps(self) -> float:
        """Pixels per frame."""
        return self.track_w() / self.span

    def fx(self, f: float) -> float:
        return LABEL_W + (f - self.view0) * self.pps()

    def xf(self, x: float) -> int:
        return round(self.view0 + (x - LABEL_W) / self.pps())

    # ---- view: zoom, pan, fit -------------------------------------------
    def _set_view(self, view0: float, span: float):
        self.span = span
        self.view0 = max(view0, -FIT_MARGIN * span)
        self.update()

    def max_span(self) -> float:
        p = self.project
        return 3.0 * max([c.end() for c in p.tracks()] + [p.comp_out, FPS * 5])

    def fit(self):
        """Show exactly the composition range, plus a small margin."""
        p = self.project
        length = max(MIN_SPAN, p.comp_out - p.comp_in)
        self._set_view(p.comp_in - length * FIT_MARGIN, length * (1 + 2 * FIT_MARGIN))

    def zoom(self, factor: float, x: float):
        """Zoom in (factor > 1) or out, keeping the frame under x in place."""
        limit = max(self.max_span(), self.span)   # never jump inwards when zooming out
        span = min(max(self.span / factor, MIN_SPAN), limit)
        share = (max(x, LABEL_W) - LABEL_W) / self.track_w()
        self._set_view(self.view0 + share * (self.span - span), span)

    def pan(self, dx: float):
        """Move the content by dx pixels."""
        last = max(self.view0, self.max_span() - self.span)
        self._set_view(min(self.view0 - dx / self.pps(), last), self.span)

    def in_view(self, f: int) -> bool:
        return self.view0 <= f <= self.view0 + self.span

    def reveal(self, f: int):
        """Page the view so frame f is visible."""
        if not self.in_view(f):
            self._set_view(f - self.span * FIT_MARGIN, self.span)

    # ---- audio tracks ---------------------------------------------------
    def fade_handles(self, c) -> tuple[float, float] | None:
        """x of the fade in and fade out handles of an audio track, or None without room."""
        p = self.project
        span = c.sound_span(p.comp_in, p.comp_out) if isinstance(c, AudioClip) else None
        if not span or (span[1] - span[0]) * self.pps() < 6 * EDGE_PX:
            return None
        fade_in, fade_out = c.fades(span)
        # kept clear of the bar's ends, which trim
        gap = EDGE_PX + FADE_PX + 1
        lo, hi = self.fx(span[0]) + gap, self.fx(span[1]) - gap
        return (min(max(self.fx(span[0] + fade_in), lo), hi),
                max(min(self.fx(span[1] - fade_out), hi), lo))

    def _wave_lines(self, c, y: int) -> list[QLineF]:
        """The waveform as heard: with volume and fades, one line per pixel."""
        p = self.project
        wave = self.waves.get(c.path) if self.waves else b""
        a, b = c.start, max(c.end(), p.comp_out) if c.loops else c.end()
        span = c.sound_span(p.comp_in, p.comp_out)
        key = (len(wave), self.view0, self.span, self.width(), y, a, b, span, c.trim_in,
               c.trim_out, c.volume, c.fade_in, c.fade_out)
        old = self._wave_cache.get(c.id)
        if old and old[0] == key:
            return old[1]
        lines = []
        gain = 10 ** (c.volume / 20) / 255 if c.volume > MIN_DB else 0
        fade_in, fade_out = c.fades(span) if span else (0, 0)
        mid, half = y + ROW_H / 2, ROW_H / 2 - 5
        per_px = 1 / self.pps()
        x, end = max(LABEL_W, int(self.fx(a)) + 1), min(self.width(), self.fx(b))
        while wave and x < end:
            f = self.view0 + (x - LABEL_W) * per_px
            at = (c.trim_in + (f - a) % c.length) * WAVE_PER_FRAME
            peak = max(wave[int(at):int(at + per_px * WAVE_PER_FRAME) + 1], default=0) * gain
            if span and fade_in and f < span[0] + fade_in:
                peak *= max(0, f - span[0]) / fade_in
            if span and fade_out and f > span[1] - fade_out:
                peak *= max(0, span[1] - f) / fade_out
            h = max(0.5, min(1, peak) * half)
            lines.append(QLineF(x, mid - h, x, mid + h))
            x += 1
        self._wave_cache[c.id] = key, lines
        return lines

    def _paint_sound(self, p, c, y: int):
        """Waveform and fades, over the bar of an audio track."""
        wave = QColor(COL_WAVE)
        wave.setAlpha(170 if c.visible else 60)
        p.setPen(wave)
        p.drawLines(self._wave_lines(c, y))
        handles = self.fade_handles(c)
        if not handles:
            return
        span = c.sound_span(self.project.comp_in, self.project.comp_out)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        top, bottom = y + 4, y + ROW_H - 4
        for x, edge, n in zip(handles, span, c.fades(span)):
            if n:
                p.setPen(QPen(COL_FADE, 1))
                inner = self.fx(edge + n if edge == span[0] else edge - n)
                p.drawLine(QPointF(self.fx(edge), bottom), QPointF(inner, top))
            if n or c.id == self.selected_id:
                p.setPen(Qt.NoPen)
                p.setBrush(COL_FADE)
                p.drawEllipse(QPointF(x, top + 3), FADE_PX - 1.5, FADE_PX - 1.5)
        p.restore()

    # ---- transitions ----------------------------------------------------
    def transition_bars(self, c) -> dict[str, float]:
        """x of the line that ends each transition of a clip ("trans_in", "trans_out")."""
        shown = (c.transitions(self.project.comp_in, self.project.comp_out)
                 if isinstance(c, Clip) else None)
        if not shown or (shown[1] - shown[0]) * self.pps() < 6 * EDGE_PX:
            return {}
        a, b, n_in, n_out = shown
        # kept clear of the bar's ends, which trim
        gap = EDGE_PX + TRANS_PX
        lo, hi = self.fx(a) + gap, self.fx(b) - gap
        bars = {}
        if n_in:
            bars["trans_in"] = min(max(self.fx(a + n_in), lo), hi)
        if n_out:
            bars["trans_out"] = max(min(self.fx(b - n_out), hi), lo)
        return bars

    def _paint_transitions(self, p, c, y: int):
        """Dark wedges where a clip appears and disappears, and the lines that drag them."""
        shown = c.transitions(self.project.comp_in, self.project.comp_out)
        if not shown:
            return
        a, b, n_in, n_out = shown
        top, bottom = y + 4, y + ROW_H - 4
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255, 130), 1))
        p.setBrush(QColor(0, 0, 0, 130))
        for edge, inner, n in ((a, a + n_in, n_in), (b, b - n_out, n_out)):
            if n:
                x = self.fx(edge)
                p.drawPolygon(QPolygonF([QPointF(x, top), QPointF(self.fx(inner), top),
                                         QPointF(x, bottom)]))
        p.restore()
        for x in self.transition_bars(c).values():
            p.fillRect(QRectF(x - 1, top, 2, bottom - top), COL_TRANS)

    # ---- painting -------------------------------------------------------
    def paintEvent(self, _):
        if not self.project:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, False)
        p.fillRect(self.rect(), COL_BG)
        W, H = self.width(), self.height()
        proj = self.project
        font = QFont(self.font())
        font.setPointSizeF(8.5)
        p.setFont(font)

        # rows and names; everything after this is clipped to the track area
        for i, c in enumerate(self.rows()):
            y = RULER_H + i * ROW_H
            sel = c.id == self.selected_id
            p.fillRect(0, y + 1, W, ROW_H - 2, COL_ROW_SEL if sel else COL_ROW)
            p.setPen(QColor(220, 220, 220) if c.visible else COL_HIDDEN)
            name_w = LABEL_W - CHECK_W - 6
            name = f"♪ {c.name}" if isinstance(c, AudioClip) else c.name
            if not isinstance(c, AudioClip) and c.text:
                name = f"T  {c.name}"
            p.drawText(QRectF(CHECK_W, y, name_w, ROW_H), Qt.AlignVCenter | Qt.AlignLeft,
                       p.fontMetrics().elidedText(name, Qt.ElideMiddle, name_w))
            opt = QStyleOptionButton()
            opt.initFrom(self)
            opt.rect = QRect(8, y + (ROW_H - CHECK_PX) // 2, CHECK_PX, CHECK_PX)
            opt.state = QStyle.State_Enabled | (QStyle.State_On if c.visible else QStyle.State_Off)
            self.style().drawPrimitive(QStyle.PE_IndicatorCheckBox, opt, p, self)
        p.setClipRect(LABEL_W, 0, W - LABEL_W, H)

        # ruler ticks
        pps = self.pps()
        step = next((s for s in TICK_STEPS if s * pps >= 65), None)
        if step is None:
            step = TICK_STEPS[-1]
            while step * pps < 65:
                step *= 2
        p.setPen(QColor(150, 150, 160))
        f = max(0, int(self.view0 // step) * step)
        while self.fx(f) < W:
            x = int(self.fx(f))
            p.drawLine(x, RULER_H - 8, x, RULER_H)
            p.drawText(x + 3, RULER_H - 10, f"{f // FPS}s" if step >= FPS else fmt_time(f))
            f += step
        p.drawLine(LABEL_W, RULER_H, W, RULER_H)

        # clips
        for i, c in enumerate(self.rows()):
            y = RULER_H + i * ROW_H
            sel = c.id == self.selected_id
            audio = isinstance(c, AudioClip)
            normal, chosen = (COL_AUDIO, COL_AUDIO_SEL) if audio else (COL_BAR, COL_BAR_SEL)
            base = COL_HIDDEN if not c.visible else chosen if sel else normal
            x0, x1 = self.fx(c.start), self.fx(c.end())
            # full source length behind a cut clip
            if c.is_cut:
                gx0 = self.fx(max(0, c.start - c.trim_in))
                gx1 = self.fx(c.start - c.trim_in + c.src_frames)
                p.fillRect(QRectF(gx0, y + 4, gx1 - gx0, ROW_H - 8), COL_CUT)
            # loop repeats
            if c.loops:
                loop_col = QColor(base)
                loop_col.setAlpha(80)
                f = c.end() + max(0, int(self.view0 - c.end()) // c.length) * c.length
                limit = min(proj.comp_out, self.view0 + self.span)
                while f < limit:
                    a, b = self.fx(f), self.fx(min(f + c.length, proj.comp_out))
                    p.fillRect(QRectF(a, y + 6, b - a, ROW_H - 12), loop_col)
                    p.setPen(QColor(0, 0, 0, 120))
                    p.drawLine(int(a), y + 6, int(a), y + ROW_H - 7)
                    f += c.length
            # held-frame strips before/after playback
            for mode, a, b in () if audio else ((c.before, 0, c.start),
                                                (c.after, c.end(), proj.comp_out)):
                if mode in HOLD_MODES and b > a:
                    hold_col = QColor(base)
                    hold_col.setAlpha(170 if mode == "hold" else 85)
                    p.fillRect(QRectF(self.fx(a), y + 10, self.fx(b) - self.fx(a),
                                      ROW_H - 20), hold_col)
            # main bar
            bar = QRectF(x0, y + 4, max(2, x1 - x0), ROW_H - 8)
            p.fillRect(bar, base)
            if audio:
                self._paint_sound(p, c, y)
            else:
                self._paint_transitions(p, c, y)
            # grips
            p.fillRect(QRectF(x0, y + 4, 3, ROW_H - 8), COL_GRIP)
            p.fillRect(QRectF(x1 - 3, y + 4, 3, ROW_H - 8), COL_GRIP)
            p.setPen(QColor(255, 255, 255))
            label = f"{c.length / FPS:.2f}s" + ("  ⟳" if c.loops else "")
            if not audio and c.has_sound:
                label += "  ♪"
            if audio and c.volume:
                label += f"  {c.volume:+.1f} dB" if c.volume > MIN_DB else "  silent"
            if x1 - x0 > 50:
                # keep the label on screen while the bar's start is scrolled off
                p.drawText(bar.adjusted(max(0, LABEL_W - x0) + 6, 0, -4, 0),
                           Qt.AlignVCenter | Qt.AlignLeft, label)

        # comp range shading + markers
        top = RULER_H
        shade = QColor(0, 0, 0, 120)
        xi, xo = self.fx(proj.comp_in), self.fx(proj.comp_out)
        p.fillRect(QRectF(LABEL_W, top, max(0, xi - LABEL_W), H - top), shade)
        p.fillRect(QRectF(xo, top, max(0, W - xo), H - top), shade)
        p.fillRect(QRectF(xi, RULER_H - 4, xo - xi, 4), COL_COMP)
        p.setPen(QPen(COL_COMP, 1))
        p.setBrush(COL_COMP)
        for x, d in ((xi, 1), (xo, -1)):
            p.drawLine(int(x), top, int(x), H)
            p.drawPolygon(QPolygonF([QPointF(x, 2), QPointF(x, 14), QPointF(x + 8 * d, 2)]))

        # where dragged-in files would start
        if self.drop_at is not None:
            x = self.fx(self.drop_at)
            p.setPen(QPen(COL_DROP, 2))
            p.drawLine(QPointF(x, 0), QPointF(x, H))
            text = fmt_time(self.drop_at)
            tag = QRectF(x, 2, p.fontMetrics().horizontalAdvance(text) + 12, RULER_H - 6)
            p.fillRect(tag, COL_DROP)
            p.setPen(QColor(20, 20, 20))
            p.drawText(tag, Qt.AlignCenter, text)

        # playhead
        x = self.fx(self.playhead)
        p.setPen(QPen(COL_PLAY, 1.5))
        p.drawLine(QPointF(x, 0), QPointF(x, H))
        p.setBrush(COL_PLAY)
        p.drawPolygon(QPolygonF([QPointF(x - 5, RULER_H - 10), QPointF(x + 5, RULER_H - 10),
                                 QPointF(x, RULER_H - 3)]))
        p.end()

    # ---- interaction ----------------------------------------------------
    def _hit(self, pos):
        x, y = pos.x(), pos.y()
        if y < RULER_H:
            if x < LABEL_W - 6:
                return None, None
            for kind, f in (("in", self.project.comp_in), ("out", self.project.comp_out)):
                if abs(x - self.fx(f)) <= 6:
                    return kind, None
            return "seek", None
        row = int((y - RULER_H) // ROW_H)
        rows = self.rows()
        if not 0 <= row < len(rows):
            return None, None
        if x < CHECK_W:
            return "check", rows[row]
        if x < LABEL_W:
            return "layer", rows[row]
        c = rows[row]
        x0, x1 = self.fx(c.start), self.fx(c.end())
        handles = self.fade_handles(c)
        if handles and (y - RULER_H) % ROW_H <= 4 + FADE_H:
            # the nearer one, so both can be reached when they meet
            d, kind = min((abs(x - hx), k) for hx, k in zip(handles, ("fade_in", "fade_out")))
            if d <= FADE_PX + 1:
                return kind, c
        bars = self.transition_bars(c)
        if bars:
            d, kind = min((abs(x - bx), k) for k, bx in bars.items())
            if d <= TRANS_PX and d < min(abs(x - x0), abs(x - x1)):
                return kind, c
        if abs(x - x0) <= EDGE_PX:
            return "trim_in", c
        if abs(x - x1) <= EDGE_PX:
            return "trim_out", c
        if x0 < x < x1:
            return "move", c
        return "select", c

    def _menu_target(self, pos) -> tuple[str, str, int]:
        """(clip id, part, frame) to show a menu for. The part is "name", "bar", "ruler" or
        "empty"; the frame is snapped in empty space, and -1 when not over the tracks."""
        x, y = pos.x(), pos.y()
        row, rows = int((y - RULER_H) // ROW_H), self.rows()
        c = rows[row] if 0 <= row < len(rows) else None
        if x < LABEL_W:
            return (c.id, "name", -1) if c else ("", "empty", -1)
        if y < RULER_H:
            return "", "ruler", max(0, self.xf(x))
        if c:
            x0 = self.fx(c.start)
            if x0 <= x <= max(x0 + 2, self.fx(c.end())):
                return c.id, "bar", self.xf(x)
        f = self.drop_frame(pos)
        return "", "empty", -1 if f is None else f

    def contextMenuEvent(self, e):
        e.accept()
        if not self.project or self.drag or self.pan_x is not None:
            return
        if e.reason() == QContextMenuEvent.Keyboard:
            c = self.project.find(self.selected_id)
            at = QPoint(LABEL_W // 2, self.row_y(c.id) if c else RULER_H)
            target = (c.id, "name", -1) if c else ("", "empty", -1)
        else:
            at, target = e.pos(), self._menu_target(e.pos())
        self.menu.emit(self.mapToGlobal(at), *target)

    def _snap(self, f: int, exclude=None) -> int:
        tol = SNAP_PX / self.pps()
        targets = [0, self.playhead, self.project.comp_in, self.project.comp_out]
        for c in self.project.tracks():
            if c is not exclude:
                targets += [c.start, c.end()]
        best = min(targets, key=lambda t: abs(t - f))
        return best if abs(best - f) <= tol else f

    # ---- files dragged in from outside (the main window handles the drop) ----
    def drop_frame(self, pos) -> int | None:
        """Frame where files dropped at pos start, or None when not over the tracks."""
        if not LABEL_W <= pos.x() < self.width():
            return None
        return max(0, self._snap(self.xf(pos.x())))

    def show_drop(self, f: int | None):
        if f != self.drop_at:
            self.drop_at = f
            self.update()

    def wheelEvent(self, e):
        d = e.angleDelta()
        mods = e.modifiers()
        if not self.project or (e.position().x() < LABEL_W
                                and not mods & (Qt.ControlModifier | Qt.ShiftModifier)):
            e.ignore()   # over the names: let the scroll area scroll the tracks
            return
        if mods & Qt.ShiftModifier or abs(d.x()) > abs(d.y()):
            self.pan((d.x() or d.y()) / 120 * 60)
        elif d.y():
            self.zoom(1.15 ** (d.y() / 120), e.position().x())
        e.accept()

    def _drag_layer(self, c, y: float):
        """Give clip c the track under the mouse. Audio stays below the clips."""
        row = int((y - RULER_H) // ROW_H)
        clips = self.project.clips
        if isinstance(c, AudioClip):
            row, clips = row - len(clips), self.project.audio
            i = min(max(0, row), len(clips) - 1)
        else:
            row = min(max(0, row), len(clips) - 1)
            i = len(clips) - 1 - row          # rows show the top layer first
        if clips.index(c) != i:
            clips.remove(c)
            clips.insert(i, c)
            self.restacked.emit()
            return True
        return False

    def mousePressEvent(self, e):
        if e.button() == Qt.MiddleButton and self.project:
            self.pan_x = e.position().x()
            self.setCursor(Qt.ClosedHandCursor)
            return
        if e.button() != Qt.LeftButton or not self.project:
            return
        kind, c = self._hit(e.position())
        if kind == "check":
            self.toggled.emit(c.id)
            return
        if c is not None:
            self.selected_id = c.id
            self.selected.emit(c.id)
        if kind == "seek":
            self.seek.emit(max(0, self.xf(e.position().x())))
        if kind in ("seek", "in", "out", "move", "layer", "trim_in", "trim_out", "fade_in",
                    "fade_out", "trans_in", "trans_out"):
            span = c.sound_span(self.project.comp_in, self.project.comp_out) if c else None
            self.drag = {"kind": kind, "clip": c, "pos": e.position(),
                         "started": c is None, "f0": self.xf(e.position().x()),
                         "start": c.start if c else 0, "tin": c.trim_in if c else 0,
                         "tout": c.trim_out if c else 0, "moved": False,
                         "shown": c.transitions(self.project.comp_in, self.project.comp_out)
                         if kind.startswith("trans") else None,
                         "span": span, "fades": c.fades(span) if span else (0, 0)}
        self.update()

    def mouseMoveEvent(self, e):
        if self.pan_x is not None:
            self.pan(e.position().x() - self.pan_x)
            self.pan_x = e.position().x()
            return
        if not self.drag:
            kind, _ = self._hit(e.position())
            self.setCursor({"trim_in": Qt.SizeHorCursor, "trim_out": Qt.SizeHorCursor,
                            "in": Qt.SizeHorCursor, "out": Qt.SizeHorCursor,
                            "trans_in": Qt.SizeHorCursor, "trans_out": Qt.SizeHorCursor,
                            "fade_in": Qt.PointingHandCursor,
                            "fade_out": Qt.PointingHandCursor,
                            "move": Qt.OpenHandCursor,
                            "layer": Qt.OpenHandCursor}.get(kind, Qt.ArrowCursor))
            return
        d, p = self.drag, self.project
        f = self.xf(e.position().x())
        df = f - d["f0"]
        c = d["clip"]
        if not d["started"]:
            by = e.position() - d["pos"]
            if max(abs(by.x()), abs(by.y())) < DRAG_PX:
                return
            d["started"] = True
            # a bar drag is either timing or layering, decided by its first direction
            if abs(by.y()) > abs(by.x()) and not d["kind"].startswith(
                    ("fade", "trans")):
                d["kind"] = "layer"
            if d["kind"] == "layer":
                self.setCursor(Qt.SizeVerCursor)
        free = bool(e.modifiers() & Qt.AltModifier)
        if d["kind"] == "seek":
            self.seek.emit(max(0, f))
            return
        if d["kind"] == "layer":
            if self._drag_layer(c, e.position().y()):
                d["moved"] = True
                self.edited.emit(False)
                self.update()
            return
        if d["kind"] == "in":
            p.comp_in = min(max(0, f if free else self._snap(f)), p.comp_out - 1)
        elif d["kind"] == "out":
            p.comp_out = max(p.comp_in + 1, f if free else self._snap(f))
            p.comp_auto = False
        elif d["kind"] == "fade_in":
            room = d["span"][1] - d["span"][0] - d["fades"][1]
            c.fade_in = min(max(0, d["fades"][0] + df), room)
        elif d["kind"] == "fade_out":
            room = d["span"][1] - d["span"][0] - d["fades"][0]
            c.fade_out = min(max(0, d["fades"][1] - df), room)
        elif d["kind"] == "trans_in":
            a, b, n_in, n_out = d["shown"]
            end = a + n_in + df
            c.trans_in_len = max(1, min((end if free else self._snap(end, c)) - a,
                                        b - a - 1 - n_out))
        elif d["kind"] == "trans_out":
            a, b, n_in, n_out = d["shown"]
            begin = b - n_out + df
            c.trans_out_len = max(1, min(b - (begin if free else self._snap(begin, c)),
                                         b - a - 1 - n_in))
        elif d["kind"] == "move":
            s = d["start"] + df
            if not free:
                s2 = self._snap(s, c)
                if s2 == s:  # try snapping the end instead
                    s = self._snap(s + c.length, c) - c.length
                else:
                    s = s2
            c.start = max(0, s)
        elif d["kind"] == "trim_in":
            nf = d["start"] + df if free else self._snap(d["start"] + df, c)
            delta = nf - d["start"]
            delta = max(delta, -d["start"])                      # can't go before 0
            if not c.is_still:
                delta = max(delta, -d["tin"])                    # or before the source
            delta = min(delta, d["tout"] - d["tin"] - 1)         # keep >= 1 frame
            c.set_trim(d["tin"] + delta, d["tout"])
            c.start = d["start"] + delta
        elif d["kind"] == "trim_out":
            end0 = d["start"] + (d["tout"] - d["tin"])
            nf = end0 + df if free else self._snap(end0 + df, c)
            c.set_trim(c.trim_in, d["tout"] + (nf - end0))
        d["moved"] = True
        if d["kind"] != "out" and p.comp_auto:
            p.refresh_auto()
        self.edited.emit(False)
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MiddleButton:
            self.pan_x = None
            self.unsetCursor()
            return
        if e.button() != Qt.LeftButton:
            return
        if self.drag and self.drag["moved"]:
            self.edited.emit(True)
        self.drag = None
