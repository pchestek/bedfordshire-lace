"""Cloth figure element — a solid clothwork shape of arbitrary outline (Stage 19).

Bedfordshire leaves and petals are solid areas of cloth stitch in many shapes —
asymmetrical leaves, flower petals, etc. (Underwood Lessons 13–20).  Unlike the
tallies (fixed lens/rectangle) a cloth figure is drawn as an ARBITRARY closed
outline, filled solid, optionally carrying one or more veins.

Saved: the outline (waypoints + cusps) and the veins (each a polyline).
Derived (rebuilt in compute_geometry): the dense outline and the boundary pins.
"""
import math

from PySide6.QtCore import QRectF, QPointF, Qt
from PySide6.QtGui import QPen, QBrush, QColor, QPainterPath, QPainterPathStroker
from PySide6.QtWidgets import QGraphicsItem

from app.elements.base_element import LaceElement, _rot
from app.geometry.bezier import waypoints_to_bezier, dense_polyline
from app.constants import (TRAIL_LINE_WIDTH_MM, PINHOLE_RADIUS_MM, SELECTION_COLOR)
from app.thread_settings import pin_spacing_mm, pair_width_mm, plait_half_width_mm

_FILL = QColor(0, 0, 0, 28)          # faint on-screen clothwork fill


def _dense_outline(waypoints, cusps):
    if len(waypoints) < 3:
        return []
    segs = waypoints_to_bezier(waypoints, cusps, closed=True)
    if not segs:
        return []
    return dense_polyline(segs, step_mm=0.3)


def _perimeter_pins(dense):
    """Evenly-spaced pins around a closed dense polyline (one per pin-spacing)."""
    if len(dense) < 2:
        return []
    arcs = [0.0]
    for i in range(1, len(dense)):
        arcs.append(arcs[-1] + math.hypot(dense[i][0] - dense[i-1][0],
                                          dense[i][1] - dense[i-1][1]))
    total = arcs[-1]
    if total < pin_spacing_mm():
        return [tuple(dense[0])]
    n = max(1, int(round(total / pin_spacing_mm())))
    step = total / n
    pins = []
    j = 0
    for k in range(n):
        target = k * step
        while j < len(arcs) - 2 and arcs[j + 1] < target:
            j += 1
        seg = (arcs[j + 1] - arcs[j]) or 1.0
        t = (target - arcs[j]) / seg
        pins.append((dense[j][0] + t * (dense[j+1][0] - dense[j][0]),
                     dense[j][1] + t * (dense[j+1][1] - dense[j][1])))
    return pins


def _line_pins(polyline):
    """Pins along an OPEN polyline at pin-spacing (endpoints included)."""
    if len(polyline) < 2:
        return []
    arcs = [0.0]
    for i in range(1, len(polyline)):
        arcs.append(arcs[-1] + math.hypot(polyline[i][0] - polyline[i-1][0],
                                          polyline[i][1] - polyline[i-1][1]))
    total = arcs[-1]
    if total < 1e-6:
        return [tuple(polyline[0])]
    n = max(1, int(round(total / pin_spacing_mm())))
    step = total / n
    pins, j = [], 0
    for k in range(n + 1):                       # inclusive of the far endpoint
        target = k * step
        while j < len(arcs) - 2 and arcs[j + 1] < target:
            j += 1
        seg = (arcs[j + 1] - arcs[j]) or 1.0
        t = (target - arcs[j]) / seg
        pins.append((polyline[j][0] + t * (polyline[j+1][0] - polyline[j][0]),
                     polyline[j][1] + t * (polyline[j+1][1] - polyline[j][1])))
    return pins


def _norm_veins(veins):
    """Normalise veins to [{'points': [(x,y),…], 'kind': 'twist'|'pinned'}].

    A bare list of points (legacy / from the tool) defaults to 'pinned'."""
    out = []
    for v in (veins or []):
        if isinstance(v, dict):
            pts = [tuple(p) for p in v.get('points', [])]
            kind = v.get('kind', 'pinned')
        else:
            pts = [tuple(p) for p in v]
            kind = 'pinned'
        out.append({'points': pts, 'kind': 'twist' if kind == 'twist' else 'pinned'})
    return out


class ClothFigure(LaceElement):
    def __init__(self, waypoints, cusps=None, veins=None):
        super().__init__()
        self.element_type = 'cloth_figure'
        self.waypoints = [tuple(p) for p in waypoints]
        self.cusps = list(cusps) if cusps is not None else [False] * len(waypoints)
        self.veins = _norm_veins(veins)
        # Derived
        self.outline = []
        self.pins = []          # boundary pins (print)
        self.vein_pins = []     # pinned-vein pinholes (print)
        self.compute_geometry()

    def compute_geometry(self):
        self.outline = _dense_outline(self.waypoints, self.cusps)
        self.pins = _perimeter_pins(self.outline)
        self.vein_pins = []
        for v in self.veins:
            if v['kind'] == 'pinned':
                self.vein_pins.extend(_line_pins(v['points']))

    def contains_point(self, x, y):
        """Even-odd ray cast against the dense outline."""
        poly = self.outline
        if len(poly) < 3:
            return False
        inside = False
        n = len(poly)
        j = n - 1
        for i in range(n):
            xi, yi = poly[i]
            xj, yj = poly[j]
            if ((yi > y) != (yj > y)) and \
               (x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi):
                inside = not inside
            j = i
        return inside


