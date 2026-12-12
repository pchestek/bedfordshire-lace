"""Overlay that shows each trail's pair count near its start (Phase C, M2 aid).

A trail's pair count is otherwise invisible after drawing: the "Starting pairs"
spinner is only the drawing default for the *next* trail, not a readout of an
existing one.  That matters most at a merge, where the output trail's count is
**auto-set** (C = A + B, see canvas.recompute_merge_pairs) and the user never
types it — so without this label there is no way to confirm the merge fired.

Draws the effective pair count (the auto-set value when a merge set one, else
the trail's own `starting_pairs`) as a small number just inside each trail's
start.  Always visible on screen but suppressed in print/export via
render_state.output_rendering, and click-through so it never blocks selection.
"""
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QPen, QBrush, QFont, QPainterPath
from PySide6.QtWidgets import QGraphicsItem

from app import render_state
from app.text_path import fill_text_centered

_H_MM = 3.4                       # label pill height
_PIX = 3                          # ~3 mm text at scene scale


class TrailPairCountItem(QGraphicsItem):
    def __init__(self):
        super().__init__()
        self._labels = []             # [{'x', 'y', 'count'}]
        self.setZValue(47)            # above markers (46), below selection (50)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)

    def set_labels(self, labels):
        self.prepareGeometryChange()
        self._labels = [dict(l) for l in labels]
        self.update()

    def shape(self):
        return QPainterPath()          # click-through

    def _rect(self, l):
        txt = str(l['count'])
        w = 2.2 + 1.5 * len(txt.replace(' ', '')) + 0.7 * txt.count(' ')
        return QRectF(l['x'] - w / 2, l['y'] - _H_MM / 2, w, _H_MM)

    def boundingRect(self) -> QRectF:
        if not self._labels:
            return QRectF()
        rects = [self._rect(l) for l in self._labels]
        left = min(r.left() for r in rects)
        top = min(r.top() for r in rects)
        right = max(r.right() for r in rects)
        bottom = max(r.bottom() for r in rects)
        m = 1.0
        return QRectF(left - m, top - m,
                      right - left + 2 * m, bottom - top + 2 * m)

    def paint(self, painter, option, widget=None):
        if render_state.output_rendering or not self._labels:
            return
        painter.setRenderHint(painter.RenderHint.Antialiasing, True)

        font = QFont()
        font.setPixelSize(_PIX)
        font.setBold(True)
        painter.setFont(font)

        for l in self._labels:
            r = self._rect(l)
            painter.setPen(QPen(QColor('#2f7d32'), 0.25))       # green, distinct
            painter.setBrush(QBrush(QColor(255, 255, 255, 225)))
            painter.drawRoundedRect(r, 1.0, 1.0)
            # Draw the number as filled glyph OUTLINES (a QPainterPath), not
            # rasterised glyphs — rasterising text under the scene's zoom
            # transform can crash Qt/FreeType ("render glyph failed").
            fill_text_centered(painter, font, str(l['count']), r,
                               QColor('#1b5e20'))
