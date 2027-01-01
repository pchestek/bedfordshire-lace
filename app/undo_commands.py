"""Undo/redo command objects for the lace canvas."""
import copy

from PySide6.QtGui import QUndoCommand


def capture_state(item):
    """Return a snapshot of item's state as plain Python types."""
    return item.get_state()


def apply_state(item, state):
    """Restore item from a snapshot and refresh its graphics."""
    item.set_state(state)


def _re_add_to_canvas(canvas, element, item):
    """Add element+item pair back to the canvas element list if not already present."""
    canvas.add_element(element, item)


class AddElementCommand(QUndoCommand):
    """Undo: remove element from scene+canvas. Redo: add it back."""

    def __init__(self, canvas, element, item, description="Add element"):
        super().__init__(description)
        self._canvas = canvas
        self._element = element
        self._item = item

    def redo(self):
        self._canvas.scene().addItem(self._item)
        _re_add_to_canvas(self._canvas, self._element, self._item)

    def undo(self):
        self._canvas.scene().removeItem(self._item)
        self._canvas.remove_element(self._item)


class RemoveElementsCommand(QUndoCommand):
    """Undo: re-add elements to scene+canvas. Redo: remove them."""

    def __init__(self, canvas, pairs, description="Delete"):
        super().__init__(description)
        self._canvas = canvas
        self._pairs = list(pairs)  # [(element, item), ...]
        self._pruned_markers = []  # junction markers orphaned by this delete

    def redo(self):
        for _, item in self._pairs:
            self._canvas.scene().removeItem(item)
            self._canvas.remove_element(item)
        # Deleting a merge/split's trails can strand its junction marker; clear
        # any now-orphaned markers as part of the same (undoable) delete.
        self._pruned_markers = self._canvas.prune_orphaned_markers()

    def undo(self):
        for element, item in self._pairs:
            self._canvas.scene().addItem(item)
            _re_add_to_canvas(self._canvas, element, item)
        for marker in self._pruned_markers:
            self._canvas.add_junction_marker(marker)
        self._pruned_markers = []


class MergeTrailsCommand(QUndoCommand):
    """Undo: restore original separate trails. Redo: remove original, add merged."""

    def __init__(self, canvas, existing_element, existing_item,
                 merged_element, merged_item):
        super().__init__("Merge trails")
        self._canvas = canvas
        self._existing_element = existing_element
        self._existing_item = existing_item
        self._merged_element = merged_element
        self._merged_item = merged_item

    def redo(self):
        self._canvas.scene().removeItem(self._existing_item)
        self._canvas.remove_element(self._existing_item)
        self._canvas.scene().addItem(self._merged_item)
        _re_add_to_canvas(self._canvas, self._merged_element, self._merged_item)

    def undo(self):
        self._canvas.scene().removeItem(self._merged_item)
        self._canvas.remove_element(self._merged_item)
        self._canvas.scene().addItem(self._existing_item)
        _re_add_to_canvas(self._canvas, self._existing_element, self._existing_item)


class JoinTrailsCommand(QUndoCommand):
    """Join two existing trails end-to-end into one. Undo restores both originals."""

    def __init__(self, canvas, elem_a, item_a, elem_b, item_b,
                 merged_element, merged_item):
        super().__init__("Join trails")
        self._canvas = canvas
        self._elem_a, self._item_a = elem_a, item_a
        self._elem_b, self._item_b = elem_b, item_b
        self._merged_element = merged_element
        self._merged_item = merged_item

    def redo(self):
        for item in (self._item_a, self._item_b):
            self._canvas.scene().removeItem(item)
            self._canvas.remove_element(item)
        self._canvas.scene().addItem(self._merged_item)
        _re_add_to_canvas(self._canvas, self._merged_element, self._merged_item)

    def undo(self):
        self._canvas.scene().removeItem(self._merged_item)
        self._canvas.remove_element(self._merged_item)
        for elem, item in ((self._elem_a, self._item_a), (self._elem_b, self._item_b)):
            self._canvas.scene().addItem(item)
            _re_add_to_canvas(self._canvas, elem, item)


class ToggleJunctionMarkerCommand(QUndoCommand):
    """Add or remove a document-level merge/split junction marker (Phase C M2).

    A marker is a plain {'x', 'y'} dict on canvas._junction_markers, not an
    element, so it gets its own command rather than capture/apply_state.
    """

    def __init__(self, canvas, marker, add: bool):
        super().__init__("Add junction" if add else "Remove junction")
        self._canvas = canvas
        self._marker = dict(marker)
        self._add = add

    def _do(self, add):
        if add:
            self._canvas.add_junction_marker(self._marker)
        else:
            self._canvas.remove_junction_marker(self._marker)

    def redo(self):
        self._do(self._add)

    def undo(self):
        self._do(not self._add)


