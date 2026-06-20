"""Overlay that flags junction pair-count violations (Phase C, Milestone 1).

Draws a small red "!" badge at each junction the validator reports.  Always
visible on screen (a structural-error aid), but suppressed in print/export via
render_state.output_rendering.  Click-through (empty shape) so it never blocks
selecting elements underneath.
"""
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QPen, QBrush, QFont, QPainterPath
from PySide6.QtWidgets import QGraphicsItem

from app import render_state

_R_MM = 1.8


class JunctionWarningItem(QGraphicsItem):
    def __init__(self):
        super().__init__()
        self._warnings = []           # [{'x', 'y', 'message'}]
        self.setZValue(45)            # above thread layer (10), below selection (50)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)

    def set_warnings(self, warnings):
        self.prepareGeometryChange()
        self._warnings = list(warnings)
        self.update()

    def shape(self):
        return QPainterPath()          # click-through

    def boundingRect(self) -> QRectF:
        if not self._warnings:
            return QRectF()
        xs = [w['x'] for w in self._warnings]
        ys = [w['y'] for w in self._warnings]
        m = _R_MM + 1.0
        return QRectF(min(xs) - m, min(ys) - m,
                      max(xs) - min(xs) + 2 * m, max(ys) - min(ys) + 2 * m)

    def paint(self, painter, option, widget=None):
        if render_state.output_rendering or not self._warnings:
            return
        painter.setRenderHint(painter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(QColor('#7a0014'), 0.3))
        painter.setBrush(QBrush(QColor(220, 0, 32, 235)))
        for w in self._warnings:
            painter.drawEllipse(QPointF(w['x'], w['y']), _R_MM, _R_MM)

        font = QFont()
        font.setPixelSize(3)           # ~3 mm at scene scale
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QPen(QColor('white')))
        for w in self._warnings:
            r = QRectF(w['x'] - _R_MM, w['y'] - _R_MM, 2 * _R_MM, 2 * _R_MM)
            painter.drawText(r, Qt.AlignmentFlag.AlignCenter, '!')
