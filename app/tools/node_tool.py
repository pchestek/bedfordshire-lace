"""Node tool — edit trail waypoints after placement."""
import math

from PySide6.QtCore import Qt, QRectF, QPointF, QTimer
from PySide6.QtGui import QPen, QBrush, QColor, QPainterPath
from PySide6.QtWidgets import QGraphicsItem

from app.tools.base_tool import BaseTool
from app.constants import SELECTION_COLOR

_HANDLE_HALF = 1.5   # handle half-size in mm; each handle is 3 mm × 3 mm total
_END_R = 1.3         # radius of a tally/plait end handle (mm)
_END_GROUP_MM = 0.05 # ends this close together form one junction handle
_END_SNAP_MM = 1.5   # dropping a junction this close to a pin snaps onto it


def _pt_seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    if L2 < 1e-12:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


class NodeHandle(QGraphicsItem):
    """Square (smooth) or diamond (cusp) handle for one trail waypoint."""

    def __init__(self, trail, trail_item, wp_idx: int):
        super().__init__()
        self._trail      = trail
        self._trail_item = trail_item
        self._wp_idx     = wp_idx
        self._is_cusp    = trail.cusps[wp_idx]
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setZValue(10)
        x, y = trail.waypoints[wp_idx]
        self.setPos(x, y)

    def boundingRect(self) -> QRectF:
        h = _HANDLE_HALF
        return QRectF(-h, -h, 2 * h, 2 * h)

    def shape(self):
        h = _HANDLE_HALF
        path = QPainterPath()
        if self._is_cusp:
            path.moveTo(0, -h)
            path.lineTo(h, 0)
            path.lineTo(0, h)
            path.lineTo(-h, 0)
            path.closeSubpath()
        else:
            path.addRect(-h, -h, 2 * h, 2 * h)
        return path

    def paint(self, painter, option, widget=None):
        h = _HANDLE_HALF
        fill = QColor(SELECTION_COLOR) if self.isSelected() else QColor("white")
        pen = QPen(QColor("#303030"))
        pen.setWidthF(0.25)
        painter.setPen(pen)
        painter.setBrush(QBrush(fill))
        if self._is_cusp:
            path = QPainterPath()
            path.moveTo(0, -h)
            path.lineTo(h, 0)
            path.lineTo(0, h)
            path.lineTo(-h, 0)
            path.closeSubpath()
            painter.drawPath(path)
        else:
            painter.drawRect(QRectF(-h, -h, 2 * h, 2 * h))

    def sync_cusp(self):
        """Refresh cusp flag and repaint after an external toggle."""
        self._is_cusp = self._trail.cusps[self._wp_idx]
        self.update()


class EndHandle(QGraphicsItem):
    """Round handle at a point where tally/plait ends meet (or a single free
    end).  Dragging it moves every end at that point together; each piece's
    other end stays where it is."""

    def __init__(self, members, x, y):
        super().__init__()
        self.members = members          # [(item, state_key)]
        self.setZValue(11)
        self.setPos(x, y)

    def boundingRect(self) -> QRectF:
        r = _END_R + 0.3
        return QRectF(-r, -r, 2 * r, 2 * r)

    def shape(self):
        path = QPainterPath()
        path.addEllipse(QPointF(0, 0), _END_R, _END_R)
        return path

    def paint(self, painter, option, widget=None):
        pen = QPen(QColor("#d07020"))
        pen.setWidthF(0.3)
        painter.setPen(pen)
        painter.setBrush(QBrush(QColor(255, 255, 255, 200)))
        painter.drawEllipse(QPointF(0, 0), _END_R, _END_R)
        painter.setBrush(QBrush(QColor("#d07020")))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(0, 0), 0.35, 0.35)