class SetStartPointCommand(QUndoCommand):
    """Place, move or remove the pattern's Start Point ({'x','y'} or None)."""

    def __init__(self, canvas, old, new):
        text = "Remove start point" if new is None else (
            "Place start point" if old is None else "Move start point")
        super().__init__(text)
        self._canvas = canvas
        self._old = dict(old) if old else None
        self._new = dict(new) if new else None

    def redo(self):
        self._canvas.set_start_point(self._new)

    def undo(self):
        self._canvas.set_start_point(self._old)


class SetThreadCommand(QUndoCommand):
    """Change the pattern's thread (and so its pin spacing / pair width).

    Every element is re-laid-out from its saved state at the new spacing;
    undo restores the previous thread (None = legacy spacing) the same way.
    """

    def __init__(self, canvas, old, new):
        super().__init__("Change thread")
        self._canvas = canvas
        self._old = old
        self._new = new
        # Exact pre-change states: re-spacing moves attached plait/tally ends
        # (and add/cut events) to the nearest pin, which isn't reversible by
        # re-spacing back — so undo restores these verbatim.
        self._before = [(item, item.get_state())
                        for _, item in canvas._elements]

    def redo(self):
        self._canvas.apply_thread(self._new)

    def undo(self):
        self._canvas.apply_thread(self._old, restore_states=self._before)


def capture_document(canvas):
    """Snapshot every element's state PLUS each trail's derived narrowing
    (`implicit_events`, not part of a trail's own state).

    Changing a plait/tally direction or adding/cutting pairs re-derives the
    narrowing, which moves pins and the connector ends sitting on them.
    Restoring only the edited element would leave the trails in the new
    layout with the ends back in the old one, so re-attaching them on undo
    picks the wrong pins (it shows at corners, where the notch pin moves)."""
    from app.elements.trail import Trail
    snap = _DocSnapshot()
    for elem, item in canvas._elements:
        implicit = ([dict(e) for e in elem.implicit_events]
                    if isinstance(elem, Trail) else None)
        snap.append((elem, item, copy.deepcopy(item.get_state()), implicit))
    # The Start Point and merge/split markers ride on trails, so moving or
    # scaling trails can move them too.
    snap.canvas = canvas
    sp = getattr(canvas, '_start_point', None)
    snap.start_point = dict(sp) if sp else None
    snap.markers = [dict(m) for m in getattr(canvas, '_junction_markers', [])]
    return snap


class _DocSnapshot(list):
    """capture_document's result: the element snapshots (a list) plus the
    Start Point and merge/split markers."""
    canvas = None
    start_point = None
    markers = None


class DocumentStateCommand(QUndoCommand):
    """Undo/redo by restoring whole-document snapshots from capture_document.
    The undo stack's indexChanged handler then re-derives everything from a
    layout that matches the restored connector ends."""

    def __init__(self, before, after, description="Edit"):
        super().__init__(description)
        self._before = before
        self._after = after

    @staticmethod
    def _apply(snap):
        for elem, item, state, implicit in snap:
            if implicit is not None:
                elem.implicit_events = [dict(e) for e in implicit]
            item.set_state(copy.deepcopy(state))
        canvas = getattr(snap, 'canvas', None)
        if canvas is not None:
            canvas.set_start_point(snap.start_point)
            canvas._junction_markers = [dict(m) for m in snap.markers]
            canvas._marker_layer.set_markers(canvas._junction_markers)

    def redo(self):
        self._apply(self._after)

    def undo(self):
        self._apply(self._before)


def snapshots_differ(before, after):
    if getattr(before, 'start_point', None) != getattr(after, 'start_point', None) \
            or getattr(before, 'markers', None) != getattr(after, 'markers', None):
        return True
    return any(b[2] != a[2] or b[3] != a[3] for b, a in zip(before, after))


class SetTrailPairsCommand(QUndoCommand):
    """Change an existing trail's starting pair count in place (edit-after-draw).

    Sets `starting_pairs` and rebuilds that trail's geometry; the rest of the
    recompute chain (merge auto-set, threads, warnings, labels) runs from the
    undo stack's indexChanged handler, so a leg feeding a merge re-derives the
    trunk automatically.
    """

    def __init__(self, canvas, trail, new_pairs: int):
        super().__init__("Change pairs")
        self._canvas = canvas
        self._trail = trail
        self._old = trail.starting_pairs
        self._new = int(new_pairs)

    def _set(self, n):
        self._trail.starting_pairs = n
        self._trail.compute_geometry()
        for elem, item in self._canvas._elements:
            if elem is self._trail:
                item.update_data(self._trail)
                break

    def redo(self):
        self._set(self._new)

    def undo(self):
        self._set(self._old)


class EditElementsCommand(QUndoCommand):
    """Undo/redo a set of element data changes.

    changes: list of (item, before_state, after_state)
    """

    def __init__(self, changes, description="Edit"):
        super().__init__(description)
        self._changes = changes

    def redo(self):
        for item, _, after in self._changes:
            apply_state(item, after)

    def undo(self):
        for item, before, _ in self._changes:
            apply_state(item, before)
