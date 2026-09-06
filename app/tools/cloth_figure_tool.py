"""Cloth figure tool — draw an arbitrary solid-clothwork shape, then veins.

Two phases (Stage 19):
  1. Outline — click to add points, Shift+click for a sharp corner (leaf tip /
     petal point), click the first point again or double-click to close.  Creates
     the ClothFigure.
  2. Veins — click INSIDE an existing figure to start a vein, click to add
     points, double-click to finish.  A figure may have any number of veins, or
     none.
Esc cancels the current outline/vein.
"""
import math

from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QPen, QColor, QPainterPath, QBrush
from PySide6.QtWidgets import QGraphicsPathItem, QGraphicsEllipseItem

from app.tools.base_tool import BaseTool
from app.elements.cloth_figure import ClothFigure, ClothFigureItem
from app.constants import PINHOLE_RADIUS_MM, SELECTION_COLOR

_CLOSE_R = 2.5     # mm — click within this of the first point to close (comfortable target)


class ClothFigureTool(BaseTool):
    def __init__(self, canvas):
        super().__init__(canvas)
        self._pts = None            # outline points being drawn
        self._cusps = None
        self._vein_fig = None       # ClothFigure a vein is being added to
        self._vein_item = None
        self._vein_pts = None
        self._preview = None
        self._close_ring = None      # highlight on the first point when closeable
        self._cursor = None
        self._vein_kind = 'pinned'   # 'pinned' (prints holes) or 'twist' (guide)

    def set_vein_kind(self, kind: str):
        self._vein_kind = 'twist' if kind == 'twist' else 'pinned'

    # ── lifecycle ──────────────────────────────────────────────────────────

    def activate(self):
        self._canvas.setCursor(Qt.CursorShape.CrossCursor)

    def deactivate(self):
        self.cancel()
        self._canvas.setCursor(Qt.CursorShape.ArrowCursor)

    def cancel(self):
        self._pts = self._cusps = None
        self._vein_fig = self._vein_item = self._vein_pts = None
        self._remove_preview()

    # ── mouse ──────────────────────────────────────────────────────────────

    def mouse_press(self, scene_pos: QPointF, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        x, y = scene_pos.x(), scene_pos.y()
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)

        if self._vein_pts is not None:                     # adding a vein
            self._vein_pts.append((x, y))
            self._update_preview(x, y)
            return

        if self._pts is not None:                          # drawing outline
            if len(self._pts) >= 3 and \
                    math.hypot(x - self._pts[0][0], y - self._pts[0][1]) < _CLOSE_R:
                self._finish_outline()
            else:
                self._pts.append((x, y))
                self._cusps.append(shift)
                self._update_preview(x, y)
            return

        # Idle: click inside a figure → start a vein; else start an outline.
        fig, item = self._figure_at(x, y)
        if fig is not None:
            self._vein_fig, self._vein_item, self._vein_pts = fig, item, [(x, y)]
        else:
            self._pts, self._cusps = [(x, y)], [shift]
        self._update_preview(x, y)

    def mouse_move(self, scene_pos: QPointF, event) -> None:
        self._cursor = (scene_pos.x(), scene_pos.y())
        if self._pts is not None or self._vein_pts is not None:
            self._update_preview(*self._cursor)

    def mouse_release(self, scene_pos: QPointF, event) -> None:
        pass

    def mouse_double_click(self, scene_pos: QPointF, event) -> None:
        if self._vein_pts is not None and len(self._vein_pts) >= 2:
            self._finish_vein()
        elif self._pts is not None and len(self._pts) >= 3:
            self._finish_outline()

    def key_press(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.cancel()

    # ── commit ─────────────────────────────────────────────────────────────

    def _finish_outline(self):
        from app.undo_commands import AddElementCommand
        fig = ClothFigure(self._pts, self._cusps)
        item = ClothFigureItem(fig)
        self._canvas.undo_stack().push(
            AddElementCommand(self._canvas, fig, item, "Add cloth figure"))
        self._pts = self._cusps = None
        self._remove_preview()

    def _finish_vein(self):
        from app.undo_commands import capture_state, EditElementsCommand
        before = capture_state(self._vein_item)
        self._vein_fig.veins.append(
            {'points': list(self._vein_pts), 'kind': self._vein_kind})
        self._vein_fig.compute_geometry()
        self._vein_item.update_data(self._vein_fig)
        after = capture_state(self._vein_item)
        self._canvas.undo_stack().push(
            EditElementsCommand([(self._vein_item, before, after)], "Add vein"))
        self._vein_fig = self._vein_item = self._vein_pts = None
        self._remove_preview()

    # ── helpers ────────────────────────────────────────────────────────────

    def _figure_at(self, x, y):
        for elem, item in self._canvas._elements:
            if isinstance(elem, ClothFigure) and elem.contains_point(x, y):
                return elem, item
        return None, None

    def _update_preview(self, cx, cy):
        pts = self._vein_pts if self._vein_pts is not None else self._pts
        if not pts:
            return
        path = QPainterPath()
        path.moveTo(pts[0][0], pts[0][1])
        for x, y in pts[1:]:
            path.lineTo(x, y)
        path.lineTo(cx, cy)                       # rubber band to cursor
        if self._preview is None:
            self._preview = QGraphicsPathItem()
            pen = QPen(QColor(SELECTION_COLOR))
            pen.setWidthF(0.3)
            pen.setStyle(Qt.PenStyle.DashLine)
            self._preview.setPen(pen)
            self._preview.setBrush(Qt.BrushStyle.NoBrush)
            self._canvas.scene().addItem(self._preview)
        self._preview.setPath(path)
        self._update_close_ring(cx, cy)

    def _update_close_ring(self, cx, cy):
        """When an outline of ≥3 points is being drawn, ring the first point to
        show where to click to close; fill it once the cursor is close enough."""
        if self._pts is None or len(self._pts) < 3:
            self._remove_close_ring()
            return
        fx, fy = self._pts[0]
        near = math.hypot(cx - fx, cy - fy) < _CLOSE_R
        if self._close_ring is None:
            self._close_ring = QGraphicsEllipseItem()
            pen = QPen(QColor(SELECTION_COLOR))
            pen.setWidthF(0.4)
            self._close_ring.setPen(pen)
            self._canvas.scene().addItem(self._close_ring)
        self._close_ring.setRect(fx - _CLOSE_R, fy - _CLOSE_R, 2*_CLOSE_R, 2*_CLOSE_R)
        self._close_ring.setBrush(QBrush(QColor(SELECTION_COLOR))
                                  if near else Qt.BrushStyle.NoBrush)

    def _remove_close_ring(self):
        if self._close_ring is not None:
            self._canvas.scene().removeItem(self._close_ring)
            self._close_ring = None

    def _remove_preview(self):
        if self._preview is not None:
            self._canvas.scene().removeItem(self._preview)
            self._preview = None
        self._remove_close_ring()
