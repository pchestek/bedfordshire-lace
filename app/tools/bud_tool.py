"""Bud placement tool — click to drop a bud centre (Arc 4, Stage 18).

A bud is a round half-stitch motif; you place its centre, then run plaits into
it (plaits snap to the centre).  The ring of pins is derived and scales with how
many plaits attach — see canvas.recompute_buds.  Snaps to an existing pinhole so
a bud can be dropped exactly on a trail pin if wanted.
"""
import math

from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QPen, QColor
from PySide6.QtWidgets import QGraphicsEllipseItem

from app.tools.base_tool import BaseTool
from app.elements.bud import Bud, BudItem
from app.constants import SNAP_RADIUS_MM, PINHOLE_RADIUS_MM

_SNAP_R = PINHOLE_RADIUS_MM * 2.5


class BudTool(BaseTool):
    def __init__(self, canvas):
        super().__init__(canvas)
        self._snap_indicator = None

    def activate(self):
        self._canvas.setCursor(Qt.CursorShape.CrossCursor)

    def deactivate(self):
        self._remove_snap()
        self._canvas.setCursor(Qt.CursorShape.ArrowCursor)

    def cancel(self):
        self._remove_snap()

    def mouse_press(self, scene_pos: QPointF, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        cx, cy = scene_pos.x(), scene_pos.y()
        nearest = self._nearest_pin(cx, cy)
        center = nearest if nearest is not None else (cx, cy)
        from app.undo_commands import AddElementCommand
        bud = Bud(center)
        item = BudItem(bud)
        self._canvas.undo_stack().push(
            AddElementCommand(self._canvas, bud, item, "Add bud"))
        self._remove_snap()

    def mouse_move(self, scene_pos: QPointF, event) -> None:
        nearest = self._nearest_pin(scene_pos.x(), scene_pos.y())
        if nearest is not None:
            self._set_snap(*nearest)
        else:
            self._remove_snap()

    def mouse_release(self, scene_pos: QPointF, event) -> None:
        pass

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

    def _set_snap(self, cx, cy):
        r = _SNAP_R
        pen = QPen(QColor("#d07020"))
        pen.setWidthF(0.25)
        if self._snap_indicator is None:
            self._snap_indicator = QGraphicsEllipseItem(cx - r, cy - r, 2*r, 2*r)
            self._snap_indicator.setPen(pen)
            self._snap_indicator.setBrush(Qt.BrushStyle.NoBrush)
            self._canvas.scene().addItem(self._snap_indicator)
        else:
            self._snap_indicator.setRect(cx - r, cy - r, 2*r, 2*r)

    def _remove_snap(self):
        if self._snap_indicator is not None:
            self._canvas.scene().removeItem(self._snap_indicator)
            self._snap_indicator = None
