"""Rectangular (square-ended) tally element — data model and Qt graphics item.

The square-ended tally (Underwood Lesson 9, Fig 9a) is the leaf tally's twin: a
small block of clothwork worked by two pairs that leave at two separate pins,
but with a **rectangular** outline (constant width) instead of the pointed lens.
Mirrors LeafTally throughout; only the outline shape and the save/type strings
differ.
"""
import math

from PySide6.QtCore import QRectF, QPointF, Qt
from PySide6.QtGui import QPen, QBrush, QColor, QPainterPath, QTransform
from PySide6.QtWidgets import QGraphicsItem

from app.elements.base_element import (LaceElement, _rot, draw_new_pairs_labels,
                                       load_new_pairs, new_pairs_state)
from app.constants import TRAIL_LINE_WIDTH_MM, PINHOLE_RADIUS_MM, SELECTION_COLOR


def _make_rect_path(pin1, pin2, width):
    """Build a QPainterPath for a rectangle whose long axis runs pin1→pin2, with
    the given perpendicular width.  Pins sit at the midpoints of the two short
    ends.  Returns None if degenerate."""
    x1, y1 = pin1
    x2, y2 = pin2
    L = math.hypot(x2 - x1, y2 - y1)
    if L < 1e-4 or width < 1e-4:
        return None
    w = width / 2.0

    # Canonical: pin1 at (0, -L/2), pin2 at (0, +L/2); width along x.
    path = QPainterPath()
    path.moveTo(-w, -L / 2)
    path.lineTo(w, -L / 2)
    path.lineTo(w, L / 2)
    path.lineTo(-w, L / 2)
    path.closeSubpath()

    cx = (x1 + x2) / 2
    cy = (y1 + y2) / 2
    # Angle of (pin1→pin2) from x-axis; subtract 90° because canonical is vertical.
    angle_deg = math.degrees(math.atan2(y2 - y1, x2 - x1)) - 90.0

    t = QTransform()
    t.translate(cx, cy)
    t.rotate(angle_deg)
    return t.map(path)


class RectTally(LaceElement):
    """Data model for a rectangular (square-ended) tally.

    Attributes
    ----------
    pin1        : (x, y) mm — one end pin
    pin2        : (x, y) mm — other end pin
    tally_width : float mm — perpendicular width (constant along the length)
    """

    def __init__(self, pin1, pin2, tally_width):
        super().__init__()
        self.element_type = 'rect_tally'
        self.pin1        = tuple(pin1)
        self.pin2        = tuple(pin2)
        self.tally_width = float(tally_width)
        # Working order at each endpoint — manual via ▶ marker.
        self.direction_pin1 = 'entry'
        self.direction_pin2 = 'exit'
        # {end: n} — n of the pairs entering at that end were added there
        # (Pair Flow `+`) rather than taken from the trail (see base_element).
        self.new_pairs = {}

    def direction_endpoints(self):
        """Yield (x, y, dir_unit_x, dir_unit_y, state, endpoint_id) per end."""
        for ep_id, here, other, state in (
            ('pin1', self.pin1, self.pin2, self.direction_pin1),
            ('pin2', self.pin2, self.pin1, self.direction_pin2),
        ):
            hx, hy = here
            ox, oy = other
            ix, iy = ox - hx, oy - hy
            n = math.hypot(ix, iy)
            if n < 1e-9:
                continue
            ix, iy = ix / n, iy / n
            if state == 'entry':
                dx, dy = ix, iy
            else:
                dx, dy = -ix, -iy
            yield (hx, hy, dx, dy, state, ep_id)

    def flip_direction(self, endpoint_id):
        self.direction_pin1 = 'exit' if self.direction_pin1 == 'entry' else 'entry'
        self.direction_pin2 = 'exit' if self.direction_pin2 == 'entry' else 'entry'
        self.new_pairs = {}     # entry/exit swapped: the old counts no longer apply


