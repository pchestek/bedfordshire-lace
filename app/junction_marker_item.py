"""Overlay that draws the user's explicit merge/split junction markers
(Phase C, Milestone 2).

A *junction marker* is a document-level point (see canvas._junction_markers)
that the user drops where trail ends meet, telling the tracer "the trail ends
here form a real junction" (a merge or a split — the trails' ▶ directions
decide which).  Unlike connectors, trails never auto-junction (decision 1), so
this marker is the explicit opt-in.

Rendered as a small hollow diamond.  Always visible on screen but suppressed in
print/export via render_state.output_rendering, and click-through so it never
blocks selecting elements underneath.
"""
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QPen, QPainterPath
from PySide6.QtWidgets import QGraphicsItem

from app import render_state

_R_MM = 1.6                      # half-diagonal of the diamond


class JunctionMarkerItem(QGraphicsItem):
    def __init__(self):
        super().__init__()
        self._markers = []           # [{'x', 'y'}]
        self.setZValue(46)           # above warnings (45), below selection (50)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)

    def set_markers(self, markers):
        self.prepareGeometryChange()
        self._markers = [dict(m) for m in markers]
        self.update()

    def shape(self):
        return QPainterPath()        # click-through

    def boundingRect(self) -> QRectF:
        if not self._markers:
            return QRectF()
        xs = [m['x'] for m in self._markers]
        ys = [m['y'] for m in self._markers]
        m = _R_MM + 1.0
        return QRectF(min(xs) - m, min(ys) - m,
                      max(xs) - min(xs) + 2 * m, max(ys) - min(ys) + 2 * m)

    def paint(self, painter, option, widget=None):
        if render_state.output_rendering:
            return
        painter.setRenderHint(painter.RenderHint.Antialiasing, True)
        pen = QPen(QColor('#7a3cb0'), 0.4)     # purple, distinct from the red badge
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for m in self._markers:
            x, y = m['x'], m['y']
            path = QPainterPath()
            path.moveTo(x, y - _R_MM)
            path.lineTo(x + _R_MM, y)
            path.lineTo(x, y + _R_MM)
            path.lineTo(x - _R_MM, y)
            path.closeSubpath()
            painter.drawPath(path)
