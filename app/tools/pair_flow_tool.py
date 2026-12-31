"""Pair-flow tool (Stage 12 / Phase A).

Two interactions on a single tool:

1. **Free add / cut events.**  Click a trail pinhole to focus it (blue ring).
   `+` / `=` adds a pair (or increments); `−` / `_` takes one out; pressing
   the opposite key undoes one step; `0` / Delete clears.  Events render as
   `+N` or `−N` text near the pin and drive variable trail width.

   Each `+` adds ONE pair.  Where a plait or tally STARTS at the pin, added
   pairs go into it first (up to the 2 it needs) instead of it taking them
   from the trail — so the trail narrows by fewer — and only pairs beyond
   that join the trail.  `−` takes added pairs back off, last added first;
   `0` clears all of them at the pin.

2. **Direction flip.**  Click a ▶ marker at an element endpoint to flip its
   working-order direction (entry ↔ exit).  Markers appear at trail / plait /
   leaf-tally endpoints (small triangles); click-through to the marker has
   priority over pin clicks since markers sit outside the pin dot.

Every change pushes a whole-document undo step (`DocumentStateCommand`), so
undo also restores the narrowing and the attached ends it moved.

A ▶ marker is drawn with its base on the end pin, so only its outer half
(towards the tip) flips the direction; a click on or around the pin always
focuses the pin.
"""
import math

from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QPen, QColor
from PySide6.QtWidgets import QGraphicsEllipseItem

from app.elements.trail import Trail, TrailItem
from app.tools.base_tool import BaseTool
from app.undo_commands import (DocumentStateCommand, capture_document,
                                snapshots_differ)
from app.constants import PINHOLE_RADIUS_MM, SELECTION_COLOR
from app.elements.base_element import PAIRS_PER_END, new_pairs_at

_FOCUS_RING_R_MM = PINHOLE_RADIUS_MM + 0.9
_PIN_HIT_RADIUS_MM = PINHOLE_RADIUS_MM + 1.5
# Direction marker (▶) geometry — matches the painters: base centred on the
# end pin, tip this far out along the working direction.
_MARKER_APEX_MM = 2.0
_MARKER_HALF_BASE_MM = 0.8
# Only the marker's outer half flips it (the inner half covers the pin).
_MARKER_FLIP_FROM_MM = 1.0
_MARKER_GRACE_MM = 0.3