class RectTallyItem(QGraphicsItem):
    """Renders a RectTally as a rectangle with pin dots at the two ends."""

    def __init__(self, tally: RectTally):
        super().__init__()
        self._tally = tally
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)
        self._build()

    def update_data(self, tally: RectTally):
        self.prepareGeometryChange()
        self._tally = tally
        self._build()
        self.update()

    @property
    def element(self):
        return self._tally

    def get_state(self):
        t = self._tally
        return {
            'type': 'rect',
            'pin1': t.pin1,
            'pin2': t.pin2,
            'tally_width': t.tally_width,
            'direction_pin1': t.direction_pin1,
            'direction_pin2': t.direction_pin2,
            **new_pairs_state(t),
        }

    def set_state(self, state):
        t = self._tally
        t.pin1 = state['pin1']
        t.pin2 = state['pin2']
        t.tally_width = state['tally_width']
        t.direction_pin1 = state.get('direction_pin1', 'entry')
        t.direction_pin2 = state.get('direction_pin2', 'exit')
        t.new_pairs = load_new_pairs(state.get('new_pairs'))
        self.prepareGeometryChange()
        self._build()
        self.update()

    def pin_positions(self):
        return [self._tally.pin1, self._tally.pin2]

    def apply_rotation(self, cx, cy, c, s, orig):
        t = self._tally
        t.pin1 = _rot(cx, cy, c, s, *orig['pin1'])
        t.pin2 = _rot(cx, cy, c, s, *orig['pin2'])
        self.prepareGeometryChange()
        self._build()
        self.update()

    def apply_scale(self, fx, fy, sx, sy, orig):
        t = self._tally
        t.pin1 = (fx + (orig['pin1'][0] - fx) * sx,
                  fy + (orig['pin1'][1] - fy) * sy)
        t.pin2 = (fx + (orig['pin2'][0] - fx) * sx,
                  fy + (orig['pin2'][1] - fy) * sy)
        # Keep the tally's proportions (the lacemaker's call, 2026-12-31): its
        # width follows its length, even when only one direction is scaled.
        L = math.dist(orig['pin1'], orig['pin2'])
        if L > 1e-6:
            t.tally_width = max(0.5, orig['tally_width'] * math.dist(t.pin1, t.pin2) / L)
        self.prepareGeometryChange()
        self._build()
        self.update()

    def apply_move(self):
        """Sync data model to item pos() after a SelectTool drag."""
        dx = self.pos().x()
        dy = self.pos().y()
        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            return
        t = self._tally
        t.pin1 = (t.pin1[0] + dx, t.pin1[1] + dy)
        t.pin2 = (t.pin2[0] + dx, t.pin2[1] + dy)
        self.prepareGeometryChange()
        self._build()
        self.setPos(0.0, 0.0)
        self.update()

    # ------------------------------------------------------------------

    def _build(self):
        self._path = _make_rect_path(
            self._tally.pin1, self._tally.pin2, self._tally.tally_width)

        if self._path:
            pr = self._path.boundingRect()
            m = PINHOLE_RADIUS_MM + TRAIL_LINE_WIDTH_MM + 2.5
            self._bounding_rect = pr.adjusted(-m, -m, m, m)
        else:
            x1, y1 = self._tally.pin1
            x2, y2 = self._tally.pin2
            m = PINHOLE_RADIUS_MM + 2.5
            self._bounding_rect = QRectF(
                min(x1, x2) - m, min(y1, y2) - m,
                abs(x2 - x1) + 2 * m, abs(y2 - y1) + 2 * m)

    def boundingRect(self) -> QRectF:
        return self._bounding_rect


    def shape(self):
        """Hit area = the drawn outline (with ~1 mm grace each side) and its
        end pins — NOT the bounding box, so overlapping elements can be picked
        by touching their own line."""
        from PySide6.QtGui import QPainterPathStroker
        stroker = QPainterPathStroker()
        stroker.setWidth(TRAIL_LINE_WIDTH_MM + 2.0)
        hit = QPainterPath()
        if self._path:
            hit.addPath(stroker.createStroke(self._path))
        r = PINHOLE_RADIUS_MM + 0.8
        for x, y in (self._tally.pin1, self._tally.pin2):
            hit.addEllipse(QPointF(x, y), r, r)
        return hit

    def paint(self, painter, option, widget=None):
        color = QColor(SELECTION_COLOR) if self.isSelected() else QColor("black")
        pen = QPen(color)
        pen.setWidthF(TRAIL_LINE_WIDTH_MM)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        if self._path:
            painter.drawPath(self._path)

        # Pin dots at the two ends
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        r = PINHOLE_RADIUS_MM
        x1, y1 = self._tally.pin1
        x2, y2 = self._tally.pin2
        painter.drawEllipse(QPointF(x1, y1), r, r)
        painter.drawEllipse(QPointF(x2, y2), r, r)

        # Direction markers (on-screen only)
        from app import render_state
        if not render_state.output_rendering:
            self._draw_direction_markers(painter)
            draw_new_pairs_labels(painter, self.element, color)

    def _draw_direction_markers(self, painter):
        APEX = 2.0
        HALF_BASE = 0.8
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#666666")))
        for x, y, dx, dy, _state, _ep in self._tally.direction_endpoints():
            ax = x + APEX * dx
            ay = y + APEX * dy
            pdx, pdy = -dy, dx
            path = QPainterPath()
            path.moveTo(ax, ay)
            path.lineTo(x + HALF_BASE * pdx, y + HALF_BASE * pdy)
            path.lineTo(x - HALF_BASE * pdx, y - HALF_BASE * pdy)
            path.closeSubpath()
            painter.drawPath(path)
