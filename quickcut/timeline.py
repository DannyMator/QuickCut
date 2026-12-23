"""Timeline: one bar per clip (offset/trim), loop repeats, comp in/out and playhead."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QWidget

from .model import FPS

LABEL_W = 170
RULER_H = 26
ROW_H = 28
EDGE_PX = 7
SNAP_PX = 7

COL_BG = QColor(30, 30, 34)
COL_ROW = QColor(40, 40, 46)
COL_ROW_SEL = QColor(52, 58, 72)
COL_BAR = QColor(56, 130, 200)
COL_BAR_SEL = QColor(80, 160, 240)
COL_LOOP = QColor(56, 130, 200, 90)
COL_HIDDEN = QColor(90, 90, 90)
COL_PLAY = QColor(240, 70, 70)
COL_COMP = QColor(255, 190, 40)


class Timeline(QWidget):
    seek = Signal(int)
    selected = Signal(str)
    edited = Signal(bool)  # finished

    def __init__(self, parent=None):
        super().__init__(parent)
        self.project = None
        self.playhead = 0
        self.selected_id = None
        self.drag = None
        self.setMouseTracking(True)
        self.setMinimumHeight(RULER_H + ROW_H * 3 + 6)

    def set_project(self, p):
        self.project = p
        self.relayout()

    def relayout(self):
        n = len(self.project.clips) if self.project else 0
        self.setMinimumHeight(RULER_H + ROW_H * max(3, n) + 6)
        self.update()

    # ---- coordinates ----------------------------------------------------
    def rows(self):
        return list(reversed(self.project.clips))  # top layer first

    def total(self) -> int:
        p = self.project
        ends = [c.end() for c in p.clips] + [p.comp_out, FPS * 5]
        return int(max(ends) * 1.06) + FPS

    def pps(self) -> float:
        return max(1e-3, (self.width() - LABEL_W - 12) / self.total())

    def fx(self, f: float) -> float:
        return LABEL_W + f * self.pps()

    def xf(self, x: float) -> int:
        return round((x - LABEL_W) / self.pps())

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

        # ruler ticks
        pps = self.pps()
        step = 1
        while step * FPS * pps < 55:
            step = {1: 2, 2: 5, 5: 10, 10: 15, 15: 30}.get(step, step * 2)
        p.setPen(QColor(150, 150, 160))
        s = 0
        while self.fx(s * FPS) < W:
            x = self.fx(s * FPS)
            p.drawLine(int(x), RULER_H - 8, int(x), RULER_H)
            p.drawText(int(x) + 3, RULER_H - 10, f"{s}s")
            s += step
        p.drawLine(LABEL_W, RULER_H, W, RULER_H)

        # rows
        for i, c in enumerate(self.rows()):
            y = RULER_H + i * ROW_H
            sel = c.id == self.selected_id
            p.fillRect(0, y + 1, W, ROW_H - 2, COL_ROW_SEL if sel else COL_ROW)
            p.setPen(QColor(220, 220, 220) if c.visible else COL_HIDDEN)
            p.drawText(QRectF(8, y, LABEL_W - 12, ROW_H), Qt.AlignVCenter | Qt.AlignLeft,
                       p.fontMetrics().elidedText(c.name, Qt.ElideMiddle, LABEL_W - 14))
            base = COL_HIDDEN if not c.visible else COL_BAR_SEL if sel else COL_BAR
            # loop repeats
            if c.loop:
                f = c.end()
                limit = max(proj.comp_out, c.end())
                loop_col = QColor(base)
                loop_col.setAlpha(80)
                while f < limit:
                    x0, x1 = self.fx(f), self.fx(min(f + c.length, limit))
                    p.fillRect(QRectF(x0, y + 6, x1 - x0, ROW_H - 12), loop_col)
                    p.setPen(QColor(0, 0, 0, 120))
                    p.drawLine(int(x0), y + 6, int(x0), y + ROW_H - 7)
                    f += c.length
            # held-frame strips before/after playback
            if c.outside in ("hold", "hold_dim"):
                hold_col = QColor(base)
                hold_col.setAlpha(110 if c.outside == "hold" else 55)
                spans = [(0, c.start)]
                if not c.loop:
                    spans.append((c.end(), max(proj.comp_out, c.end())))
                for a, b in spans:
                    if b > a:
                        p.fillRect(QRectF(self.fx(a), y + 10, self.fx(b) - self.fx(a),
                                          ROW_H - 20), hold_col)
            # main bar
            x0, x1 = self.fx(c.start), self.fx(c.end())
            bar = QRectF(x0, y + 4, max(2, x1 - x0), ROW_H - 8)
            p.fillRect(bar, base)
            # source extent ghost (shows how much can be trimmed back in)
            p.setPen(QPen(QColor(255, 255, 255, 35), 1, Qt.DotLine))
            gx0 = self.fx(c.start - c.trim_in)
            gx1 = self.fx(c.start + (c.src_frames - c.trim_in))
            p.drawLine(int(gx0), y + ROW_H - 4, int(gx1), y + ROW_H - 4)
            # grips
            p.fillRect(QRectF(x0, y + 4, 3, ROW_H - 8), QColor(255, 255, 255, 120))
            p.fillRect(QRectF(x1 - 3, y + 4, 3, ROW_H - 8), QColor(255, 255, 255, 120))
            p.setPen(QColor(255, 255, 255))
            label = f"{c.length / FPS:.2f}s" + ("  ⟳" if c.loop else "")
            if x1 - x0 > 50:
                p.drawText(bar.adjusted(6, 0, -4, 0), Qt.AlignVCenter | Qt.AlignLeft, label)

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
            for kind, f in (("in", self.project.comp_in), ("out", self.project.comp_out)):
                if abs(x - self.fx(f)) <= 6:
                    return kind, None
            return "seek", None
        row = int((y - RULER_H) // ROW_H)
        rows = self.rows()
        if not (0 <= row < len(rows)) or x < LABEL_W:
            return ("select", rows[row]) if 0 <= row < len(rows) else (None, None)
        c = rows[row]
        x0, x1 = self.fx(c.start), self.fx(c.end())
        if abs(x - x0) <= EDGE_PX:
            return "trim_in", c
        if abs(x - x1) <= EDGE_PX:
            return "trim_out", c
        if x0 < x < x1:
            return "move", c
        return "select", c

    def _snap(self, f: int, exclude=None) -> int:
        tol = SNAP_PX / self.pps()
        targets = [0, self.playhead, self.project.comp_in, self.project.comp_out]
        for c in self.project.clips:
            if c is not exclude:
                targets += [c.start, c.end()]
        best = min(targets, key=lambda t: abs(t - f))
        return best if abs(best - f) <= tol else f

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton or not self.project:
            return
        kind, c = self._hit(e.position())
        if c is not None:
            self.selected_id = c.id
            self.selected.emit(c.id)
        if kind == "seek":
            self.seek.emit(max(0, self.xf(e.position().x())))
        if kind in ("seek", "in", "out", "move", "trim_in", "trim_out"):
            self.drag = {"kind": kind, "clip": c, "f0": self.xf(e.position().x()),
                         "start": c.start if c else 0, "tin": c.trim_in if c else 0,
                         "tout": c.trim_out if c else 0, "moved": False}
        self.update()

    def mouseMoveEvent(self, e):
        if not self.drag:
            kind, _ = self._hit(e.position())
            self.setCursor({"trim_in": Qt.SizeHorCursor, "trim_out": Qt.SizeHorCursor,
                            "in": Qt.SizeHorCursor, "out": Qt.SizeHorCursor,
                            "move": Qt.OpenHandCursor}.get(kind, Qt.ArrowCursor))
            return
        d, p = self.drag, self.project
        f = self.xf(e.position().x())
        df = f - d["f0"]
        c = d["clip"]
        free = bool(e.modifiers() & Qt.AltModifier)
        if d["kind"] == "seek":
            self.seek.emit(max(0, f))
            return
        if d["kind"] == "in":
            p.comp_in = min(max(0, f if free else self._snap(f)), p.comp_out - 1)
        elif d["kind"] == "out":
            p.comp_out = max(p.comp_in + 1, f if free else self._snap(f))
            p.comp_auto = False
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
            delta = max(delta, -d["tin"], -d["start"])          # can't go before source / 0
            delta = min(delta, d["tout"] - d["tin"] - 1)         # keep >= 1 frame
            c.trim_in = d["tin"] + delta
            c.start = d["start"] + delta
        elif d["kind"] == "trim_out":
            end0 = d["start"] + (d["tout"] - d["tin"])
            nf = end0 + df if free else self._snap(end0 + df, c)
            c.trim_out = min(max(c.trim_in + 1, d["tout"] + (nf - end0)), c.src_frames)
        d["moved"] = True
        if d["kind"] != "out" and p.comp_auto:
            p.refresh_auto()
        self.edited.emit(False)
        self.update()

    def mouseReleaseEvent(self, e):
        if self.drag and self.drag["moved"]:
            self.edited.emit(True)
        self.drag = None
