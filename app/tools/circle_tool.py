"""Circle trail tool — click-drag to place a closed circular trail (Stage 16).

A circle trail is just a **closed Trail** whose waypoints lie on a circle, so it
reuses all the trail machinery (rendering, pins, thread layer, save/load).  Press
to set the centre (snaps to a nearby pinhole), drag to set the radius, release to
place.  Constant width works today; variable width around the ring is deferred
(closed-trail width, known-issues #2).
"""
import math

from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QPen, QColor
from PySide6.QtWidgets import QGraphicsEllipseItem

from app.tools.base_tool import BaseTool
from app.elements.trail import Trail, TrailItem
from app.constants import SNAP_RADIUS_MM, PINHOLE_RADIUS_MM

_MIN_RADIUS_MM = 3.0
_N_WAYPOINTS   = 16          # smooth circle from evenly-spaced smooth waypoints
_SNAP_R        = PINHOLE_RADIUS_MM * 2.5
_START_R       = PINHOLE_RADIUS_MM * 3.0


def _circle_waypoints(cx, cy, r, n=_N_WAYPOINTS):
    return [(cx + r * math.cos(k * 2 * math.pi / n),
             cy + r * math.sin(k * 2 * math.pi / n)) for k in range(n)]


class CircleTool(BaseTool):
    def __init__(self, canvas):
        super().__init__(canvas)
        self._center          = None
        self._starting_pairs  = 5
        self._preview         = None
        self._snap_indicator  = None
        self._start_indicator = None

    # ── lifecycle ──────────────────────────────────────────────────────────

    def activate(self):
        self._canvas.setCursor(Qt.CursorShape.CrossCursor)

    def deactivate(self):
        self.cancel()
        self._canvas.setCursor(Qt.CursorShape.ArrowCursor)

    def cancel(self):
        self._remove_preview()
        self._remove_item('_snap_indicator')
        self._remove_item('_start_indicator')
        self._center = None

    def set_starting_pairs(self, n: int):
        self._starting_pairs = max(3, int(n))

    # ── mouse ──────────────────────────────────────────────────────────────

    def mouse_press(self, scene_pos: QPointF, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        cx, cy = scene_pos.x(), scene_pos.y()
        nearest = self._nearest_pin(cx, cy)
        self._center = nearest if nearest is not None else (cx, cy)
        self._remove_item('_snap_indicator')
        self._set_start_indicator(*self._center)

    def mouse_move(self, scene_pos: QPointF, event) -> None:
        cx, cy = scene_pos.x(), scene_pos.y()
        if self._center is None:
            nearest = self._nearest_pin(cx, cy)
            if nearest is not None:
                self._set_snap_indicator(*nearest)
            else:
                self._remove_item('_snap_indicator')
            return
        r = math.hypot(cx - self._center[0], cy - self._center[1])
        if r >= 0.5:
            self._update_preview(self._center[0], self._center[1], r)

    def mouse_release(self, scene_pos: QPointF, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._center is None:
            return
        cx, cy = scene_pos.x(), scene_pos.y()
        r = math.hypot(cx - self._center[0], cy - self._center[1])
        if r >= _MIN_RADIUS_MM:
            from app.undo_commands import AddElementCommand
            wps = _circle_waypoints(self._center[0], self._center[1], r)
            trail = Trail(waypoints=wps, cusps=[False] * len(wps),
                          starting_pairs=self._starting_pairs, closed=True)
            trail.compute_geometry()
            item = TrailItem(trail)
            self._canvas.undo_stack().push(
                AddElementCommand(self._canvas, trail, item, "Add circle trail"))
        self._remove_preview()
        self._remove_item('_start_indicator')
        self._remove_item('_snap_indicator')
        self._center = None

    def mouse_double_click(self, scene_pos: QPointF, event) -> None:
        pass

    # ── helpers ────────────────────────────────────────────────────────────

    def _nearest_pin(self, cx, cy):
        best_d = SNAP_RADIUS_MM
        best = None
        for px, py in self._canvas.all_pin_positions():
            d = math.hypot(px - cx, py - cy)
            if d < best_d:
                best_d = d
                best = (px, py)
        return best

    def _update_preview(self, cx, cy, r):
        wps = _circle_waypoints(cx, cy, r)
        trail = Trail(waypoints=wps, cusps=[False] * len(wps),
                      starting_pairs=self._starting_pairs, closed=True)
        trail.compute_geometry()
        if self._preview is None:
            self._preview = TrailItem(trail)
            self._preview.setOpacity(0.6)
            self._canvas.scene().addItem(self._preview)
        else:
            self._preview.update_data(trail)

    def _remove_preview(self):
        if self._preview is not None:
            self._canvas.scene().removeItem(self._preview)
            self._preview = None

    def _set_snap_indicator(self, cx, cy):
        r = _SNAP_R
        pen = QPen(QColor("#d07020")); pen.setWidthF(0.25)
        if self._snap_indicator is None:
            self._snap_indicator = QGraphicsEllipseItem(cx - r, cy - r, 2*r, 2*r)
            self._snap_indicator.setPen(pen)
            self._snap_indicator.setBrush(Qt.BrushStyle.NoBrush)
            self._canvas.scene().addItem(self._snap_indicator)
        else:
            self._snap_indicator.setRect(cx - r, cy - r, 2*r, 2*r)

    def _set_start_indicator(self, cx, cy):
        r = _START_R
        pen = QPen(QColor("#2070d0")); pen.setWidthF(0.3)
        if self._start_indicator is None:
            self._start_indicator = QGraphicsEllipseItem(cx - r, cy - r, 2*r, 2*r)
            self._start_indicator.setPen(pen)
            self._start_indicator.setBrush(Qt.BrushStyle.NoBrush)
            self._canvas.scene().addItem(self._start_indicator)
        else:
            self._start_indicator.setRect(cx - r, cy - r, 2*r, 2*r)

    def _remove_item(self, attr: str):
        item = getattr(self, attr)
        if item is not None:
            self._canvas.scene().removeItem(item)
            setattr(self, attr, None)