class PairFlowTool(BaseTool):
    def __init__(self, canvas):
        super().__init__(canvas)
        # (item, x, y) of the currently focused trail pin, or None.
        self._focus = None
        self._ring = None
        self._ring_pos = None

    # ── Tool lifecycle ────────────────────────────────────────────────────────

    def activate(self):
        self._canvas.setCursor(Qt.CursorShape.PointingHandCursor)

    def deactivate(self):
        self._clear_focus()
        self._canvas.setCursor(Qt.CursorShape.ArrowCursor)

    def cancel(self):
        self._clear_focus()

    # ── Mouse ─────────────────────────────────────────────────────────────────

    def mouse_press(self, scene_pos, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        x, y = scene_pos.x(), scene_pos.y()
        # The ▶ marker is drawn with its base ON the end pin, so only its outer
        # half (towards the tip) flips the direction; a click on or around the
        # pin itself always focuses the pin.
        marker = self._find_direction_marker(x, y)
        if marker is not None:
            item, endpoint_id = marker
            self._flip_direction(item, endpoint_id)
            return
        hit = self._find_trail_pin(x, y)
        if hit is None:
            self._clear_focus()
            return
        self._set_focus(*hit)

    def mouse_move(self, scene_pos, event):
        pass

    def mouse_release(self, scene_pos, event):
        pass

    # ── Keys ──────────────────────────────────────────────────────────────────

    def key_press(self, event):
        key = event.key()
        if self._focus is None:
            return
        item, x, y = self._focus
        if key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            # One pair: into a connector starting here first, else the trail.
            end = self._starting_connector_at(*self._ring_pos)
            if end is not None and new_pairs_at(end[0], end[2]) < PAIRS_PER_END:
                self._change_new_pairs(end, +1)
            else:
                self._apply_event_change(item, x, y, delta_add=1)
            event.accept()
        elif key in (Qt.Key.Key_Minus, Qt.Key.Key_Underscore):
            # Undo the last pair added here: the trail's extra pairs first,
            # then the connector's; with none added, cut a pair as before.
            end = self._starting_connector_at(*self._ring_pos)
            ev = self._trail_event_at(item, x, y)
            if ev is not None and not ev['is_cut']:
                self._apply_event_change(item, x, y, delta_cut=1)
            elif end is not None and new_pairs_at(end[0], end[2]) > 0:
                self._change_new_pairs(end, -1)
            else:
                self._apply_event_change(item, x, y, delta_cut=1)
            event.accept()
        elif key in (Qt.Key.Key_0, Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            end = self._starting_connector_at(*self._ring_pos)
            if self._trail_event_at(item, x, y) is not None:
                self._apply_event_clear(item, x, y)
            elif end is not None and new_pairs_at(end[0], end[2]) > 0:
                self._change_new_pairs(end, -new_pairs_at(end[0], end[2]))
            event.accept()
        elif key == Qt.Key.Key_Escape:
            self._clear_focus()
            event.accept()

    # ── Pairs added where a connector starts ─────────────────────────────────

    @staticmethod
    def _trail_event_at(item, x, y):
        t = item.element
        i = t.find_free_event(x, y)
        return None if i is None else t.free_events[i]

    def _starting_connector_at(self, x, y):
        """The plait/tally 'entry' end at pin (x, y) — where it takes pairs
        from the trail — as (elem, item, loc), or None.  None too where pairs
        ARRIVE at the pin from another connector: those are carried on, so
        nothing is taken from the trail there."""
        from app.thread_tracer import _CONN_SNAP_MM
        ends = []
        for elem, it in self._canvas._elements:
            if isinstance(elem, Trail) or not hasattr(elem, 'new_pairs'):
                continue
            for ex, ey, _dx, _dy, state, loc in elem.direction_endpoints():
                if math.hypot(ex - x, ey - y) < _CONN_SNAP_MM:
                    ends.append((elem, it, loc, state))
        if any(st == 'exit' for *_, st in ends):
            return None
        for elem, it, loc, state in ends:
            if state == 'entry':
                return elem, it, loc
        return None

    def _change_new_pairs(self, end, delta):
        elem, it, loc = end

        def change():
            n = max(0, min(PAIRS_PER_END, new_pairs_at(elem, loc) + delta))
            if n:
                elem.new_pairs[loc] = n
            else:
                elem.new_pairs.pop(loc, None)
        self._edit(it, "Add pair" if delta > 0 else "Remove added pair", change)

    # ── Internal ──────────────────────────────────────────────────────────────

    def _find_trail_pin(self, x, y, radius=_PIN_HIT_RADIUS_MM):
        """Find the nearest trail pin within _PIN_HIT_RADIUS_MM.

        Returns (TrailItem, pin_x, pin_y) or None.

        Prefers existing free-event locations: after a width-change recompute
        the edge pins near an event can shift, but the event's stored (x, y)
        doesn't move.  Returning the stored coords lets find_free_event (which
        uses a tight 0.05 mm eps) match the event on subsequent +/- presses.
        """
        r2 = radius * radius
        for _, item in self._canvas.trails():
            if not isinstance(item, TrailItem):
                continue
            for e in item.element.free_events:
                d2 = (e['x'] - x) ** 2 + (e['y'] - y) ** 2
                if d2 <= r2:
                    return (item, e['x'], e['y'])
        best = None
        best_d2 = r2
        for _, item in self._canvas.trails():
            if not isinstance(item, TrailItem):
                continue
            for pin in item.element.pin_positions:
                if pin.get('suppressed'):
                    continue
                px, py = pin['x'], pin['y']
                d2 = (px - x) ** 2 + (py - y) ** 2
                if d2 <= best_d2:
                    best_d2 = d2
                    best = (item, px, py)
        return best

    def _set_focus(self, item, x, y):
        """Focus the pin at (x, y).  (x, y) is the ANCHOR — where a +N/−N event
        at this pin is recorded, and so how it's found again; the ring is drawn
        on the pin itself (see _move_ring)."""
        self._clear_focus()
        self._focus = (item, x, y)
        self._ring = QGraphicsEllipseItem(
            -_FOCUS_RING_R_MM, -_FOCUS_RING_R_MM,
            2 * _FOCUS_RING_R_MM, 2 * _FOCUS_RING_R_MM,
        )
        pen = QPen(QColor(SELECTION_COLOR))
        pen.setCosmetic(True)
        pen.setWidth(2)
        self._ring.setPen(pen)
        self._ring.setBrush(Qt.BrushStyle.NoBrush)
        self._ring.setZValue(50)
        self._canvas.scene().addItem(self._ring)
        held = self._focused_pin(x, y)
        if held:
            self._move_ring(held[4], held[5])
        else:
            self._move_ring(x, y)

    def _move_ring(self, x, y):
        self._ring_pos = (x, y)
        if self._ring is not None:
            self._ring.setPos(x, y)

    def _clear_focus(self):
        if self._ring is not None:
            self._canvas.scene().removeItem(self._ring)
            self._ring = None
        self._focus = None

    def _apply_event_change(self, item, x, y, *, delta_add=0, delta_cut=0):
        self._edit(item, "Pair flow", lambda: item.element.adjust_free_event(
            x, y, delta_add=delta_add, delta_cut=delta_cut))

    def _apply_event_clear(self, item, x, y):
        self._edit(item, "Clear pair flow", lambda: item.element.clear_free_event(x, y))

    def _edit(self, item, description, change):
        """Make `change`, let the narrowing and attached ends follow, and push
        one undo step holding the whole document before and after — so undo
        puts every pin and attached end back exactly where it was."""
        before = capture_document(self._canvas)
        held = self._focused_pin()
        change()
        if isinstance(item, TrailItem):
            item.element.compute_geometry()
            item.update_data(item.element)
        else:
            item.update()
        self._canvas.recompute_derived()
        after = capture_document(self._canvas)
        if snapshots_differ(before, after):
            # Pushing re-applies `after` and re-derives everything once more,
            # so place the ring only after that, on the final layout.
            self._canvas.undo_stack().push(
                DocumentStateCommand(before, after, description))
        self._follow_focused_pin(held)

    def _focused_pin(self, x=None, y=None):
        """The focused pin as (trail item, side, arc, corner, x, y) — the pin
        nearest (x, y), default the ring — so it can be found again after the
        trail is re-laid-out.  None if there's no pin there."""
        if self._focus is None:
            return None
        item = self._focus[0]
        if x is None:
            x, y = self._ring_pos
        pins = [p for p in item.element.pin_positions
                if 'arc' in p and not p.get('suppressed')]
        if not pins:
            return None
        p = min(pins, key=lambda p: (p['x'] - x) ** 2 + (p['y'] - y) ** 2)
        if math.hypot(p['x'] - x, p['y'] - y) > _PIN_HIT_RADIUS_MM:
            return None
        return (item, p['side'], p['arc'], bool(p.get('corner')),
                float(p['x']), float(p['y']), self._end_on_pin(p['x'], p['y']))

    def _end_on_pin(self, x, y):
        """(elem, loc) of a plait/tally end sitting on the pin at (x, y), or
        None.  Ends are moved onto their (moving) pins reliably by the canvas,
        so the ring can follow one."""
        for elem, _it in self._canvas._elements:
            if isinstance(elem, Trail):
                continue
            fn = getattr(elem, 'direction_endpoints', None)
            if fn is None:
                continue
            for ex, ey, _dx, _dy, _state, loc in fn():
                if math.hypot(ex - x, ey - y) < 0.05:
                    return elem, loc
        return None

    def _follow_focused_pin(self, held):
        """After an edit re-lays the trail, the focused pin may have moved
        (pins near a width change or a corner shift as the trail widens or
        narrows).  Find it again — same side, same place along the trail —
        and move the ring there.  The event's recorded anchor is left alone:
        moving it would re-lay the trail again (and at a corner, keep doing
        so)."""
        if held is None or self._focus is None:
            return
        item, side, arc, corner, ox, oy, end = held
        if end is not None:                   # follow the plait/tally end
            elem, loc = end
            for ex, ey, _dx, _dy, _state, l in elem.direction_endpoints():
                if l == loc:
                    self._move_ring(float(ex), float(ey))
                    return
        pins = [p for p in item.element.pin_positions
                if p.get('side') == side and 'arc' in p and not p.get('suppressed')]
        if corner:
            # A corner pin's place along the trail shifts with the width, so
            # take the nearest corner pin on that side instead.
            corners = [p for p in pins if p.get('corner')]
            if corners:
                p = min(corners, key=lambda p: (p['x'] - ox) ** 2 + (p['y'] - oy) ** 2)
                self._move_ring(float(p['x']), float(p['y']))
                return
        if not pins:
            return
        p = min(pins, key=lambda p: abs(p['arc'] - arc))
        self._move_ring(float(p['x']), float(p['y']))

    # ── Direction markers ────────────────────────────────────────────────────

    def _find_direction_marker(self, x, y):
        """Return (item, endpoint_id) of the direction marker whose OUTER half
        contains (x, y), or None.

        The triangle's base sits on the end pin and its tip _MARKER_APEX_MM out
        along the working direction.  Only the part from _MARKER_FLIP_FROM_MM
        out to the tip (plus a small grace) counts, so it never competes with a
        click on the pin.
        """
        best = None
        best_d = None
        for _, item in self._canvas._elements:
            element = getattr(item, 'element', None)
            if element is None:
                continue
            endpoints_fn = getattr(element, 'direction_endpoints', None)
            if endpoints_fn is None:
                continue
            for ex, ey, dx, dy, _state, ep_id in endpoints_fn():
                vx, vy = x - ex, y - ey
                along = vx * dx + vy * dy            # distance out towards the tip
                across = abs(-vx * dy + vy * dx)      # distance off the centre line
                if not (_MARKER_FLIP_FROM_MM <= along <= _MARKER_APEX_MM + _MARKER_GRACE_MM):
                    continue
                half = _MARKER_HALF_BASE_MM * max(0.0, 1.0 - along / _MARKER_APEX_MM)
                if across > half + _MARKER_GRACE_MM:
                    continue
                d = abs(along - 0.5 * (_MARKER_FLIP_FROM_MM + _MARKER_APEX_MM)) + across
                if best_d is None or d < best_d:
                    best_d, best = d, (item, ep_id)
        return best

    def _flip_direction(self, item, endpoint_id):
        self._edit(item, "Flip direction",
                   lambda: item.element.flip_direction(endpoint_id))
