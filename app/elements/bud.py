"""Bud element — a round half-stitch motif fed by plaits (Arc 4, Stage 18).

The Bedfordshire bud / spider (Underwood Lessons 4 & 7) is a round motif worked
in half-stitch: plaits feed in on the upper half and leave on the lower half.
The two book variants differ only in size — the "spider" is the minimal bud
(3 plaits in, 3 out); a larger bud takes more.  So the user places a bud CENTRE
and runs plaits into it; the ring of pins is DERIVED and scales with how many
plaits attach (see canvas.recompute_buds).

Saved: the centre only.  Derived (not saved, rebuilt each recompute): the radius
and the ring pins (one per attached plait, on the ring in that plait's bearing).
"""
import math

from PySide6.QtCore import QRectF, QPointF, Qt
from PySide6.QtGui import QPen, QBrush, QColor, QFont, QPainterPath
from PySide6.QtWidgets import QGraphicsItem

from app.elements.base_element import LaceElement, _rot
from app.constants import TRAIL_LINE_WIDTH_MM, PINHOLE_RADIUS_MM, SELECTION_COLOR
from app import render_state
from app.text_path import fill_text_at

# A plait whose body passes within this distance of a bud centre feeds that bud
# (and a plait crossing within it belongs to the bud, not a separate windmill).
BUD_CAPTURE_MM = 6.0


class Bud(LaceElement):
    """Data model for a bud.  `center` is placed/saved; `radius`, `ring_pins`,
    `n_plaits` are derived by canvas.recompute_buds."""

    def __init__(self, center):
        super().__init__()
        self.element_type = 'bud'
        self.center = tuple(center)
        # Derived — set by recompute_buds; not saved.
        self.radius = 0.0
        self.ring_pins = []     # [(x, y), …] one per attached plait
        self.n_plaits = 0
        self.pairs_in = 0       # pairs flowing INTO the bud (entry spokes × 2)
        self.pairs_out = 0      # pairs flowing OUT of the bud (exit spokes × 2)

    @property
    def kind(self):
        # Underwood: the minimal bud (3 in / 3 out = 6 plaits) is the "spider".
        return "spider" if self.n_plaits == 6 else "bud"


class BudItem(QGraphicsItem):
    """Renders a Bud: a round outline + the derived ring pins, plus an on-screen
    centre marker and kind label."""

    def __init__(self, bud: Bud):
        super().__init__()
        self._bud = bud
        # Above plaits/trails (z=0) so the round body covers the plait ends that
        # run to the centre; below the thread layer (z=10) and overlays.
        self.setZValue(5)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)

    def update_data(self, bud: Bud):
        self.prepareGeometryChange()
        self._bud = bud
        self.update()

    @property
    def element(self):
        return self._bud

    def get_state(self):
        return {'type': 'bud', 'center': self._bud.center}

    def set_state(self, state):
        self._bud.center = tuple(state['center'])
        self.prepareGeometryChange()
        self.update()

    def pin_positions(self):
        # Ring pins are real pricking pins; the centre is a snap target for plaits.
        return list(self._bud.ring_pins) + [self._bud.center]

    def apply_rotation(self, cx, cy, c, s, orig):
        self._bud.center = _rot(cx, cy, c, s, *orig['center'])
        self.prepareGeometryChange()
        self.update()

    def apply_scale(self, fx, fy, sx, sy, orig):
        self._bud.center = (fx + (orig['center'][0] - fx) * sx,
                            fy + (orig['center'][1] - fy) * sy)
        self.prepareGeometryChange()
        self.update()

    def apply_move(self):
        dx = self.pos().x()
        dy = self.pos().y()
        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            return
        cx, cy = self._bud.center
        self._bud.center = (cx + dx, cy + dy)
        self.prepareGeometryChange()
        self.setPos(0.0, 0.0)
        self.update()

    # ------------------------------------------------------------------

    def boundingRect(self) -> QRectF:
        cx, cy = self._bud.center
        m = max(self._bud.radius, 2.0) + PINHOLE_RADIUS_MM + 6.0
        return QRectF(cx - m, cy - m, 2 * m, 2 * m)


    def shape(self):
        """Hit area = the drawn disc (with ~1 mm grace each side) and its
        end pins — NOT the bounding box, so overlapping elements can be picked
        by touching their own line."""
        from PySide6.QtGui import QPainterPathStroker
        stroker = QPainterPathStroker()
        stroker.setWidth(TRAIL_LINE_WIDTH_MM + 2.0)
        hit = QPainterPath()
        cx, cy = self._bud.center
        hit.addEllipse(QPointF(cx, cy), max(self._bud.radius, 1.0) + 1.0,
                       max(self._bud.radius, 1.0) + 1.0)
        pr = PINHOLE_RADIUS_MM + 0.8
        for x, y in self._bud.ring_pins:
            hit.addEllipse(QPointF(x, y), pr, pr)
        return hit

    def paint(self, painter, option, widget=None):
        cx, cy = self._bud.center
        color = QColor(SELECTION_COLOR) if self.isSelected() else QColor("black")
        r = self._bud.radius

        # Round body — filled so it covers the plait ends that run to the centre
        # (a bud is a solid half-stitch disc), with the outline on top.
        if r > 0.5:
            pen = QPen(color)
            pen.setWidthF(TRAIL_LINE_WIDTH_MM)
            painter.setPen(pen)
            painter.setBrush(QBrush(QColor(255, 255, 255)))
            painter.drawEllipse(QPointF(cx, cy), r, r)

        # Ring pins — real pricking pins.
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(color))
        pr = PINHOLE_RADIUS_MM
        for x, y in self._bud.ring_pins:
            painter.drawEllipse(QPointF(x, y), pr, pr)

        if render_state.output_rendering:
            return
        # On-screen: centre marker + kind label.
        painter.setPen(QPen(QColor(SELECTION_COLOR), 0.25))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), 0.6, 0.6)
        font = QFont()
        font.setPixelSize(2)
        label = self._bud.kind if r > 0.5 else "bud"
        fill_text_at(painter, font, label,
                     cx + max(r, 1.0) + 0.6, cy - max(r, 1.0),
                     QColor(SELECTION_COLOR))
