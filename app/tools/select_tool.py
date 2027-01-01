import copy
import math
from math import cos, sin, radians
from app.thread_settings import pin_spacing_mm, pair_width_mm, plait_half_width_mm

def _find_trail_join(trail_a, trail_b):
    """
    Given two open trails, find the closest pair of endpoints across all
    four orientations and return (joined_waypoints, joined_cusps, starting_pairs).
    Always returns a result for any two trails with ≥ 2 waypoints each.
    Returns None only if either trail is too short.

    Orientations tried:
      a_end  → b_start : append b to a
      a_end  → b_end   : append reversed-b to a
      b_end  → a_start : append a to b
      a_start → b_start: prepend reversed-a to b
    """
    a, ac = trail_a.waypoints, trail_a.cusps
    b, bc = trail_b.waypoints, trail_b.cusps
    if len(a) < 2 or len(b) < 2:
        return None

    def d(p, q):
        return math.hypot(p[0] - q[0], p[1] - q[1])

    options = [
        (d(a[-1], b[0]),  a[:-1] + b,                 ac[:-1] + bc,                 trail_a.starting_pairs),
        (d(a[-1], b[-1]), a[:-1] + list(reversed(b)), ac[:-1] + list(reversed(bc)), trail_a.starting_pairs),
        (d(b[-1], a[0]),  b[:-1] + a,                 bc[:-1] + ac,                 trail_b.starting_pairs),
        (d(a[0],  b[0]),  list(reversed(a)) + b[1:],  list(reversed(ac)) + bc[1:],  trail_b.starting_pairs),
    ]
    best = min(options, key=lambda x: x[0])
    return best[1], best[2], best[3]

from PySide6.QtCore import Qt
from PySide6.QtGui import QPen, QColor
from PySide6.QtWidgets import QGraphicsView, QGraphicsItem, QGraphicsEllipseItem

from app.constants import PIN_SNAP_RADIUS_MM
from app.undo_commands import (capture_state, EditElementsCommand, RemoveElementsCommand,
                                AddElementCommand, DocumentStateCommand,
                                capture_document, snapshots_differ)
from app.elements.plait import PlaitItem as _PlaitItem
from app.elements.leaf_tally import LeafTallyItem as _LeafTallyItem

from app.tools.base_tool import BaseTool

# Maximum distance (mm) between two pins for them to be considered connected
_CONNECTED_SNAP_MM = 0.15



