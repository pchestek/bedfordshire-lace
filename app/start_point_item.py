"""Overlay that draws the pattern's Start Point.

The Start Point is a document-level point (canvas._start_point) marking where
the lace begins.  One per pattern; it sits on a trail pin.  On a closed loop it
also gives the loop a beginning, so pairs leaving and returning can narrow and
widen it (the work runs from the start down both sides at once).

Drawn as a green ring with a small flag.  On screen only — suppressed in
print/export — and click-through so it never blocks selecting underneath.
"""
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QPen, QBrush, QPainterPath, QPolygonF
from PySide6.QtWidgets import QGraphicsItem

from app import render_state

_R_MM = 1.4          # ring radius
_FLAG_H = 4.0        # flag pole height above the ring
_COLOR = QColor('#1f8a3b')


class StartPointItem(QGraphicsItem):
    def __init__(self):
        super().__init__()
        self._pt = None              # (x, y) or None
        self.setZValue(47)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)

    def set_point(self, pt):
        self.prepareGeometryChange()
        self._pt = None if pt is None else (float(pt['x']), float(pt['y']))
        self.update()

    def shape(self):
        return QPainterPath()        # click-through

    def boundingRect(self) -> QRectF:
        if self._pt is None:
            return QRectF()
        x, y = self._pt
        m = _R_MM + 0.5
        return QRectF(x - m, y - _R_MM - _FLAG_H - 0.5, 2 * m + 3.5,
                      _FLAG_H + 2 * _R_MM + 1.0)

    def paint(self, painter, option, widget=None):
        if self._pt is None or render_state.output_rendering:
            return
        x, y = self._pt
        painter.setRenderHint(painter.RenderHint.Antialiasing, True)
        pen = QPen(_COLOR, 0.4)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(x, y), _R_MM, _R_MM)
        # Flag: pole up from the ring's top, pennant to the right.
        top = y - _R_MM - _FLAG_H
        painter.drawLine(QPointF(x, y - _R_MM), QPointF(x, top))
        painter.setBrush(QBrush(_COLOR))
        painter.drawPolygon(QPolygonF([QPointF(x, top), QPointF(x + 3.0, top + 0.9),
                                       QPointF(x, top + 1.8)]))
