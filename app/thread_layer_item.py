"""Qt graphics item that renders the Phase B thread layer."""
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QPen, QColor, QPainterPath
from PySide6.QtWidgets import QGraphicsItem

_LINE_WIDTH_MM = 0.4
_ALPHA = 0.65
_MARGIN_MM = 1.0
_TIE_HALF_MM = 0.6      # half the size of a tie-off ✕
_TIE_LINE_MM = 0.35


class ThreadLayerItem(QGraphicsItem):
    """Draws all pair-path polylines as a single overlay item.

    Sits at z=10 (above lace elements at z=0, below SelectionOverlay at z=50).
    Not selectable or movable; invisible by default.
    Follows item visibility for print/export — visible means it prints.
    Also draws a ✕ in the pair's colour where a pair is tied off (thrown out
    of a trail by a `−` in the Pair Flow tool).
    """

    def __init__(self):
        super().__init__()
        self._paths = []   # list of PairPath from thread_tracer
        self._tie_offs = []  # list of TieOff from thread_tracer
        self.setZValue(10)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)
        self.setVisible(False)

    def set_paths(self, paths, tie_offs=()):
        self.prepareGeometryChange()
        self._paths = paths
        self._tie_offs = list(tie_offs)
        self.update()

    def boundingRect(self) -> QRectF:
        all_pts = [pt for p in self._paths for pt in p.points]
        all_pts += [(t.x, t.y) for t in self._tie_offs]
        if not all_pts:
            return QRectF()
        xs = [p[0] for p in all_pts]
        ys = [p[1] for p in all_pts]
        m = _MARGIN_MM
        return QRectF(min(xs) - m, min(ys) - m,
                      max(xs) - min(xs) + 2 * m,
                      max(ys) - min(ys) + 2 * m)

    def shape(self):
        # Empty shape so mouse events pass through to lace elements below.
        return QPainterPath()

    def paint(self, painter, option, widget=None):
        for pair_path in self._paths:
            if len(pair_path.points) < 2:
                continue
            color = QColor(pair_path.color)
            color.setAlphaF(_ALPHA)
            pen = QPen(color)
            pen.setWidthF(_LINE_WIDTH_MM)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            path = QPainterPath()
            path.moveTo(pair_path.points[0][0], pair_path.points[0][1])
            for x, y in pair_path.points[1:]:
                path.lineTo(x, y)
            painter.drawPath(path)
        h = _TIE_HALF_MM
        for t in self._tie_offs:
            # A white edge under the coloured ✕ keeps it readable over the
            # trail's worker lines and pins, on screen and on paper.
            for color, width in (("#ffffff", _TIE_LINE_MM * 2.2),
                                 (t.color, _TIE_LINE_MM)):
                pen = QPen(QColor(color))
                pen.setWidthF(width)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                painter.drawLine(QPointF(t.x - h, t.y - h), QPointF(t.x + h, t.y + h))
                painter.drawLine(QPointF(t.x - h, t.y + h), QPointF(t.x + h, t.y - h))
