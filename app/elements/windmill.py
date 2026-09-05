"""Windmill element — the centre support pin where plaits cross (Arc 4).

Auto-created by the canvas from crossing plait bodies (see
geometry/plait_crossings.py).  Not saved, not directly editable; lives and dies
with the plaits, exactly like the trail Crossing element.

A windmill is pricked with a single centre pin.  Its *kind* is derived from how
many plaits meet — 2 plaits = 4 pairs = "windmill", 3 = 6 pairs = "six-pair" —
and shown as an on-screen-only label (suppressed in print).  The stitch itself
is the lacemaker's (see docs/phase-c-junctions.md §9a "derive, don't dictate").
"""
from PySide6.QtCore import QRectF, QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPen, QPainterPath
from PySide6.QtWidgets import QGraphicsItem

from app.elements.base_element import LaceElement
from app.constants import PINHOLE_RADIUS_MM, SELECTION_COLOR
from app import render_state
from app.text_path import fill_text_at


def windmill_kind(n_plaits):
    """Human label for a crossing of `n_plaits` plaits (2 pairs each)."""
    if n_plaits <= 2:
        return "windmill"
    if n_plaits == 3:
        return "6-pair"
    return f"{2 * n_plaits}-pair"


class Windmill(LaceElement):
    def __init__(self, P, n_plaits):
        super().__init__()
        self.element_type = 'windmill'
        self.P = tuple(P)
        self.n_plaits = int(n_plaits)

    def update_from(self, P, n_plaits):
        self.P = tuple(P)
        self.n_plaits = int(n_plaits)

    def pins(self):
        return [self.P]

    @property
    def kind(self):
        return windmill_kind(self.n_plaits)


class WindmillItem(QGraphicsItem):
    """Renderer for a Windmill: one centre pin dot (real pin, always shown) plus
    an on-screen-only kind label.  Not selectable/movable — derived from plaits.
    """

    def __init__(self, windmill: Windmill):
        super().__init__()
        self._w = windmill
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)

    def refresh(self):
        self.prepareGeometryChange()
        self.update()

    @property
    def element(self):
        return self._w

    def pin_positions(self):
        return list(self._w.pins())

    def boundingRect(self) -> QRectF:
        x, y = self._w.P
        m = PINHOLE_RADIUS_MM + 6.0     # room for the label
        return QRectF(x - m, y - m, 2 * m, 2 * m)

    def paint(self, painter, option, widget=None):
        x, y = self._w.P
        # Centre pin dot — a real pricking pin, always drawn.
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("black")))
        painter.drawEllipse(QPointF(x, y), PINHOLE_RADIUS_MM, PINHOLE_RADIUS_MM)

        if render_state.output_rendering:
            return
        # On-screen only: a thin ring + the derived kind label.
        pen = QPen(QColor(SELECTION_COLOR))
        pen.setWidthF(0.25)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        r = PINHOLE_RADIUS_MM + 1.1
        painter.drawEllipse(QPointF(x, y), r, r)

        font = QFont()
        font.setPixelSize(2)
        fill_text_at(painter, font, self._w.kind, x + r + 0.4, y - r,
                     QColor(SELECTION_COLOR))
