"""Qt graphics item that renders the Phase B thread layer."""
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QPen, QColor, QPainterPath
from PySide6.QtWidgets import QGraphicsItem

_LINE_WIDTH_MM = 0.4
_ALPHA = 0.65
_MARGIN_MM = 1.0


class ThreadLayerItem(QGraphicsItem):
    """Draws all pair-path polylines as a single overlay item.

    Sits at z=10 (above lace elements at z=0, below SelectionOverlay at z=50).
    Not selectable or movable; invisible by default.
    Follows item visibility for print/export — visible means it prints.
    """

    def __init__(self):
        super().__init__()
        self._paths = []   # list of PairPath from thread_tracer
        self.setZValue(10)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)
        self.setVisible(False)

    def set_paths(self, paths):
        self.prepareGeometryChange()
        self._paths = paths
        self.update()

    def boundingRect(self) -> QRectF:
        if not self._paths:
            return QRectF()
        all_pts = [pt for p in self._paths for pt in p.points]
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
