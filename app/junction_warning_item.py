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
from app.text_path import fill_text_centered

_R_MM = 1.8
_FLASH_R_MM = 4.5             # highlight ring shown when a warning is clicked


class JunctionWarningItem(QGraphicsItem):
    def __init__(self):
        super().__init__()
        self._warnings = []           # [{'x', 'y', 'message'}]
        self._flash = None            # (x, y) of a momentarily-highlighted junction
        self.setZValue(45)            # above thread layer (10), below selection (50)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)

    def set_warnings(self, warnings):
        self.prepareGeometryChange()
        self._warnings = list(warnings)
        self.update()

    def set_flash(self, pos):
        """Show (pos=(x,y)) or hide (pos=None) the click highlight ring."""
        self.prepareGeometryChange()
        self._flash = pos
        self.update()

    def shape(self):
        return QPainterPath()          # click-through

    def boundingRect(self) -> QRectF:
        pts = [(w['x'], w['y']) for w in self._warnings]
        if self._flash is not None:
            pts.append(self._flash)
        if not pts:
            return QRectF()
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        m = _FLASH_R_MM + 1.0
        return QRectF(min(xs) - m, min(ys) - m,
                      max(xs) - min(xs) + 2 * m, max(ys) - min(ys) + 2 * m)

    def paint(self, painter, option, widget=None):
        if render_state.output_rendering:
            return
        painter.setRenderHint(painter.RenderHint.Antialiasing, True)

        if self._flash is not None:
            pen = QPen(QColor('#00a8ff'), 0.9)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(*self._flash), _FLASH_R_MM, _FLASH_R_MM)

        if not self._warnings:
            return
        painter.setPen(QPen(QColor('#7a0014'), 0.3))
        painter.setBrush(QBrush(QColor(220, 0, 32, 235)))
        for w in self._warnings:
            painter.drawEllipse(QPointF(w['x'], w['y']), _R_MM, _R_MM)

        font = QFont()
        font.setPixelSize(3)           # ~3 mm at scene scale
        font.setBold(True)
        for w in self._warnings:
            r = QRectF(w['x'] - _R_MM, w['y'] - _R_MM, 2 * _R_MM, 2 * _R_MM)
            # Filled outline, not a rasterised glyph — see app/text_path.py.
            fill_text_centered(painter, font, '!', r, QColor('white'))
