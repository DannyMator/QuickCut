"""Composition preview: a QGraphicsView where clips can be moved, resized and cropped."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QGraphicsItem, QGraphicsScene, QGraphicsView

from .model import DIM_FACTOR, Clip

HANDLE_PX = 9      # handle size in screen pixels
SNAP_PX = 8        # snap distance in screen pixels
MIN_SIZE = 8       # canvas pixels

# handle ids: corners and edges as (dx, dy) in {-1,0,1}
CORNERS = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
EDGES = [(0, -1), (1, 0), (0, 1), (-1, 0)]

COL_RESIZE = QColor("#38a8ff")   # corners: resize
COL_CROP = QColor("#ffb020")     # edges: mask / crop; with Ctrl: pan / scale inside mask


class ClipItem(QGraphicsItem):
    def __init__(self, clip: Clip, view: "CanvasView"):
        super().__init__()
        self.clip = clip
        self.view = view
        self.image = None          # QImage of current proxy frame
        self.active = False        # clip shows at the playhead (playing or held)
        self.dim = False           # held frame shown dimmed
        self.transition = ("none", 1.0)   # kind, how far it has appeared
        self._dim_cache = None     # (image cache key and darkness, darkened QImage)
        self._blur_cache = None    # (image cache key and strength, blurred QImage)
        self.drag = None
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setAcceptHoverEvents(True)
        self.sync()

    # ---- geometry -------------------------------------------------------
    def sync(self):
        self.prepareGeometryChange()
        self.setPos(self.clip.x, self.clip.y)
        self.update()

    def rect(self) -> QRectF:
        return QRectF(0, 0, self.clip.w, self.clip.h)

    def _hs(self) -> float:
        """Handle size in item coordinates."""
        return HANDLE_PX / max(self.view.transform().m11(), 1e-6)

    def _full_rect(self) -> QRectF:
        """The whole (uncropped) source in item coordinates."""
        c = self.clip
        kx, ky = c.w / c.crop_w, c.h / c.crop_h
        return QRectF(-c.crop_l * kx, -c.crop_t * ky, c.src_w * kx, c.src_h * ky)

    def _masking(self) -> bool:
        return bool(self.drag) and self.drag["mode"] in ("crop", "pan", "scale_in")

    def boundingRect(self) -> QRectF:
        m = self._hs()
        r = self.rect().adjusted(-m, -m, m, m)
        return r.united(self._full_rect()) if self._masking() else r

    def shape(self):
        p = QPainterPath()
        if self.isSelected():
            p.addRect(self.boundingRect())
        elif self.active:
            p.addRect(self.rect())
        return p  # inactive, unselected clips are invisible and not clickable

    def _handles(self):
        r = self.rect()
        for dx, dy in CORNERS + EDGES:
            x = r.left() if dx < 0 else r.right() if dx > 0 else r.center().x()
            y = r.top() if dy < 0 else r.bottom() if dy > 0 else r.center().y()
            yield (dx, dy), QPointF(x, y)

    def _handle_at(self, pos: QPointF):
        if not self.isSelected():
            return None
        hs = self._hs()
        for hid, pt in self._handles():
            if abs(pos.x() - pt.x()) <= hs and abs(pos.y() - pt.y()) <= hs:
                return hid
        return None

    # ---- painting -------------------------------------------------------
    def _dimmed(self, dark: float = DIM_FACTOR) -> QImage:
        """The current frame, darkened where it isn't transparent."""
        key = self.image.cacheKey(), dark
        if self._dim_cache is None or self._dim_cache[0] != key:
            img = self.image.copy()
            if img.hasAlphaChannel():
                img = img.convertToFormat(QImage.Format_ARGB32_Premultiplied)
            p = QPainter(img)
            p.setCompositionMode(QPainter.CompositionMode_SourceAtop)
            p.fillRect(img.rect(), QColor(0, 0, 0, round(255 * dark)))
            p.end()
            self._dim_cache = key, img
        return self._dim_cache[1]

    def _blurred(self, img: QImage, amount: float) -> QImage:
        """img with about the export's blur: scaled down, then smoothly back up."""
        k = 2 * self.clip.blur * amount * img.width() * self.clip.crop_w \
            / self.clip.src_w / max(1, self.clip.w)
        if k <= 1:
            return img
        key = img.cacheKey(), k
        if self._blur_cache is None or self._blur_cache[0] != key:
            how = Qt.IgnoreAspectRatio, Qt.SmoothTransformation
            small = img.scaled(max(1, round(img.width() / k)), max(1, round(img.height() / k)), *how)
            self._blur_cache = key, small.scaled(img.size(), *how)
        return self._blur_cache[1]

    def _shown(self) -> tuple[QImage, float]:
        """The current frame as it plays (dimmed, in transition) and its opacity."""
        kind, amount = self.transition
        light = (1 - DIM_FACTOR if self.dim else 1) * (amount if kind == "dip" else 1)
        img = self._dimmed(1 - light) if light < 1 else self.image
        if kind == "blur":
            img = self._blurred(img, 1 - amount)
        return img, amount if kind in ("blend", "blur") else 1.0

    def paint(self, painter: QPainter, option, widget=None):
        r = self.rect()
        sel = self.isSelected()
        if not self.active and not sel:
            return
        if self.image is not None:
            info = self.view.proxies.info(self.clip.path)
            sx = info.w / self.clip.src_w if info else 1
            sy = info.h / self.clip.src_h if info else 1
            src = QRectF(self.clip.crop_l * sx, self.clip.crop_t * sy,
                         self.clip.crop_w * sx, self.clip.crop_h * sy)
            painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
            if sel and self._masking():  # ghost of what's outside the mask
                painter.setOpacity(0.25)
                painter.drawImage(self._full_rect(), self.image)
            img, opacity = self._shown() if self.active else (self.image, 0.35)
            painter.setOpacity(opacity)
            painter.drawImage(r, img, src)
            painter.setOpacity(1.0)
        else:
            painter.fillRect(r, QColor(60, 60, 70))
            painter.setPen(QColor(200, 200, 200))
            painter.drawText(r, Qt.AlignCenter, f"{self.clip.name}\n(building preview…)")
        if sel:
            scale = self.view.transform().m11()
            pen = QPen(COL_CROP if self._masking() else COL_RESIZE, 1.5 / scale)
            if not self.active:
                pen.setStyle(Qt.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(r)
            hs = self._hs() * 0.5
            painter.setPen(QPen(QColor("black"), 1 / scale))
            # corners turn orange while Ctrl is held: they scale the image inside the mask
            inner = self._masking() if self.drag else self.view.ctrl_held
            for (dx, dy), pt in self._handles():
                is_edge = dx == 0 or dy == 0
                painter.setBrush(QBrush(COL_CROP if is_edge or inner else COL_RESIZE))
                if is_edge:  # edge (mask) handles are bars along the edge
                    hw, hh = (hs * 2, hs * 0.75) if dx == 0 else (hs * 0.75, hs * 2)
                else:
                    hw = hh = hs
                painter.drawRect(QRectF(pt.x() - hw, pt.y() - hh, hw * 2, hh * 2))

    # ---- interaction ----------------------------------------------------
    def hoverMoveEvent(self, e):
        hid = self._handle_at(e.pos())
        if hid is None:
            if not self.isSelected():
                self.setCursor(Qt.ArrowCursor)
            elif e.modifiers() & Qt.ControlModifier:
                self.setCursor(Qt.OpenHandCursor)
            else:
                self.setCursor(Qt.SizeAllCursor)
        else:
            dx, dy = hid
            if dx == 0:
                self.setCursor(Qt.SizeVerCursor)
            elif dy == 0:
                self.setCursor(Qt.SizeHorCursor)
            elif dx == dy:
                self.setCursor(Qt.SizeFDiagCursor)
            else:
                self.setCursor(Qt.SizeBDiagCursor)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return super().mousePressEvent(e)
        hid = self._handle_at(e.pos())
        if not self.isSelected():
            self.scene().clearSelection()
            self.setSelected(True)
        c = self.clip
        if hid is None:
            mode = "pan" if e.modifiers() & Qt.ControlModifier else "move"
        elif 0 in hid:
            mode = "crop"
        else:
            mode = "scale_in" if e.modifiers() & Qt.ControlModifier else "resize"
        if mode == "pan":
            self.setCursor(Qt.ClosedHandCursor)
        self.prepareGeometryChange()  # bounding rect grows to show the ghost while masking
        self.drag = {
            "hid": hid, "mode": mode, "press": e.scenePos(),
            "x": c.x, "y": c.y, "w": c.w, "h": c.h,
            "cl": c.crop_l, "ct": c.crop_t, "cr": c.crop_r, "cb": c.crop_b,
        }
        e.accept()

    def mouseMoveEvent(self, e):
        if not self.drag:
            return
        d = self.drag
        delta = e.scenePos() - d["press"]
        free = bool(e.modifiers() & Qt.ShiftModifier)
        nosnap = bool(e.modifiers() & Qt.AltModifier)
        mode = d["mode"]
        if mode == "move":
            self._move(d, delta, nosnap)
        elif mode == "pan":
            self._pan(d, delta)
        elif mode == "crop":
            self._crop(d, delta)
        elif mode == "scale_in":
            self._scale_inside(d, delta)
        else:
            self._resize(d, delta, free, nosnap)
        self.sync()
        self.view.clipEdited.emit(self.clip.id, False)

    def mouseReleaseEvent(self, e):
        if self.drag:
            self.prepareGeometryChange()
            self.drag = None
            self.unsetCursor()
            self.update()
            self.view.clipEdited.emit(self.clip.id, True)
        e.accept()

    def _scale_inside(self, d, delta):
        """Scale the image (aspect locked) while the mask rect stays fixed on the canvas.
        Anchored on the mask's opposite corner; the image can't shrink smaller than
        the mask and is shifted back if an edge would come inside it."""
        c = self.clip
        dx, dy = d["hid"]
        x, y, w, h = d["x"], d["y"], d["w"], d["h"]
        kx0 = w / max(1, c.src_w - d["cl"] - d["cr"])
        ky0 = h / max(1, c.src_h - d["ct"] - d["cb"])
        ax, ay = x + (w if dx < 0 else 0), y + (h if dy < 0 else 0)   # anchor corner
        px, py = x + (0 if dx < 0 else w), y + (0 if dy < 0 else h)   # dragged corner
        fx = (px + delta.x() - ax) / (px - ax)
        fy = (py + delta.y() - ay) / (py - ay)
        f = fx if abs(fx - 1) >= abs(fy - 1) else fy
        f = max(f, w / (kx0 * c.src_w), h / (ky0 * c.src_h))          # cover the mask
        kx, ky = kx0 * f, ky0 * f

        def axis(start_crop, src_len, pos, size, anchor, k0, k):
            src_at_anchor = start_crop + (anchor - pos) / k0           # stays under anchor
            crop_len = min(src_len, max(2, round(size / k)))
            lo = src_at_anchor - (anchor - pos) / k
            lo = min(max(0, round(lo)), src_len - crop_len)
            return lo, src_len - lo - crop_len

        c.crop_l, c.crop_r = axis(d["cl"], c.src_w, x, w, ax, kx0, kx)
        c.crop_t, c.crop_b = axis(d["ct"], c.src_h, y, h, ay, ky0, ky)
        c.x, c.y, c.w, c.h = x, y, w, h

    def _pan(self, d, delta):
        """Slide the image inside a fixed mask; clamped so the mask never leaves the source."""
        c = self.clip
        kx = d["w"] / max(1, c.src_w - d["cl"] - d["cr"])
        ky = d["h"] / max(1, c.src_h - d["ct"] - d["cb"])
        tx, ty = d["cl"] + d["cr"], d["ct"] + d["cb"]   # total crop per axis stays constant
        c.crop_l = min(max(0, round(d["cl"] - delta.x() / kx)), tx)
        c.crop_t = min(max(0, round(d["ct"] - delta.y() / ky)), ty)
        c.crop_r, c.crop_b = tx - c.crop_l, ty - c.crop_t

    def _snap(self, value: float, targets) -> float | None:
        tol = SNAP_PX / self.view.transform().m11()
        best = None
        for t in targets:
            if abs(value - t) <= tol and (best is None or abs(value - t) < abs(value - best)):
                best = t
        return best

    def _snap_targets(self):
        W, H = self.view.project.width, self.view.project.height
        xs, ys = [0, W / 2, W], [0, H / 2, H]
        for c in self.view.project.clips:
            if c is not self.clip and c.visible:
                xs += [c.x, c.x + c.w]
                ys += [c.y, c.y + c.h]
        return xs, ys

    def _move(self, d, delta, nosnap):
        c = self.clip
        nx, ny = d["x"] + delta.x(), d["y"] + delta.y()
        if not nosnap:
            xs, ys = self._snap_targets()
            for off in (0, c.w / 2, c.w):
                s = self._snap(nx + off, xs)
                if s is not None:
                    nx = s - off
                    break
            for off in (0, c.h / 2, c.h):
                s = self._snap(ny + off, ys)
                if s is not None:
                    ny = s - off
                    break
        c.x, c.y = round(nx), round(ny)

    def _resize(self, d, delta, free, nosnap):
        """Corner resize, anchored on the opposite corner; aspect locked unless Shift."""
        c = self.clip
        dx, dy = self.drag["hid"]
        ax = d["x"] + (d["w"] if dx < 0 else 0)   # anchor
        ay = d["y"] + (d["h"] if dy < 0 else 0)
        px = d["x"] + (0 if dx < 0 else d["w"]) + delta.x()
        py = d["y"] + (0 if dy < 0 else d["h"]) + delta.y()
        if not nosnap:
            xs, ys = self._snap_targets()
            sx, sy = self._snap(px, xs), self._snap(py, ys)
            px = px if sx is None else sx
            py = py if sy is None else sy
        w = max(MIN_SIZE, (px - ax) * dx)
        h = max(MIN_SIZE, (py - ay) * dy)
        if not free:
            # follow whichever axis the mouse changed more, keep aspect
            fx, fy = w / d["w"], h / d["h"]
            f = fx if abs(fx - 1) >= abs(fy - 1) else fy
            f = max(f, MIN_SIZE / min(d["w"], d["h"]))
            w, h = d["w"] * f, d["h"] * f
        c.w, c.h = round(w), round(h)
        c.x = round(ax - c.w if dx < 0 else ax)
        c.y = round(ay - c.h if dy < 0 else ay)

    def _crop(self, d, delta):
        """Move edges inward/outward; content stays put on canvas, scale unchanged."""
        c = self.clip
        dx, dy = self.drag["hid"]
        # canvas px per source px (constant during a crop drag)
        kx = d["w"] / max(1, c.src_w - d["cl"] - d["cr"])
        ky = d["h"] / max(1, c.src_h - d["ct"] - d["cb"])
        cl, ct, cr, cb = d["cl"], d["ct"], d["cr"], d["cb"]
        if dx < 0:
            cl = min(max(0, round(d["cl"] + delta.x() / kx)), c.src_w - cr - 2)
        elif dx > 0:
            cr = min(max(0, round(d["cr"] - delta.x() / kx)), c.src_w - cl - 2)
        if dy < 0:
            ct = min(max(0, round(d["ct"] + delta.y() / ky)), c.src_h - cb - 2)
        elif dy > 0:
            cb = min(max(0, round(d["cb"] - delta.y() / ky)), c.src_h - ct - 2)
        c.crop_l, c.crop_t, c.crop_r, c.crop_b = cl, ct, cr, cb
        c.x = round(d["x"] + (cl - d["cl"]) * kx)
        c.y = round(d["y"] + (ct - d["ct"]) * ky)
        c.w = round(c.crop_w * kx)
        c.h = round(c.crop_h * ky)


class CanvasView(QGraphicsView):
    clipEdited = Signal(str, bool)   # clip id, finished (mouse released)

    def __init__(self, proxies, parent=None):
        super().__init__(parent)
        self.proxies = proxies
        self.project = None
        self.items_by_id: dict[str, ClipItem] = {}
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setBackgroundBrush(QColor(38, 38, 42))
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setDragMode(QGraphicsView.NoDrag)
        self._panning = None
        self.setAcceptDrops(False)   # the main window handles dropped files
        # track Ctrl anywhere in the app so handles recolor without moving the mouse
        self.ctrl_held = False
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t in (QEvent.KeyPress, QEvent.KeyRelease) and ev.key() == Qt.Key_Control:
            held = t == QEvent.KeyPress
            if held != self.ctrl_held:
                self.ctrl_held = held
                self.viewport().update()
        elif t == QEvent.ApplicationDeactivate and self.ctrl_held:
            self.ctrl_held = False
            self.viewport().update()
        return False

    def set_project(self, project):
        self.project = project
        self.rebuild()

    def rebuild(self):
        sel = self.selected_id()
        self.scene().clear()
        self.items_by_id = {}
        for z, c in enumerate(self.project.clips):
            item = ClipItem(c, self)
            item.setZValue(z)
            self.scene().addItem(item)
            self.items_by_id[c.id] = item
        self.update_scene_rect()
        if sel in self.items_by_id:
            self.items_by_id[sel].setSelected(True)

    def restack(self):
        """Match item stacking to the project's layer order."""
        for z, c in enumerate(self.project.clips):
            self.items_by_id[c.id].setZValue(z)

    def update_scene_rect(self):
        W, H = self.project.width, self.project.height
        m = max(W, H)
        self.scene().setSceneRect(-m, -m, W + 2 * m, H + 2 * m)
        self.viewport().update()

    def fit(self):
        W, H = self.project.width, self.project.height
        self.fitInView(QRectF(-W * 0.04, -H * 0.04, W * 1.08, H * 1.08), Qt.KeepAspectRatio)
        self._zoom_changed()

    def _zoom_changed(self):
        # handle sizes are in screen pixels, so bounding rects depend on zoom
        for item in self.items_by_id.values():
            item.sync()

    def selected_id(self) -> str | None:
        for it in self.scene().selectedItems():
            return it.clip.id
        return None

    def select(self, clip_id: str | None):
        self.scene().blockSignals(True)
        self.scene().clearSelection()
        if clip_id in self.items_by_id:
            self.items_by_id[clip_id].setSelected(True)
        self.scene().blockSignals(False)
        self.viewport().update()

    def show_frame(self, t: int):
        for c in self.project.clips:
            item = self.items_by_id.get(c.id)
            if item is None:
                continue
            disp = c.display_at(t)
            item.active = disp is not None
            item.dim = bool(disp) and disp[1] == "hold_dim"
            item.transition = c.transition_at(t, self.project.comp_in, self.project.comp_out)
            item.setVisible(c.visible)
            item.image = self.proxies.frame(c.path, disp[0] if disp else c.trim_in)
            item.update()

    # ---- drawing --------------------------------------------------------
    def drawBackground(self, painter, rect):
        super().drawBackground(painter, rect)
        painter.fillRect(QRectF(0, 0, self.project.width, self.project.height), QColor("black"))

    def drawForeground(self, painter, rect):
        W, H = self.project.width, self.project.height
        outside = QPainterPath()
        outside.addRect(rect)
        inner = QPainterPath()
        inner.addRect(QRectF(0, 0, W, H))
        painter.fillPath(outside.subtracted(inner), QColor(38, 38, 42, 190))
        painter.setPen(QPen(QColor(120, 120, 130), 1 / self.transform().m11()))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(QRectF(0, 0, W, H))

    # ---- navigation: wheel zoom, middle-drag pan -----------------------
    def wheelEvent(self, e):
        f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        self.scale(f, f)
        self._zoom_changed()

    def mousePressEvent(self, e):
        if e.button() == Qt.MiddleButton:
            self._panning = e.position()
            self.setCursor(Qt.ClosedHandCursor)
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._panning is not None:
            d = e.position() - self._panning
            self._panning = e.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(d.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(d.y()))
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MiddleButton:
            self._panning = None
            self.unsetCursor()
            return
        super().mouseReleaseEvent(e)
