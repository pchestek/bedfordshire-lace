"""Trail drawing tool."""
import math

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QPen, QColor, QBrush
from PySide6.QtWidgets import QGraphicsLineItem, QGraphicsEllipseItem

from app.tools.base_tool import BaseTool
from app.elements.trail import Trail, TrailItem
from app.constants import SNAP_RADIUS_MM, PINHOLE_RADIUS_MM

# Cursor must be at least this far from the first waypoint before the
# live preview appears (prevents degenerate geometry on first click).
_MIN_PREVIEW_MM = 2.0

# Minimum cursor movement to trigger a preview refresh (performance throttle).
_MIN_MOVE_MM = 0.4


class TrailTool(BaseTool):
    """
    Click to add waypoints; Shift+click for a sharp corner (cusp).
    Double-click to finish an open trail.
    Click within snap distance of the first waypoint to close the trail.

    Snap indicators:
      Blue circle  — close-trail snap (cursor near first waypoint).
      Amber circle — endpoint pinhole snap (cursor near a trail-end pin).
    """

    def __init__(self, canvas):
        super().__init__(canvas)
        self._waypoints      = []    # list of (x, y)
        self._cusps          = []    # list of bool, parallel to _waypoints
        self._preview_item   = None  # TrailItem for live preview
        self._rubber_item    = None  # dashed line from last pt to cursor
        self._indicator_item = None  # snap indicator circle
        self._starting_pairs = 3
        self._last_cursor    = None  # for throttling

    # ------------------------------------------------------------------
    # Tool lifecycle
    # ------------------------------------------------------------------

    def activate(self):
        self._canvas.setCursor(Qt.CursorShape.CrossCursor)

    def deactivate(self):
        self._clear_all()
        self._waypoints  = []
        self._cusps      = []
        self._last_cursor = None
        self._canvas.setCursor(Qt.CursorShape.ArrowCursor)

    def cancel(self):
        self._clear_all()
        self._waypoints  = []
        self._cusps      = []
        self._last_cursor = None

    def set_starting_pairs(self, n: int):
        self._starting_pairs = max(3, n)

    # ------------------------------------------------------------------
    # Mouse events
    # ------------------------------------------------------------------

    def mouse_press(self, scene_pos: QPointF, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        cx, cy = scene_pos.x(), scene_pos.y()
        is_cusp = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)

        # Close the trail if clicking within snap distance of first waypoint
        if len(self._waypoints) >= 2:
            fx, fy = self._waypoints[0]
            if math.hypot(cx - fx, cy - fy) <= SNAP_RADIUS_MM:
                self._finalize(closed=True)
                return

        # Snap to a nearby finalized trail endpoint so connections are exact.
        snapped = self._find_end_snap(cx, cy)
        if snapped:
            cx, cy = snapped

        self._waypoints.append((cx, cy))
        self._cusps.append(is_cusp)
        self._last_cursor = (cx, cy)
        self._update_preview(cx, cy)

    def mouse_move(self, scene_pos: QPointF, event) -> None:
        if not self._waypoints:
            return
        cx, cy = scene_pos.x(), scene_pos.y()

        # Throttle updates
        if self._last_cursor is not None:
            if math.hypot(cx - self._last_cursor[0],
                          cy - self._last_cursor[1]) < _MIN_MOVE_MM:
                return
        self._last_cursor = (cx, cy)
        self._update_preview(cx, cy)

    def mouse_release(self, scene_pos: QPointF, event) -> None:
        pass

    def mouse_double_click(self, scene_pos: QPointF, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        # Qt fires a spurious mousePressEvent before mouseDoubleClickEvent.
        # Pop the waypoint it added only if it is a near-duplicate of the
        # previous waypoint (user double-clicked in the same spot to confirm).
        # If the double-click moved to a genuinely new position, keep it so
        # the trail ends at that position.
        _DUPLICATE_DIST_MM = 1.0
        if len(self._waypoints) >= 2:
            px, py = self._waypoints[-1]
            prev_x, prev_y = self._waypoints[-2]
            if math.hypot(px - prev_x, py - prev_y) < _DUPLICATE_DIST_MM:
                self._waypoints.pop()
                self._cusps.pop()
        elif self._waypoints:
            # Only one waypoint (trail of zero length) — always pop.
            self._waypoints.pop()
            self._cusps.pop()
        self._finalize(closed=False)

    # ------------------------------------------------------------------
    # Preview update
    # ------------------------------------------------------------------

    def _update_preview(self, cx: float, cy: float):
        scene = self._canvas.scene()

        # ── Close-trail detection ──────────────────────────────────────
        can_close = False
        if len(self._waypoints) >= 2:
            fx, fy = self._waypoints[0]
            if math.hypot(cx - fx, cy - fy) <= SNAP_RADIUS_MM:
                can_close = True
                cx, cy = fx, fy   # snap cursor to first waypoint

        # ── Suppress preview if cursor too close to the first waypoint ─
        if len(self._waypoints) == 1 and not can_close:
            lx, ly = self._waypoints[0]
            if math.hypot(cx - lx, cy - ly) < _MIN_PREVIEW_MM:
                self._clear_all()
                return

        # ── Build preview trail ────────────────────────────────────────
        pts   = self._waypoints + [(cx, cy)]
        cusps = self._cusps + [False]

        trail = Trail(waypoints=pts, cusps=cusps,
                      starting_pairs=self._starting_pairs,
                      closed=can_close)
        trail.compute_geometry(skip_pinholes=True)

        if self._preview_item is None:
            self._preview_item = TrailItem(trail)
            self._preview_item.setOpacity(0.65)
            scene.addItem(self._preview_item)
        else:
            self._preview_item.update_data(trail)

        # ── Pinhole end-snap (only when not closing) ───────────────────
        snap_x, snap_y = cx, cy
        show_snap      = False
        is_close_snap  = can_close

        if can_close:
            snap_x, snap_y = self._waypoints[0]
            show_snap = True
        else:
            snapped = self._find_end_snap(cx, cy)
            if snapped:
                snap_x, snap_y = snapped
                show_snap = True

        # ── Rubber-band line ───────────────────────────────────────────
        if self._waypoints and not can_close:
            lx, ly = self._waypoints[-1]
            self._set_rubber_band(lx, ly, snap_x, snap_y)
        else:
            self._remove_item('_rubber_item')

        # ── Snap indicator circle ──────────────────────────────────────
        if show_snap:
            self._set_indicator(snap_x, snap_y, is_close_snap)
        else:
            self._remove_item('_indicator_item')

    # ------------------------------------------------------------------
    # Snap helpers
    # ------------------------------------------------------------------

    def _find_end_snap(self, cx, cy):
        """
        Return (x, y) if cursor is within SNAP_RADIUS_MM of the centre-line
        endpoint of any finalized open trail, else None.
        """
        candidates = self._canvas.trail_endpoints()
        if not candidates:
            return None

        best_d = SNAP_RADIUS_MM
        best   = None
        for pt in candidates:
            d = math.hypot(pt[0] - cx, pt[1] - cy)
            if d < best_d:
                best_d = d
                best   = (pt[0], pt[1])
        return best

    # ------------------------------------------------------------------
    # Graphics helpers
    # ------------------------------------------------------------------

    def _set_rubber_band(self, x1, y1, x2, y2):
        scene = self._canvas.scene()
        if self._rubber_item is None:
            pen = QPen(QColor("#4a80c0"))
            pen.setStyle(Qt.PenStyle.DashLine)
            pen.setWidthF(0.2)
            self._rubber_item = QGraphicsLineItem(x1, y1, x2, y2)
            self._rubber_item.setPen(pen)
            scene.addItem(self._rubber_item)
        else:
            self._rubber_item.setLine(x1, y1, x2, y2)

    def _set_indicator(self, cx, cy, is_close: bool):
        """Show a circle at the snap target. Blue = close, amber = endpoint."""
        r = SNAP_RADIUS_MM * 0.75  # same visible size for both indicator types
        color = QColor("#2070d0") if is_close else QColor("#d07020")

        scene = self._canvas.scene()
        if self._indicator_item is None:
            pen = QPen(color)
            pen.setWidthF(0.25)
            self._indicator_item = QGraphicsEllipseItem(
                cx - r, cy - r, 2 * r, 2 * r)
            self._indicator_item.setPen(pen)
            self._indicator_item.setBrush(Qt.BrushStyle.NoBrush)
            self._indicator_item.setZValue(20)  # above trail preview
            scene.addItem(self._indicator_item)
        else:
            pen = QPen(color)
            pen.setWidthF(0.25)
            self._indicator_item.setPen(pen)
            self._indicator_item.setRect(cx - r, cy - r, 2 * r, 2 * r)
            self._indicator_item.setVisible(True)

    def _remove_item(self, attr: str):
        item = getattr(self, attr)
        if item is not None:
            self._canvas.scene().removeItem(item)
            setattr(self, attr, None)

    def _clear_all(self):
        for attr in ('_preview_item', '_rubber_item', '_indicator_item'):
            self._remove_item(attr)

    # ------------------------------------------------------------------
    # Snap helpers (trail endpoint)
    # ------------------------------------------------------------------

    def _find_snap_trail(self, cx, cy):
        """
        Return (trail_elem, trail_item, 'start'|'end') for the first open trail
        whose start or end waypoint is within SNAP_RADIUS_MM of (cx, cy).
        """
        for trail, item in self._canvas.trails():
            if trail.closed or len(trail.waypoints) < 2:
                continue
            sx, sy = trail.waypoints[0]
            ex, ey = trail.waypoints[-1]
            if math.hypot(cx - sx, cy - sy) <= SNAP_RADIUS_MM:
                return (trail, item, 'start')
            if math.hypot(cx - ex, cy - ey) <= SNAP_RADIUS_MM:
                return (trail, item, 'end')
        return None

    # ------------------------------------------------------------------
    # Finalise
    # ------------------------------------------------------------------

    def _finalize(self, closed: bool):
        if len(self._waypoints) >= 2:
            from app.undo_commands import AddElementCommand
            # Snap both endpoints to nearby trail endpoints (catches drift on
            # stylus/tablet where double-click doesn't land on the exact snap
            # position registered by the preceding mouse_press).
            if not closed:
                for idx in (0, -1):
                    ex, ey = self._waypoints[idx]
                    snapped = self._find_end_snap(ex, ey)
                    if snapped:
                        self._waypoints[idx] = snapped

            trail = Trail(waypoints=list(self._waypoints),
                          cusps=list(self._cusps),
                          starting_pairs=self._starting_pairs,
                          closed=closed)
            trail.compute_geometry()
            item = TrailItem(trail)
            self._canvas.undo_stack().push(
                AddElementCommand(self._canvas, trail, item, "Add trail"))

        self._clear_all()
        self._waypoints  = []
        self._cusps      = []
        self._last_cursor = None

    def _try_merge(self):
        """
        If a new trail endpoint matches an existing open trail's endpoint,
        merge them into a single Trail and push a MergeTrailsCommand.
        Returns True if a merge was performed.

        Four orientation cases:
          new_end  → ex_start : prepend new to existing
          new_end  → ex_end   : prepend new to reversed existing
          ex_end   → new_start: append new to existing
          ex_start → new_start: append existing to reversed new
        """
        from app.undo_commands import MergeTrailsCommand

        new_wpts  = self._waypoints
        new_cusps = self._cusps

        # Check new trail's END
        snap = self._find_snap_trail(*new_wpts[-1])
        if snap:
            ex_trail, ex_item, ex_end = snap
            if ex_end == 'start':
                merged_wpts  = new_wpts[:-1] + ex_trail.waypoints
                merged_cusps = new_cusps[:-1] + ex_trail.cusps
                sp = self._starting_pairs
            else:  # ex_end == 'end'
                merged_wpts  = new_wpts[:-1] + list(reversed(ex_trail.waypoints))
                merged_cusps = new_cusps[:-1] + list(reversed(ex_trail.cusps))
                sp = self._starting_pairs
            self._push_merge(ex_trail, ex_item, merged_wpts, merged_cusps, sp)
            return True

        # Check new trail's START
        snap = self._find_snap_trail(*new_wpts[0])
        if snap:
            ex_trail, ex_item, ex_end = snap
            if ex_end == 'end':
                merged_wpts  = ex_trail.waypoints[:-1] + new_wpts
                merged_cusps = ex_trail.cusps[:-1] + new_cusps
                sp = ex_trail.starting_pairs
            else:  # ex_end == 'start'
                merged_wpts  = list(reversed(new_wpts))[:-1] + ex_trail.waypoints
                merged_cusps = list(reversed(new_cusps))[:-1] + ex_trail.cusps
                sp = self._starting_pairs
            self._push_merge(ex_trail, ex_item, merged_wpts, merged_cusps, sp)
            return True

        return False

    def _push_merge(self, ex_trail, ex_item, merged_wpts, merged_cusps, sp):
        """Build the merged Trail, push MergeTrailsCommand onto the undo stack."""
        from app.undo_commands import MergeTrailsCommand

        merged = Trail(waypoints=merged_wpts, cusps=merged_cusps,
                       starting_pairs=sp, closed=False)
        merged.free_events = list(ex_trail.free_events)
        merged.compute_geometry()
        merged_item = TrailItem(merged)
        self._canvas.undo_stack().push(
            MergeTrailsCommand(self._canvas,
                               ex_trail, ex_item,
                               merged, merged_item))