class ClothFigureItem(QGraphicsItem):
    def __init__(self, figure: ClothFigure):
        super().__init__()
        self._fig = figure
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)
        self._build()

    def update_data(self, figure: ClothFigure):
        self.prepareGeometryChange()
        self._fig = figure
        self._build()
        self.update()

    @property
    def element(self):
        return self._fig

    def get_state(self):
        f = self._fig
        return {
            'type': 'cloth_figure',
            'waypoints': [tuple(p) for p in f.waypoints],
            'cusps': list(f.cusps),
            'veins': [{'points': [tuple(p) for p in v['points']],
                       'kind': v['kind']} for v in f.veins],
        }

    def set_state(self, state):
        f = self._fig
        f.waypoints = [tuple(p) for p in state['waypoints']]
        f.cusps = list(state['cusps'])
        f.veins = _norm_veins(state.get('veins', []))
        f.compute_geometry()
        self.prepareGeometryChange()
        self._build()
        self.update()

    def pin_positions(self):
        return list(self._fig.pins) + list(self._fig.vein_pins)

    def apply_rotation(self, cx, cy, c, s, orig):
        f = self._fig
        f.waypoints = [_rot(cx, cy, c, s, *p) for p in orig['waypoints']]
        f.veins = [{'points': [_rot(cx, cy, c, s, *p) for p in v['points']],
                    'kind': v['kind']} for v in orig['veins']]
        f.compute_geometry()
        self.prepareGeometryChange(); self._build(); self.update()

    def apply_scale(self, fx, fy, sx, sy, orig):
        f = self._fig
        f.waypoints = [(fx + (p[0]-fx)*sx, fy + (p[1]-fy)*sy)
                       for p in orig['waypoints']]
        f.veins = [{'points': [(fx + (p[0]-fx)*sx, fy + (p[1]-fy)*sy)
                                for p in v['points']], 'kind': v['kind']}
                   for v in orig['veins']]
        f.compute_geometry()
        self.prepareGeometryChange(); self._build(); self.update()

    def apply_move(self):
        dx, dy = self.pos().x(), self.pos().y()
        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            return
        f = self._fig
        f.waypoints = [(x+dx, y+dy) for x, y in f.waypoints]
        f.veins = [{'points': [(x+dx, y+dy) for x, y in v['points']],
                    'kind': v['kind']} for v in f.veins]
        f.compute_geometry()
        self.prepareGeometryChange(); self._build(); self.setPos(0.0, 0.0); self.update()

    # ------------------------------------------------------------------

    def _build(self):
        self._path = QPainterPath()
        o = self._fig.outline
        if len(o) >= 3:
            self._path.moveTo(o[0][0], o[0][1])
            for x, y in o[1:]:
                self._path.lineTo(x, y)
            self._path.closeSubpath()
        pts = list(self._fig.outline) + \
            [p for v in self._fig.veins for p in v['points']]
        if pts:
            xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
            m = PINHOLE_RADIUS_MM + TRAIL_LINE_WIDTH_MM + 1.0
            self._bounding_rect = QRectF(min(xs)-m, min(ys)-m,
                                         max(xs)-min(xs)+2*m, max(ys)-min(ys)+2*m)
        else:
            self._bounding_rect = QRectF()

    def boundingRect(self) -> QRectF:
        return self._bounding_rect

    def shape(self):
        """Hit area = stroked outline + veins + pin dots (NOT the filled
        interior), so the interior is click-through — a giant filled hit target
        otherwise shadows other tools and elements."""
        stroker = QPainterPathStroker()
        stroker.setWidth(TRAIL_LINE_WIDTH_MM + 2.0)
        hit = QPainterPath()
        if not self._path.isEmpty():
            hit.addPath(stroker.createStroke(self._path))
        for v in self._fig.veins:
            pts = v['points']
            if len(pts) >= 2:
                vp = QPainterPath()
                vp.moveTo(pts[0][0], pts[0][1])
                for x, y in pts[1:]:
                    vp.lineTo(x, y)
                hit.addPath(stroker.createStroke(vp))
        r = PINHOLE_RADIUS_MM + 0.8
        for x, y in list(self._fig.pins) + list(self._fig.vein_pins):
            hit.addEllipse(QPointF(x, y), r, r)
        return hit

    def paint(self, painter, option, widget=None):
        from app import render_state
        color = QColor(SELECTION_COLOR) if self.isSelected() else QColor("black")
        pen = QPen(color)
        pen.setWidthF(TRAIL_LINE_WIDTH_MM)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

        # Solid clothwork fill — on-screen only (a pricking prints pins + outline).
        if not render_state.output_rendering and not self._path.isEmpty():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(_FILL))
            painter.drawPath(self._path)

        # Outline.
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if not self._path.isEmpty():
            painter.drawPath(self._path)

        # Vein LINES are on-screen guides only (a pricking is holes, not lines).
        # A pinned vein additionally prints a row of pinholes (below); a twist
        # vein is a texture with no pins.  Draw pinned solid, twist dashed.
        if not render_state.output_rendering:
            for v in self._fig.veins:
                pts = v['points']
                if len(pts) < 2:
                    continue
                vpen = QPen(color)
                vpen.setWidthF(TRAIL_LINE_WIDTH_MM)
                vpen.setCapStyle(Qt.PenCapStyle.RoundCap)
                if v['kind'] == 'twist':
                    vpen.setStyle(Qt.PenStyle.DashLine)
                painter.setPen(vpen)
                path = QPainterPath()
                path.moveTo(pts[0][0], pts[0][1])
                for x, y in pts[1:]:
                    path.lineTo(x, y)
                painter.drawPath(path)

        # Boundary pins + pinned-vein pins — real pricking holes (print).
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(color))
        r = PINHOLE_RADIUS_MM
        for x, y in list(self._fig.pins) + list(self._fig.vein_pins):
            painter.drawEllipse(QPointF(x, y), r, r)