class SelectTool(BaseTool):
    """
    Click to select an element; Shift+click to add/remove from selection.
    Drag a selected element to move it; connected elements follow automatically.
    Drag on empty canvas to rubber-band-select multiple elements.
    Click on empty canvas to deselect all.
    Tab / Shift+Tab to cycle through elements in z-order.
    Delete or Backspace to remove selected elements.
    """

    def __init__(self, canvas):
        super().__init__(canvas)
        self._pre_drag_states = None  # {item: state} captured before each drag
        self._overlay         = None  # SelectionOverlay instance
        self._snap_indicator  = None  # ring shown at the pin a drag will snap to

    def activate(self):
        self._canvas.setCursor(Qt.CursorShape.ArrowCursor)
        self._canvas.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self._canvas.setFocus()
        # Use item shape() (not bounding rect) for rubber-band hit testing,
        # so trail interiors don't capture the rubber band unexpectedly.
        self._canvas.setRubberBandSelectionMode(
            Qt.ItemSelectionMode.IntersectsItemShape)
        for item in self._canvas.scene().items():
            if hasattr(item, 'apply_move'):
                item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self._canvas.scene().selectionChanged.connect(self._update_handles)

    def deactivate(self):
        self._sync_moved_items()
        self._remove_snap_indicator()
        self._remove_handles()
        try:
            self._canvas.scene().selectionChanged.disconnect(self._update_handles)
        except RuntimeError:
            pass
        self._canvas.setDragMode(QGraphicsView.DragMode.NoDrag)
        for item in self._canvas.scene().items():
            if hasattr(item, 'apply_move'):
                item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)
        self._canvas.scene().clearSelection()

    def cancel(self):
        pass

    # ------------------------------------------------------------------
    # Mouse events
    # ------------------------------------------------------------------

    def mouse_press(self, scene_pos, event):
        from app.tools.transform_handles import SelectionOverlay
        self._canvas.setFocus()
        self._sync_moved_items()

        # Alt+click: cycle through overlapping items at this position
        if (event.button() == Qt.MouseButton.LeftButton and
                event.modifiers() & Qt.KeyboardModifier.AltModifier):
            self._alt_click_cycle(scene_pos)
            return

        # If the click lands on a transform handle, let it handle everything —
        # no pre-drag snapshot and no shift-click interference.
        topmost = self._canvas.scene().itemAt(scene_pos, self._canvas.transform())
        if isinstance(topmost, SelectionOverlay):
            QGraphicsView.mousePressEvent(self._canvas, event)
            return

        # Snapshot all elements so we can detect what moved after release
        all_items = [i for i in self._canvas.scene().items() if hasattr(i, 'apply_move')]
        self._pre_drag_states = {item: capture_state(item) for item in all_items}
        self._pre_drag_doc = capture_document(self._canvas)
        self._pre_drag_anchors = self._canvas.doc_point_anchors()

        if (event.button() == Qt.MouseButton.LeftButton and
                event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            # Shift+click: toggle the topmost lace element at this position
            hit = self._top_lace_item_at(scene_pos)
            if hit is not None:
                hit.setSelected(not hit.isSelected())
                return          # don't let Qt clear the rest of the selection

        QGraphicsView.mousePressEvent(self._canvas, event)

    def mouse_move(self, scene_pos, event):
        QGraphicsView.mouseMoveEvent(self._canvas, event)
        self._update_drag_snap_feedback()

    def mouse_release(self, scene_pos, event):
        QGraphicsView.mouseReleaseEvent(self._canvas, event)
        self._remove_snap_indicator()
        self._snap_to_pinholes()
        self._sync_moved_items()

        if self._pre_drag_states is not None:
            # The Start Point / merge markers on moved trails go with them.
            self._canvas.reanchor_doc_points(self._pre_drag_anchors)
            after = capture_document(self._canvas)
            if snapshots_differ(self._pre_drag_doc, after):
                self._canvas.undo_stack().push(
                    DocumentStateCommand(self._pre_drag_doc, after, "Move"))
            self._pre_drag_states = None
            self._pre_drag_doc = self._pre_drag_anchors = None

        self._update_handles()

    def mouse_double_click(self, scene_pos, event):
        QGraphicsView.mouseDoubleClickEvent(self._canvas, event)

    # ------------------------------------------------------------------
    # Key events
    # ------------------------------------------------------------------

    def key_press(self, event):
        key = event.key()
        if key == Qt.Key.Key_Tab and not event.isAutoRepeat():
            self._cycle_selection(forward=True)
            event.accept()
        elif key == Qt.Key.Key_Backtab and not event.isAutoRepeat():
            self._cycle_selection(forward=False)
            event.accept()
        elif key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self._delete_selected()
            event.accept()
        elif key in (Qt.Key.Key_Left, Qt.Key.Key_Right,
                     Qt.Key.Key_Up,   Qt.Key.Key_Down):
            if self._nudge_selected(key, event.modifiers()):
                event.accept()   # consumed — don't scroll canvas
            else:
                event.ignore()   # nothing selected — let canvas scroll
        elif key == Qt.Key.Key_J and event.modifiers() == Qt.KeyboardModifier.NoModifier:
            self._canvas.join_selected_trails()
            event.accept()
        elif key in (Qt.Key.Key_D,) and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._duplicate_selected()
            event.accept()
        elif key in (Qt.Key.Key_BracketLeft,  Qt.Key.Key_BraceLeft,
                     Qt.Key.Key_BracketRight, Qt.Key.Key_BraceRight):
            # BraceLeft/Right are the shifted variants ({ and }) on most keyboards
            step = 45.0 if key in (Qt.Key.Key_BraceLeft, Qt.Key.Key_BraceRight) else 5.0
            if key in (Qt.Key.Key_BracketLeft, Qt.Key.Key_BraceLeft):
                step = -step   # CCW on screen
            self._rotate_selected(step)
            event.accept()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _top_lace_item_at(self, scene_pos):
        """Return the topmost lace element under scene_pos, or None."""
        items = self._canvas.scene().items(
            scene_pos,
            Qt.ItemSelectionMode.IntersectsItemShape,
            Qt.SortOrder.DescendingOrder,
            self._canvas.transform(),
        )
        for item in items:
            if hasattr(item, 'apply_move'):
                return item
        return None

    def _lace_items_at(self, scene_pos):
        """Return all lace elements at scene_pos, front-to-back."""
        items = self._canvas.scene().items(
            scene_pos,
            Qt.ItemSelectionMode.IntersectsItemShape,
            Qt.SortOrder.DescendingOrder,
            self._canvas.transform(),
        )
        return [item for item in items if hasattr(item, 'apply_move')]

    def _alt_click_cycle(self, scene_pos):
        """
        Alt+click: cycle through all lace items at scene_pos front-to-back.
        Each successive Alt+click at the same position advances one step deeper.
        Wraps around after reaching the rearmost item.
        """
        candidates = self._lace_items_at(scene_pos)
        if not candidates:
            return
        # Find the shallowest selected candidate; advance to the next one
        current = next((item for item in candidates if item.isSelected()), None)
        if current is None:
            next_item = candidates[0]
        else:
            idx = candidates.index(current)
            next_item = candidates[(idx + 1) % len(candidates)]
        self._canvas.scene().clearSelection()
        next_item.setSelected(True)

    def _cycle_selection(self, forward: bool):
        """
        Select the next (or previous) lace element in z-order.
        scene().items() is ordered front-to-back, so Tab drills through
        overlapping elements.
        """
        items = [i for i in self._canvas.scene().items()
                 if hasattr(i, 'apply_move')]
        if not items:
            return
        if not forward:
            items = list(reversed(items))

        selected = [i for i in items if i.isSelected()]
        if not selected:
            items[0].setSelected(True)
            return

        last = selected[-1]
        try:
            idx = items.index(last)
        except ValueError:
            idx = -1
        next_item = items[(idx + 1) % len(items)]
        self._canvas.scene().clearSelection()
        next_item.setSelected(True)

    def _delete_selected(self):
        """Remove all selected lace elements from the canvas."""
        selected = [i for i in self._canvas.scene().items()
                    if hasattr(i, 'apply_move') and i.isSelected()]
        if not selected:
            return
        pairs = [(item.element, item) for item in selected]
        self._canvas.undo_stack().push(RemoveElementsCommand(self._canvas, pairs, "Delete"))

    def _nudge_selected(self, key, modifiers=Qt.KeyboardModifier.NoModifier) -> bool:
        """Move selected elements by one pin-spacing step (or 1/10 with Shift). Returns True if anything moved."""
        selected = [i for i in self._canvas.scene().items()
                    if hasattr(i, 'apply_move') and i.isSelected()]
        if not selected:
            return False
        step = pin_spacing_mm() / 10 if modifiers & Qt.KeyboardModifier.ShiftModifier else pin_spacing_mm()
        dx = dy = 0.0
        if key == Qt.Key.Key_Left:  dx = -step
        elif key == Qt.Key.Key_Right: dx =  step
        elif key == Qt.Key.Key_Up:   dy = -step
        elif key == Qt.Key.Key_Down: dy =  step

        before = capture_document(self._canvas)
        anchors = self._canvas.doc_point_anchors()

        for item in selected:
            item.setPos(item.pos().x() + dx, item.pos().y() + dy)
        self._sync_moved_items()
        self._canvas.reanchor_doc_points(anchors)

        after = capture_document(self._canvas)
        if snapshots_differ(before, after):
            self._canvas.undo_stack().push(DocumentStateCommand(before, after, "Nudge"))
        return True

    def _duplicate_selected(self):
        """Duplicate selected elements, offset by one pin-spacing, select the copies."""
        from app.elements.trail import Trail, TrailItem
        from app.elements.plait import Plait, PlaitItem, Picot
        from app.elements.leaf_tally import LeafTally, LeafTallyItem

        selected = [i for i in self._canvas.scene().items()
                    if hasattr(i, 'apply_move') and i.isSelected()]
        if not selected:
            return

        offset = pin_spacing_mm()
        self._canvas.scene().clearSelection()
        self._canvas.undo_stack().beginMacro("Duplicate")

        for item in selected:
            if isinstance(item, TrailItem):
                t = item._trail
                new_t = Trail(
                    waypoints=[(x + offset, y + offset) for x, y in t.waypoints],
                    cusps=list(t.cusps),
                    starting_pairs=t.starting_pairs,
                    closed=t.closed,
                )
                new_t.compute_geometry()
                new_item = TrailItem(new_t)
                self._canvas.undo_stack().push(
                    AddElementCommand(self._canvas, new_t, new_item, "Add trail"))
                new_item.setSelected(True)

            elif isinstance(item, PlaitItem):
                p = item._plait
                new_p = Plait(
                    start=(p.start[0] + offset, p.start[1] + offset),
                    end=(p.end[0]   + offset, p.end[1]   + offset),
                )
                new_p.picots = [Picot(pic.t, pic.side) for pic in p.picots]
                new_item = PlaitItem(new_p)
                self._canvas.undo_stack().push(
                    AddElementCommand(self._canvas, new_p, new_item, "Add plait"))
                new_item.setSelected(True)

            elif isinstance(item, LeafTallyItem):
                lf = item._leaf
                new_lf = LeafTally(
                    pin1=(lf.pin1[0] + offset, lf.pin1[1] + offset),
                    pin2=(lf.pin2[0] + offset, lf.pin2[1] + offset),
                    leaf_width=lf.leaf_width,
                )
                new_item = LeafTallyItem(new_lf)
                self._canvas.undo_stack().push(
                    AddElementCommand(self._canvas, new_lf, new_item, "Add leaf tally"))
                new_item.setSelected(True)

        self._canvas.undo_stack().endMacro()

        # Make new items movable (select tool is active)
        for item in self._canvas.scene().items():
            if hasattr(item, 'apply_move'):
                item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)

    def _rotate_selected(self, angle_deg: float):
        """
        Rotate selected elements by angle_deg degrees (positive = CW on screen)
        around the centre of their collective bounding box.
        """
        selected = [i for i in self._canvas.scene().items()
                    if hasattr(i, 'apply_move') and i.isSelected()]
        if not selected:
            return

        rects = [item.sceneBoundingRect() for item in selected]
        cx = (min(r.left() for r in rects) + max(r.right()  for r in rects)) / 2
        cy = (min(r.top()  for r in rects) + max(r.bottom() for r in rects)) / 2

        θ = radians(angle_deg)
        c, s = cos(θ), sin(θ)

        before = capture_document(self._canvas)
        anchors = self._canvas.doc_point_anchors()
        end_pins = self._canvas.end_pin_attachments(selected)
        before_states = {item: item.get_state() for item in selected}
        for item in selected:
            item.apply_rotation(cx, cy, c, s, before_states[item])
        self._canvas.resnap_end_pins(end_pins)
        self._canvas.reanchor_doc_points(anchors)

        after = capture_document(self._canvas)
        if snapshots_differ(before, after):
            self._canvas.undo_stack().push(DocumentStateCommand(before, after, "Rotate"))
        self._update_handles()

    def _update_handles(self):
        """Recreate transform handles to match the current selection."""
        from app.tools.transform_handles import SelectionOverlay
        self._remove_handles()

        selected = [i for i in self._canvas.scene().items()
                    if hasattr(i, 'apply_move') and i.isSelected()]
        if not selected:
            return

        self._overlay = SelectionOverlay(
            self._canvas, selected, on_release=self._update_handles)
        self._canvas.scene().addItem(self._overlay)

    def _remove_handles(self):
        if self._overlay is not None:
            self._canvas.scene().removeItem(self._overlay)
            self._overlay = None
        # The overlay can vanish while the pointer is over a handle (no hover-
        # leave), so drop any resize pointer it set.
        from app.tools.transform_handles import clear_override_cursor
        clear_override_cursor()

    def _best_snap_target(self):
        """The unselected pin (ux, uy) that a selected element's pin will snap to
        (nearest pair within PIN_SNAP_RADIUS_MM), else None.  Uses live item
        pos() so it reflects the current drag."""
        selected = [i for i in self._canvas.scene().items()
                    if hasattr(i, 'apply_move') and i.isSelected()]
        if not selected:
            return None
        unselected_pins = [p for item in self._canvas.scene().items()
                           if hasattr(item, 'pin_positions') and not item.isSelected()
                           for p in item.pin_positions()]
        if not unselected_pins:
            return None
        best_d, target = PIN_SNAP_RADIUS_MM, None
        for item in selected:
            ox, oy = item.pos().x(), item.pos().y()
            for px, py in item.pin_positions():
                ax, ay = px + ox, py + oy
                for ux, uy in unselected_pins:
                    d = math.hypot(ax - ux, ay - uy)
                    if d < best_d:
                        best_d, target = d, (ux, uy)
        return target

    def _update_drag_snap_feedback(self):
        """During a drag, ring the pin the selection will snap to on release."""
        target = self._best_snap_target()
        if target is None:
            self._remove_snap_indicator()
        else:
            self._show_snap_indicator(*target)

    def _show_snap_indicator(self, x, y):
        r = 1.6
        pen = QPen(QColor("#d07020"))
        pen.setCosmetic(True)
        pen.setWidth(2)
        if self._snap_indicator is None:
            self._snap_indicator = QGraphicsEllipseItem(x - r, y - r, 2*r, 2*r)
            self._snap_indicator.setPen(pen)
            self._snap_indicator.setBrush(Qt.BrushStyle.NoBrush)
            self._snap_indicator.setZValue(60)
            self._canvas.scene().addItem(self._snap_indicator)
        else:
            self._snap_indicator.setRect(x - r, y - r, 2*r, 2*r)

    def _remove_snap_indicator(self):
        if self._snap_indicator is not None:
            self._canvas.scene().removeItem(self._snap_indicator)
            self._snap_indicator = None

    def _snap_to_pinholes(self):
        """
        After a drag, snap each selected element so that its nearest pin
        coincides with the nearest unselected pin within PIN_SNAP_RADIUS_MM.
        Only the best (closest) pair triggers the snap; the whole element moves.
        """
        import math as _math
        selected = [i for i in self._canvas.scene().items()
                    if hasattr(i, 'apply_move') and i.isSelected()]
        if not selected:
            return

        unselected_pins = []
        for item in self._canvas.scene().items():
            if hasattr(item, 'pin_positions') and not item.isSelected():
                unselected_pins.extend(item.pin_positions())

        if not unselected_pins:
            return

        for item in selected:
            # pin_positions() returns stored (pre-drag) coords; add current pos() offset
            # to get actual screen positions of the pins after the drag.
            ox, oy = item.pos().x(), item.pos().y()
            best_d = PIN_SNAP_RADIUS_MM
            best_dx = best_dy = 0.0
            found = False
            for px, py in item.pin_positions():
                ax, ay = px + ox, py + oy   # actual screen position
                for ux, uy in unselected_pins:
                    d = _math.hypot(ax - ux, ay - uy)
                    if d < best_d:
                        best_d = d
                        best_dx = ux - ax
                        best_dy = uy - ay
                        found = True
            if found:
                item.setPos(ox + best_dx, oy + best_dy)

    def _sync_moved_items(self):
        """
        Push Qt item positions back into each element's data model.
        Any element whose pin coincides with a moved pin is translated by the
        same delta so connected elements stay joined after a drag.
        """
        all_items = [i for i in self._canvas.scene().items()
                     if hasattr(i, 'apply_move')]

        # Collect (item, dx, dy, old_pins) for every item that actually moved
        moved = []
        for item in all_items:
            dx = item.pos().x()
            dy = item.pos().y()
            if abs(dx) < 1e-6 and abs(dy) < 1e-6:
                continue
            moved.append((item, dx, dy, item.pin_positions()))

        # Apply moves to the directly-dragged items
        for item, dx, dy, _ in moved:
            item.apply_move()

        if not moved:
            return

        # Propagate to connected (unmoved) elements.
        # Plaits and leaf tallies: move only the endpoint(s) that touched a moved
        # pin, so the other end stays anchored to whatever it was connected to.
        # Trails are NOT dragged by proximity — two trails that merely touch are
        # independent (user 2026-06-11); to move them together the user joins them
        # into one trail.  So only plait/tally connectors follow a moved trail.
        moved_set = {item for item, _, _, _ in moved}
        for item in all_items:
            if item in moved_set:
                continue

            if isinstance(item, _PlaitItem):
                p = item._plait
                changed = False
                for _, dx, dy, old_pins in moved:
                    for ox, oy in old_pins:
                        if math.hypot(p.start[0] - ox, p.start[1] - oy) < _CONNECTED_SNAP_MM:
                            p.start = (p.start[0] + dx, p.start[1] + dy)
                            changed = True
                        if math.hypot(p.end[0] - ox, p.end[1] - oy) < _CONNECTED_SNAP_MM:
                            p.end = (p.end[0] + dx, p.end[1] + dy)
                            changed = True
                if changed:
                    item.prepareGeometryChange()
                    item.update()

            elif isinstance(item, _LeafTallyItem):
                lf = item._leaf
                changed = False
                for _, dx, dy, old_pins in moved:
                    for ox, oy in old_pins:
                        if math.hypot(lf.pin1[0] - ox, lf.pin1[1] - oy) < _CONNECTED_SNAP_MM:
                            lf.pin1 = (lf.pin1[0] + dx, lf.pin1[1] + dy)
                            changed = True
                        if math.hypot(lf.pin2[0] - ox, lf.pin2[1] - oy) < _CONNECTED_SNAP_MM:
                            lf.pin2 = (lf.pin2[0] + dx, lf.pin2[1] + dy)
                            changed = True
                if changed:
                    item.prepareGeometryChange()
                    item._build()
                    item.update()

            # Trails (the remaining `else` case) are intentionally not
            # propagated to — see the note above.
