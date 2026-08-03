"""Merge/Split junction tool (Phase C, Milestone 2).

Click where trail ends meet to drop a *junction marker* — a document-level
point that tells the tracer "the trail ends here form a real junction."  The
trails' ▶ direction markers decide what it means:

    two trails flowing in, one out  → merge  (pairs add up)
    one trail flowing in, two out   → split  (pairs divide)

so there's no separate merge/split action — one click marks the junction, a
click on an existing marker removes it.  Both are undoable.

The click snaps to the nearest trail endpoint so the marker lands exactly where
the ends meet.  Marking works even before the continuing / branching trails are
drawn: whatever trail ends reach the point later will participate.
"""
from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QPen, QColor
from PySide6.QtWidgets import QGraphicsEllipseItem

from app.elements.trail import Trail, TrailItem
from app.tools.base_tool import BaseTool
from app.undo_commands import ToggleJunctionMarkerCommand
from app.constants import PINHOLE_RADIUS_MM, SELECTION_COLOR

_ENDPOINT_HIT_MM = 3.0            # snap radius to a trail endpoint
_RING_R_MM = PINHOLE_RADIUS_MM + 1.2


class JunctionTool(BaseTool):
    def __init__(self, canvas):
        super().__init__(canvas)
        self._ring = None

    def activate(self):
        self._canvas.setCursor(Qt.CursorShape.PointingHandCursor)

    def deactivate(self):
        self._clear_ring()
        self._canvas.setCursor(Qt.CursorShape.ArrowCursor)

    def cancel(self):
        self._clear_ring()

    def mouse_press(self, scene_pos, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        x, y = scene_pos.x(), scene_pos.y()

        # Remove an existing marker if the click lands on one.
        i = self._canvas.find_junction_marker(x, y, eps_mm=_ENDPOINT_HIT_MM)
        if i is not None:
            m = dict(self._canvas.junction_markers()[i])
            self._canvas.undo_stack().push(
                ToggleJunctionMarkerCommand(self._canvas, m, add=False))
            self._clear_ring()
            return

        # Otherwise snap to the nearest trail endpoint and add a marker there.
        pt = self._nearest_trail_endpoint(x, y)
        if pt is None:
            return
        self._canvas.undo_stack().push(
            ToggleJunctionMarkerCommand(self._canvas,
                                        {'x': pt[0], 'y': pt[1]}, add=True))
        self._show_ring(*pt)

    def mouse_move(self, scene_pos, event):
        pass

    def mouse_release(self, scene_pos, event):
        pass

    # ── internal ──────────────────────────────────────────────────────────────

    def _nearest_trail_endpoint(self, x, y):
        """Closest open-trail endpoint (waypoints[0]/[-1]) within snap, else None."""
        best, best_d2 = None, _ENDPOINT_HIT_MM * _ENDPOINT_HIT_MM
        for _, item in self._canvas.trails():
            if not isinstance(item, TrailItem):
                continue
            t = item.element
            if t.closed or len(t.waypoints) < 2:
                continue
            for wp in (t.waypoints[0], t.waypoints[-1]):
                d2 = (wp[0] - x) ** 2 + (wp[1] - y) ** 2
                if d2 <= best_d2:
                    best_d2, best = d2, (float(wp[0]), float(wp[1]))
        return best

    def _show_ring(self, x, y):
        self._clear_ring()
        self._ring = QGraphicsEllipseItem(
            x - _RING_R_MM, y - _RING_R_MM, 2 * _RING_R_MM, 2 * _RING_R_MM)
        pen = QPen(QColor(SELECTION_COLOR))
        pen.setCosmetic(True)
        pen.setWidth(2)
        self._ring.setPen(pen)
        self._ring.setBrush(Qt.BrushStyle.NoBrush)
        self._ring.setZValue(50)
        self._canvas.scene().addItem(self._ring)

    def _clear_ring(self):
        if self._ring is not None:
            self._canvas.scene().removeItem(self._ring)
            self._ring = None