class NodeTool(BaseTool):
    """
    Edit trail waypoints.

    - Drag a handle to reshape the trail live.
    - Shift+click a handle to toggle smooth ↔ cusp.
    - Click on a trail path (not a handle) to insert a new waypoint there.
    - Delete / Backspace removes the selected waypoint (min 2 must remain).
    - Escape cancels any in-progress drag and deselects all handles.
    """

    def __init__(self, canvas):
        super().__init__(canvas)
        self._handles: list = []
        self._drag_handle = None
        self._drag_scene_start: QPointF | None = None
        self._drag_start_wp: tuple | None = None
        self._drag_before_states = None  # captured at drag start
        # Junction (tally/plait end) dragging
        self._end_handles: list = []
        self._jdrag = None               # EndHandle being dragged
        self._jstart = None           # (x, y) of the junction at drag start
        self._end_snap_ring = None
        # Drag coalescing: the pen sends far more move events than a trail
        # can be recomputed for.  Each move only records the latest target;
        # one recompute runs when the event queue is idle, using whatever the
        # newest position is by then.  Keeps the drag in step with the pen.
        self._pending_pos = None
        self._flush_timer = QTimer()
        self._flush_timer.setSingleShot(True)
        self._flush_timer.setInterval(0)
        self._flush_timer.timeout.connect(self._flush_drag)

    # ------------------------------------------------------------------
    # Tool lifecycle
    # ------------------------------------------------------------------

    def activate(self):
        self._canvas.setCursor(Qt.CursorShape.ArrowCursor)
        self._canvas.scene().clearSelection()
        self._build_handles()

    def deactivate(self):
        if self._jdrag is not None:          # switched tool mid-drag: undo it
            self._move_end_group(self._jdrag, *self._jstart)
            self._show_end_snap(None)
            self._jdrag = None
            self._drag_before_states = None
        self._end_drag()
        self._remove_handles()

    def cancel(self):
        if self._jdrag is not None:
            self._move_end_group(self._jdrag, *self._jstart)
            self._show_end_snap(None)
            self._jdrag = None
            self._drag_before_states = None
        self._end_drag()
        for h in self._handles:
            h.setSelected(False)

    # ------------------------------------------------------------------
    # Mouse events
    # ------------------------------------------------------------------

    def mouse_press(self, scene_pos, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return

        eh = self._end_handle_at(scene_pos)
        if eh is not None and not (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self._drag_before_states = self._capture_all_states()
            self._jdrag = eh
            self._jstart = (eh.pos().x(), eh.pos().y())
            self._drag_scene_start = QPointF(scene_pos)
            return

        handle = self._handle_at(scene_pos)

        if handle is not None:
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                # Toggle smooth ↔ cusp
                before = self._capture_all_states()
                handle._trail.cusps[handle._wp_idx] = not handle._trail.cusps[handle._wp_idx]
                handle.sync_cusp()
                self._recompute_item(handle._trail_item)
                self._push_changes_since(before, "Toggle cusp")
            else:
                # Begin drag — snapshot everything before any movement
                self._drag_before_states = self._capture_all_states()
                self._canvas.scene().clearSelection()
                handle.setSelected(True)
                self._drag_handle      = handle
                self._drag_scene_start = QPointF(scene_pos)
                self._drag_start_wp    = handle._trail.waypoints[handle._wp_idx]
            return

        # No handle hit — check for trail / cloth-figure body click (insert node)
        edit_item = self._editable_item_at(scene_pos)
        if edit_item is not None:
            before = self._capture_all_states()
            self._insert_waypoint(edit_item, scene_pos.x(), scene_pos.y())
            self._push_changes_since(before, "Insert waypoint")
            return

        # Empty space — clear selection
        self._canvas.scene().clearSelection()

    def mouse_move(self, scene_pos, event):
        if self._jdrag is not None:
            x = self._jstart[0] + scene_pos.x() - self._drag_scene_start.x()
            y = self._jstart[1] + scene_pos.y() - self._drag_scene_start.y()
            self._move_end_group(self._jdrag, x, y)
            self._show_end_snap(self._end_snap_target(self._jdrag, x, y))
            return
        if self._drag_handle is None:
            return
        dx = scene_pos.x() - self._drag_scene_start.x()
        dy = scene_pos.y() - self._drag_scene_start.y()
        ox, oy = self._drag_start_wp
        new_x, new_y = ox + dx, oy + dy
        # The handle follows the pen at once (cheap); the trail catches up.
        self._drag_handle.setPos(new_x, new_y)
        self._pending_pos = (new_x, new_y)
        if not self._flush_timer.isActive():
            self._flush_timer.start()

    def _flush_drag(self):
        """Apply the newest pending drag position (one trail recompute)."""
        h = self._drag_handle
        pos = self._pending_pos
        self._pending_pos = None
        if h is None or pos is None:
            return
        h._trail.waypoints[h._wp_idx] = pos
        self._recompute_item(h._trail_item)

    def mouse_release(self, scene_pos, event):
        if self._jdrag is not None:
            h = self._jdrag
            x, y = h.pos().x(), h.pos().y()
            snap = self._end_snap_target(h, x, y)
            if snap is not None:
                self._move_end_group(h, *snap)
            self._show_end_snap(None)
            before = self._drag_before_states
            self._jdrag = None
            self._drag_before_states = None
            if before is not None:
                self._push_changes_since(before, "Move junction")
            return
        if self._drag_handle is not None:
            self.mouse_move(scene_pos, event)     # land exactly at release point
            self._flush_timer.stop()
            self._flush_drag()
        if self._drag_handle is not None and self._drag_before_states is not None:
            self._push_changes_since(self._drag_before_states, "Move waypoint")
        self._drag_before_states = None
        self._end_drag()

    def mouse_double_click(self, scene_pos, event):
        pass

    # ------------------------------------------------------------------
    # Key events
    # ------------------------------------------------------------------

    def key_press(self, event):
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            before = self._capture_all_states()
            self._delete_selected()
            self._push_changes_since(before, "Delete waypoint")
            event.accept()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _build_handles(self):
        self._build_end_handles()
        from app.elements.cloth_figure import ClothFigure
        for trail, trail_item in self._canvas.trails():
            for i in range(len(trail.waypoints)):
                h = NodeHandle(trail, trail_item, i)
                self._canvas.scene().addItem(h)
                self._handles.append(h)
        # Cloth figures share the waypoints/cusps interface, so the same handle
        # drives them (drag to reshape, Shift+click to toggle cusp).
        for elem, item in self._canvas._elements:
            if isinstance(elem, ClothFigure):
                for i in range(len(elem.waypoints)):
                    h = NodeHandle(elem, item, i)
                    self._canvas.scene().addItem(h)
                    self._handles.append(h)

    def _remove_handles(self):
        for h in self._handles:
            self._canvas.scene().removeItem(h)
        self._handles.clear()
        for h in self._end_handles:
            self._canvas.scene().removeItem(h)
        self._end_handles.clear()

    def _build_end_handles(self):
        """One EndHandle per point where tally/plait ends sit."""
        groups = []                      # [[x, y, members]]
        keys = self._canvas._CONNECTOR_END_KEYS
        for elem, item in self._canvas._elements:
            ks = keys.get(getattr(elem, 'element_type', None))
            if not ks:
                continue
            st = item.get_state()
            for k in ks:
                x, y = st[k]
                for g in groups:
                    if math.hypot(g[0] - x, g[1] - y) <= _END_GROUP_MM:
                        g[2].append((item, k))
                        break
                else:
                    groups.append([float(x), float(y), [(item, k)]])
        for x, y, members in groups:
            h = EndHandle(members, x, y)
            self._canvas.scene().addItem(h)
            self._end_handles.append(h)

    def _end_handle_at(self, scene_pos):
        items = self._canvas.scene().items(
            scene_pos, Qt.ItemSelectionMode.IntersectsItemShape,
            Qt.SortOrder.DescendingOrder, self._canvas.transform())
        for item in items:
            if isinstance(item, EndHandle):
                return item
        return None

    def _move_end_group(self, h, x, y):
        for item, k in h.members:
            st = item.get_state()
            st[k] = (x, y)
            item.set_state(st)
        h.setPos(x, y)

    def _end_snap_target(self, h, x, y):
        """Nearest pin (not one of the dragged ends) within _END_SNAP_MM."""
        best, best_d = None, _END_SNAP_MM
        for px, py in self._canvas.all_pin_positions():
            if math.hypot(px - h.pos().x(), py - h.pos().y()) < 1e-6:
                continue                 # the dragged ends' own pin
            d = math.hypot(px - x, py - y)
            if d < best_d:
                best_d, best = d, (px, py)
        return best

    def _show_end_snap(self, pt):
        from PySide6.QtWidgets import QGraphicsEllipseItem
        if pt is None:
            if self._end_snap_ring is not None:
                self._canvas.scene().removeItem(self._end_snap_ring)
                self._end_snap_ring = None
            return
        r = 1.6
        if self._end_snap_ring is None:
            pen = QPen(QColor("#d07020"))
            pen.setCosmetic(True)
            pen.setWidth(2)
            self._end_snap_ring = QGraphicsEllipseItem()
            self._end_snap_ring.setPen(pen)
            self._end_snap_ring.setZValue(60)
            self._canvas.scene().addItem(self._end_snap_ring)
        self._end_snap_ring.setRect(pt[0] - r, pt[1] - r, 2 * r, 2 * r)

    def _rebuild_handles_for(self, item):
        """Remove and recreate all handles for one element (after insert/delete)."""
        remaining = []
        for h in self._handles:
            if h._trail_item is item:
                self._canvas.scene().removeItem(h)
            else:
                remaining.append(h)
        self._handles = remaining

        elem = item.element
        for i in range(len(elem.waypoints)):
            h = NodeHandle(elem, item, i)
            self._canvas.scene().addItem(h)
            self._handles.append(h)

    def _handle_at(self, scene_pos):
        items = self._canvas.scene().items(
            scene_pos,
            Qt.ItemSelectionMode.IntersectsItemShape,
            Qt.SortOrder.DescendingOrder,
            self._canvas.transform(),
        )
        for item in items:
            if isinstance(item, NodeHandle):
                return item
        return None

    def _editable_item_at(self, scene_pos):
        from app.elements.trail import TrailItem
        from app.elements.cloth_figure import ClothFigure
        # Trails: their stroked-edge shape() hit-tests reliably.
        items = self._canvas.scene().items(
            scene_pos,
            Qt.ItemSelectionMode.IntersectsItemShape,
            Qt.SortOrder.DescendingOrder,
            self._canvas.transform(),
        )
        for item in items:
            if isinstance(item, TrailItem):
                return item
        # Cloth figures: hit-test by distance to the outline polyline (contains()
        # of a stroked *closed* path is unreliable).
        x, y = scene_pos.x(), scene_pos.y()
        best, best_d = None, 2.0                      # mm click tolerance
        for elem, item in self._canvas._elements:
            if not isinstance(elem, ClothFigure):
                continue
            o = elem.outline
            for i in range(len(o)):
                d = _pt_seg_dist(x, y, o[i-1][0], o[i-1][1], o[i][0], o[i][1])
                if d < best_d:
                    best_d, best = d, item
        return best

    def _recompute_trail(self, trail_item):
        old_pins = [(p['x'], p['y']) for p in trail_item._trail.pin_positions]
        trail_item._trail.compute_geometry()
        trail_item.prepareGeometryChange()
        trail_item._build_paths()
        trail_item.update()
        new_pins = [(p['x'], p['y']) for p in trail_item._trail.pin_positions]
        if old_pins and new_pins:
            self._update_connected_elements(old_pins, new_pins)

    def _update_connected_elements(self, old_pins, new_pins):
        """
        After a trail reshapes, move plait/leaf tally endpoints that were
        snapped to old pin positions to the nearest corresponding new pin.
        """
        from app.elements.plait import PlaitItem
        from app.elements.leaf_tally import LeafTallyItem

        _SNAP = 0.15  # mm — same threshold as select-tool connected-element movement

        def nearest(ox, oy):
            best_d, best = float('inf'), None
            for nx, ny in new_pins:
                d = math.hypot(nx - ox, ny - oy)
                if d < best_d:
                    best_d, best = d, (nx, ny)
            return best

        for item in self._canvas.scene().items():
            if isinstance(item, PlaitItem):
                p = item._plait
                changed = False
                sx, sy = p.start
                for ox, oy in old_pins:
                    if math.hypot(sx - ox, sy - oy) < _SNAP:
                        new = nearest(ox, oy)
                        if new:
                            p.start = new
                            changed = True
                        break
                ex, ey = p.end
                for ox, oy in old_pins:
                    if math.hypot(ex - ox, ey - oy) < _SNAP:
                        new = nearest(ox, oy)
                        if new:
                            p.end = new
                            changed = True
                        break
                if changed:
                    item.prepareGeometryChange()
                    item.update()

            elif isinstance(item, LeafTallyItem):
                lf = item._leaf
                changed = False
                x1, y1 = lf.pin1
                for ox, oy in old_pins:
                    if math.hypot(x1 - ox, y1 - oy) < _SNAP:
                        new = nearest(ox, oy)
                        if new:
                            lf.pin1 = new
                            changed = True
                        break
                x2, y2 = lf.pin2
                for ox, oy in old_pins:
                    if math.hypot(x2 - ox, y2 - oy) < _SNAP:
                        new = nearest(ox, oy)
                        if new:
                            lf.pin2 = new
                            changed = True
                        break
                if changed:
                    item.prepareGeometryChange()
                    item._build()
                    item.update()

    def _recompute_item(self, item):
        """Rebuild geometry after a waypoint move — trails keep their special
        pin/worker recompute; other waypoint elements (cloth figures) just
        recompute their own geometry."""
        from app.elements.trail import TrailItem
        if isinstance(item, TrailItem):
            self._recompute_trail(item)
        else:
            elem = item.element
            elem.compute_geometry()
            item.update_data(elem)

    def _insert_waypoint(self, item, cx, cy):
        """Insert a new smooth waypoint at (cx, cy) on the nearest bezier segment.

        Works for trails and cloth figures (a cloth figure outline is always
        closed)."""
        from app.geometry.bezier import waypoints_to_bezier, bezier_point
        elem = item.element
        closed = getattr(elem, 'closed', True)
        segs = waypoints_to_bezier(elem.waypoints, elem.cusps, closed)
        if not segs:
            return

        best_dist = float('inf')
        best_seg = 0
        for seg_idx, seg in enumerate(segs):
            for k in range(21):
                p = bezier_point(seg, k / 20.0)
                d = math.hypot(float(p[0]) - cx, float(p[1]) - cy)
                if d < best_dist:
                    best_dist = d
                    best_seg = seg_idx

        elem.waypoints.insert(best_seg + 1, (cx, cy))
        elem.cusps.insert(best_seg + 1, False)
        self._recompute_item(item)
        self._rebuild_handles_for(item)

    def _delete_selected(self):
        """Delete selected waypoints (min 2 for a trail, 3 for a closed cloth
        figure outline)."""
        from app.elements.cloth_figure import ClothFigureItem
        selected = [h for h in self._handles if h.isSelected()]
        if not selected:
            return

        by_item: dict = {}
        for h in selected:
            by_item.setdefault(h._trail_item, []).append(h._wp_idx)

        for item, indices in by_item.items():
            elem = item.element
            minpts = 3 if isinstance(item, ClothFigureItem) else 2
            for idx in sorted(indices, reverse=True):
                if len(elem.waypoints) <= minpts:
                    break
                elem.waypoints.pop(idx)
                elem.cusps.pop(idx)
            self._recompute_item(item)
            self._rebuild_handles_for(item)

    def _capture_all_states(self):
        from app.undo_commands import capture_state
        return {i: capture_state(i)
                for i in self._canvas.scene().items()
                if hasattr(i, 'apply_move')}

    def _push_changes_since(self, before, description):
        from app.undo_commands import capture_state, EditElementsCommand
        changes = []
        for item, bstate in before.items():
            astate = capture_state(item)
            if bstate != astate:
                changes.append((item, bstate, astate))
        if changes:
            self._canvas.undo_stack().push(EditElementsCommand(changes, description))

    def _end_drag(self):
        self._flush_timer.stop()
        self._pending_pos      = None
        self._drag_handle      = None
        self._drag_scene_start = None
        self._drag_start_wp    = None
