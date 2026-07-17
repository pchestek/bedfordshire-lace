import math

from PySide6.QtCore import Qt, QPointF, QRectF, Signal
from PySide6.QtGui import QTransform, QPainter, QPen, QColor, QBrush, QUndoStack
from PySide6.QtWidgets import QGraphicsView, QGraphicsScene, QGraphicsRectItem, QGraphicsItem

from app.constants import (
    PX_PER_MM, DEFAULT_CANVAS_WIDTH_MM, DEFAULT_CANVAS_HEIGHT_MM,
    ZOOM_MIN, ZOOM_MAX, ZOOM_STEP, ARROW_KEY_SCROLL_PX, PIN_SPACING_MM,
)
from app.tools.select_tool import SelectTool
from app.tools.pan_tool import PanTool
from app.tools.trail_tool import TrailTool
from app.tools.plait_tool import PlaitTool
from app.tools.leaf_tally_tool import LeafTallyTool
from app.tools.node_tool import NodeTool
from app.tools.pair_flow_tool import PairFlowTool
from app.thread_layer_item import ThreadLayerItem


class _GridItem(QGraphicsItem):
    """
    Dot grid drawn as a scene item at z=-50, above the white page (z=-100)
    and below all lace elements (z=0+).  Visibility toggled by the Grid action.
    """

    def __init__(self, canvas):
        super().__init__()
        self._canvas = canvas
        self.setZValue(-50)
        # ItemUsesExtendedStyleOption makes option.exposedRect the actual
        # visible area so paint() skips dots outside the viewport.
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemUsesExtendedStyleOption, True)

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0,
                      self._canvas._canvas_w,
                      self._canvas._canvas_h)

    def paint(self, painter, option, widget=None):
        zoom = self._canvas._zoom
        if PIN_SPACING_MM * PX_PER_MM * zoom < 4.0:
            return

        exposed = option.exposedRect
        step = PIN_SPACING_MM
        x0 = max(0.0,                    math.floor(exposed.left()   / step) * step)
        x1 = min(self._canvas._canvas_w, math.ceil( exposed.right()  / step) * step)
        y0 = max(0.0,                    math.floor(exposed.top()    / step) * step)
        y1 = min(self._canvas._canvas_h, math.ceil( exposed.bottom() / step) * step)

        dot_r = max(0.15, 1.0 / (PX_PER_MM * zoom))

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#909090")))
        x = x0
        while x <= x1 + 1e-6:
            y = y0
            while y <= y1 + 1e-6:
                painter.drawEllipse(QPointF(x, y), dot_r, dot_r)
                y += step
            x += step


class LaceCanvas(QGraphicsView):
    """
    Main drawing canvas. Scene coordinates are in mm.
    The view transform maps mm → screen pixels at the current zoom level.
    At zoom=1.0, 1mm on screen = 1mm in print (assuming 96 DPI display).
    """

    cursor_moved = Signal(float, float)  # (x_mm, y_mm)
    zoom_changed = Signal(float)         # zoom factor
    tool_changed = Signal(str)           # tool name, emitted on every tool switch
    warnings_changed = Signal(list)      # [{'x','y','message'}], junction validation

    def __init__(self, parent=None):
        scene = QGraphicsScene()
        super().__init__(scene, parent)

        self._scene = scene
        self._zoom = 1.0
        self._canvas_w = DEFAULT_CANVAS_WIDTH_MM
        self._canvas_h = DEFAULT_CANVAS_HEIGHT_MM

        # Tool instances
        self._select_tool = SelectTool(self)
        self._pan_tool = PanTool(self)
        self._node_tool = NodeTool(self)
        self._trail_tool = TrailTool(self)
        self._plait_tool = PlaitTool(self)
        self._leaf_tally_tool = LeafTallyTool(self)
        self._pair_flow_tool = PairFlowTool(self)
        self._current_tool = self._select_tool
        self._temp_pan_prev = None  # tool active before H-key pan

        # Document data
        self._elements = []  # list of (element, item) for all lace elements
        # Derived: crossings auto-computed from trail centerline intersections.
        # Each entry: (Crossing, CrossingItem).  Never saved, never in undo stack.
        self._crossings = []

        # Thread layer (Phase B): derived, not saved, toggled with W.
        self._thread_layer = ThreadLayerItem()
        self._scene.addItem(self._thread_layer)

        # Junction pair-count warnings (Phase C): derived, not saved, always shown.
        from app.junction_warning_item import JunctionWarningItem
        self._warning_layer = JunctionWarningItem()
        self._scene.addItem(self._warning_layer)
        self._flash_timer = None      # blink timer for flash_junction
        self._flash_pos = None
        self._flash_count = 0

        self._initial_fit_done = False

        self._undo_stack = QUndoStack(self)
        self._undo_stack.indexChanged.connect(self._on_undo_redo)

        self._configure_view()
        self._draw_page_boundary()
        self._grid_item = _GridItem(self)
        self._grid_item.setVisible(False)
        self._scene.addItem(self._grid_item)
        self._update_transform()
        self._current_tool.activate()

        # Claim keyboard focus so shortcuts work without clicking first
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # ── Setup ─────────────────────────────────────────────────────────────────

    def _configure_view(self):
        # Scene rect: page + 10mm border on each side
        self._scene.setSceneRect(
            -10, -10,
            self._canvas_w + 20,
            self._canvas_h + 20,
        )
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setBackgroundBrush(QBrush(QColor("#d0d0d0")))
        self.setFrameStyle(0)

    def _draw_page_boundary(self):
        """White rectangle representing the printable page."""
        rect = QGraphicsRectItem(0, 0, self._canvas_w, self._canvas_h)
        rect.setBrush(QBrush(QColor("white")))
        pen = QPen(QColor("#999999"))
        pen.setWidth(0)   # cosmetic — always 1 px on screen
        rect.setPen(pen)
        rect.setZValue(-100)
        self._scene.addItem(rect)

    def _update_transform(self):
        scale = PX_PER_MM * self._zoom
        self.setTransform(QTransform().scale(scale, scale))
        self.zoom_changed.emit(self._zoom)

    # ── Tool management ───────────────────────────────────────────────────────

    def set_tool(self, tool):
        if self._current_tool is tool:
            return
        self._current_tool.deactivate()
        self._current_tool = tool
        self._current_tool.activate()
        self.tool_changed.emit(self.current_tool_name())

    def set_tool_by_name(self, name: str):
        mapping = {
            "select":     self._select_tool,
            "pan":        self._pan_tool,
            "node":       self._node_tool,
            "trail":      self._trail_tool,
            "plait":      self._plait_tool,
            "leaf_tally": self._leaf_tally_tool,
            "pair_flow":  self._pair_flow_tool,
        }
        tool = mapping.get(name)
        if tool:
            self.set_tool(tool)

    def current_tool_name(self) -> str:
        if self._current_tool is self._pan_tool:
            return "pan"
        if self._current_tool is self._node_tool:
            return "node"
        if self._current_tool is self._trail_tool:
            return "trail"
        if self._current_tool is self._plait_tool:
            return "plait"
        if self._current_tool is self._leaf_tally_tool:
            return "leaf_tally"
        if self._current_tool is self._pair_flow_tool:
            return "pair_flow"
        return "select"

    def add_element(self, element, item):
        """Register an (element, item) pair in the canvas element list."""
        if not any(i is item for _, i in self._elements):
            self._elements.append((element, item))

    def trails(self):
        """Return (trail, item) pairs for all trail elements."""
        from app.elements.trail import TrailItem
        return [(e, i) for e, i in self._elements if isinstance(i, TrailItem)]

    def plaits(self):
        """Return (plait, item) pairs for all plait elements."""
        from app.elements.plait import PlaitItem
        return [(e, i) for e, i in self._elements if isinstance(i, PlaitItem)]

    def all_pin_positions(self):
        """Return all pinhole positions from all elements as (x, y) tuples.

        Includes crossing pinholes so the trail tool can snap to them.
        """
        pins = [pos for _, item in self._elements for pos in item.pin_positions()]
        pins.extend(pos for _, item in self._crossings for pos in item.pin_positions())
        return pins

    def trail_endpoints(self):
        """
        Return the start and end centre-line waypoints of every finalized
        open trail.  Closed trails are excluded.
        """
        result = []
        for trail, _ in self.trails():
            if not trail.closed and len(trail.waypoints) >= 2:
                result.append(trail.waypoints[0])
                result.append(trail.waypoints[-1])
        return result

    def remove_element(self, item):
        """Remove a single graphics item from the element list."""
        self._elements = [(e, i) for e, i in self._elements if i is not item]

    def clear(self):
        """Remove all lace elements from the canvas."""
        for _, item in self._elements:
            self._scene.removeItem(item)
        self._elements.clear()
        for _, item in self._crossings:
            self._scene.removeItem(item)
        self._crossings.clear()
        self._thread_layer.set_paths([])
        self._warning_layer.set_warnings([])
        self._undo_stack.clear()

    def undo_stack(self):
        return self._undo_stack

    # ── Output (print / export) ───────────────────────────────────────────────

    def print_page(self):
        from PySide6.QtPrintSupport import QPrinter, QPrintDialog
        from PySide6.QtGui import QPainter, QPageLayout, QPageSize
        from PySide6.QtCore import QMarginsF

        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setFullPage(True)
        printer.setPageLayout(QPageLayout(
            QPageSize(QPageSize.PageSizeId.Letter),
            QPageLayout.Orientation.Portrait,
            QMarginsF(0, 0, 0, 0),
        ))
        dialog = QPrintDialog(printer, self)
        if dialog.exec() != QPrintDialog.DialogCode.Accepted:
            return
        painter = QPainter(printer)
        self._render_for_output(painter, printer.resolution() / 25.4)
        painter.end()

    def export_pdf(self):
        from PySide6.QtPrintSupport import QPrinter
        from PySide6.QtWidgets import QFileDialog
        from PySide6.QtGui import QPainter, QPageLayout, QPageSize
        from PySide6.QtCore import QMarginsF

        path, _ = QFileDialog.getSaveFileName(
            self, "Export PDF", "", "PDF files (*.pdf)")
        if not path:
            return
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(path)
        printer.setFullPage(True)
        printer.setPageLayout(QPageLayout(
            QPageSize(QPageSize.PageSizeId.Letter),
            QPageLayout.Orientation.Portrait,
            QMarginsF(0, 0, 0, 0),
        ))
        painter = QPainter(printer)
        self._render_for_output(painter, printer.resolution() / 25.4)
        painter.end()

    def export_svg(self):
        from PySide6.QtSvg import QSvgGenerator
        from PySide6.QtWidgets import QFileDialog
        from PySide6.QtGui import QPainter
        from PySide6.QtCore import QRect, QSize

        path, _ = QFileDialog.getSaveFileName(
            self, "Export SVG", "", "SVG files (*.svg)")
        if not path:
            return
        # 96 DPI is the SVG/CSS reference pixel density; at this resolution
        # a correctly-sized SVG will print at 1:1 in any standards-compliant viewer.
        dpm = 96.0 / 25.4
        w_px = round(self._canvas_w * dpm)
        h_px = round(self._canvas_h * dpm)
        gen = QSvgGenerator()
        gen.setFileName(path)
        gen.setSize(QSize(w_px, h_px))
        gen.setViewBox(QRect(0, 0, w_px, h_px))
        gen.setResolution(96)
        painter = QPainter(gen)
        self._render_for_output(painter, dpm)
        painter.end()

    def _render_for_output(self, painter, dpm):
        """Render the canvas page at dpm dots-per-mm onto painter.

        Hides grid and selection handles; items render in their default
        (non-selected) colour so no blue highlighting appears on output.
        Sets `render_state.output_rendering` so element paint() can suppress
        on-screen-only adornments (direction markers, etc.).
        """
        from PySide6.QtCore import QRectF
        from app import render_state

        grid_visible = self._grid_item.isVisible()
        self._grid_item.setVisible(False)

        # Clear selection: removes SelectionOverlay and restores item colours.
        prev_selected = [i for i in self._scene.items() if i.isSelected()]
        self._scene.clearSelection()

        render_state.output_rendering = True
        try:
            target = QRectF(0, 0, self._canvas_w * dpm, self._canvas_h * dpm)
            source = QRectF(0, 0, self._canvas_w, self._canvas_h)
            self._scene.render(painter, target, source)
        finally:
            render_state.output_rendering = False

        self._grid_item.setVisible(grid_visible)
        for item in prev_selected:
            item.setSelected(True)

    # ── Document serialisation ────────────────────────────────────────────────

    def dump_document(self) -> dict:
        """Return a serialisable dict representing the current document."""
        return {
            'version': 1,
            'elements': [item.get_state() for _, item in self._elements],
        }

    def load_document(self, data: dict):
        """Clear the canvas and rebuild it from a serialised document dict."""
        from app.elements.trail import Trail, TrailItem
        from app.elements.plait import Plait, PlaitItem, Picot
        from app.elements.leaf_tally import LeafTally, LeafTallyItem

        self.clear()
        for ed in data.get('elements', []):
            etype = ed.get('type')
            if etype == 'trail':
                element = Trail(
                    waypoints=[tuple(p) for p in ed['waypoints']],
                    cusps=list(ed['cusps']),
                    starting_pairs=ed['starting_pairs'],
                    closed=ed['closed'],
                )
                element.free_events = [dict(e) for e in ed.get('free_events', [])]
                element.direction_start = ed.get('direction_start', 'entry')
                element.direction_end   = ed.get('direction_end',   'exit')
                element.compute_geometry()
                item = TrailItem(element)
            elif etype == 'plait':
                element = Plait(
                    start=tuple(ed['start']),
                    end=tuple(ed['end']),
                )
                for pt, ps in ed.get('picots', []):
                    element.toggle_picot(pt, ps)
                element.direction_start = ed.get('direction_start', 'entry')
                element.direction_end   = ed.get('direction_end',   'exit')
                item = PlaitItem(element)
            elif etype == 'leaf':
                element = LeafTally(
                    pin1=tuple(ed['pin1']),
                    pin2=tuple(ed['pin2']),
                    leaf_width=ed['leaf_width'],
                )
                element.direction_pin1 = ed.get('direction_pin1', 'entry')
                element.direction_pin2 = ed.get('direction_pin2', 'exit')
                item = LeafTallyItem(element)
            else:
                continue
            self._scene.addItem(item)
            self.add_element(element, item)
        self.recompute_connector_widths()
        self.recompute_crossings()
        self.recompute_threads()
        self.recompute_warnings()

    def node_tool(self):
        return self._node_tool

    def trail_tool(self):
        return self._trail_tool

    def plait_tool(self):
        return self._plait_tool

    def leaf_tally_tool(self):
        return self._leaf_tally_tool

    def pair_flow_tool(self):
        return self._pair_flow_tool

    def _on_undo_redo(self):
        """Rebuild tool handles + derived state after any undo/redo."""
        self.recompute_connector_widths()
        self.recompute_crossings()
        self.recompute_threads()
        self.recompute_warnings()
        if self._current_tool is self._node_tool:
            self._node_tool._remove_handles()
            self._node_tool._build_handles()
        elif self._current_tool is self._select_tool:
            self._select_tool._update_handles()

    # ── Auto-narrow (derived state) ───────────────────────────────────────────

    def recompute_connector_widths(self):
        """Re-derive each trail's implicit width events from connector
        attachments and recompute the affected trails' geometry (auto-narrow,
        Phase C Step 2).

        Deterministic single pass: clear implicit events and recompute every
        trail at full width, detect mid-edge attachments against those pins,
        then set the implicit events and recompute only the trails that have
        any.  Closed trails ignore width events (known issue #2), so they
        recolour but do not narrow.
        """
        from app.elements.trail import Trail
        from app.thread_tracer import connector_trail_events

        trail_items = {}
        for elem, item in self._elements:
            if isinstance(elem, Trail):
                trail_items[id(elem)] = (elem, item)
                if elem.implicit_events:
                    elem.implicit_events = []
                    elem.compute_geometry()

        events_by_trail = connector_trail_events(list(self._elements))
        for tid, (elem, item) in trail_items.items():
            ev = events_by_trail.get(tid, [])
            if ev:
                elem.implicit_events = ev
                elem.compute_geometry()
                item.update_data(elem)

    # ── Crossings (derived state) ─────────────────────────────────────────────

    def recompute_crossings(self):
        """Recompute trail-pair crossings and pin suppression from current trails.

        Called whenever trail geometry may have changed (undo/redo, load, etc.).
        Crossings are derived — not in the undo stack, not saved.
        """
        from app.geometry.crossings import find_centerline_intersections
        from app.elements.crossing import Crossing, CrossingItem
        from shapely.geometry import Polygon, Point

        trails = self.trails()
        trail_objs = [t for t, _ in trails]
        intersections = find_centerline_intersections(trail_objs)

        # Rebuild crossings list.  Reuse existing Crossing objects when possible
        # (key by sorted trail uuid pair + intersection xy quantised to 0.1 mm).
        old_by_key = {}
        for cr, item in self._crossings:
            key = self._crossing_key(trail_objs, cr)
            if key is not None:
                old_by_key[key] = (cr, item)

        new_crossings = []
        used_keys = set()
        for hit in intersections:
            i, j = hit['i'], hit['j']
            ta, tb = trail_objs[i], trail_objs[j]
            P, dir_a, dir_b = hit['P'], hit['dir_a'], hit['dir_b']
            key = (tuple(sorted((ta.id, tb.id))),
                   round(P[0] * 10), round(P[1] * 10))
            if key in used_keys:
                continue
            used_keys.add(key)
            if key in old_by_key:
                cr, item = old_by_key[key]
                cr.update_from(P, dir_a, dir_b, ta.half_width, tb.half_width)
                cr._trail_ids = (ta.id, tb.id)
                item.refresh()
            else:
                cr = Crossing(P, dir_a, dir_b, ta.half_width, tb.half_width)
                cr._trail_ids = (ta.id, tb.id)
                item = CrossingItem(cr)
                self._scene.addItem(item)
            new_crossings.append((cr, item))

        # Remove crossings that no longer correspond to an intersection.
        retained_items = {id(item) for _, item in new_crossings}
        for _, item in self._crossings:
            if id(item) not in retained_items:
                self._scene.removeItem(item)
        self._crossings = new_crossings

        self._apply_pin_suppression(trails)

    def _crossing_key(self, trail_objs, cr):
        ids = getattr(cr, '_trail_ids', None)
        if ids is None:
            return None
        return (tuple(sorted(ids)),
                round(cr.P[0] * 10), round(cr.P[1] * 10))

    def _apply_pin_suppression(self, trails):
        """Mark trail pins near any crossing as 'suppressed'.

        Exclusion = circle around the centerline intersection P, radius =
        farthest-corner distance + 0.5 * pin_spacing.  Catches trail pins
        inside the trail-overlap parallelogram and gives the 4 crossing pins
        a half-spacing of breathing room from the next trail pin out.
        """
        import math

        zones = []
        for cr, _ in self._crossings:
            max_corner = max(
                math.hypot(c[0] - cr.P[0], c[1] - cr.P[1])
                for c in cr.pins()
            )
            zones.append((cr.P, max_corner + 0.5 * PIN_SPACING_MM))

        for trail, item in trails:
            changed = False
            for pin in trail.pin_positions:
                was = pin.get('suppressed', False)
                now = False
                for (px, py), R in zones:
                    if math.hypot(pin['x'] - px, pin['y'] - py) < R:
                        now = True
                        break
                if now != was:
                    pin['suppressed'] = now
                    changed = True
            if changed:
                item.update()

    # ── Join ──────────────────────────────────────────────────────────────────

    def can_join_selection(self):
        """True when exactly 2 open trails are selected."""
        from app.elements.trail import TrailItem
        sel = [i for i in self._scene.selectedItems()
               if isinstance(i, TrailItem) and not i.element.closed]
        return len(sel) == 2

    def join_selected_trails(self):
        """Join two selected trails end-to-end into one trail (undo-able)."""
        from app.elements.trail import Trail, TrailItem
        from app.tools.select_tool import _find_trail_join
        from app.undo_commands import JoinTrailsCommand
        sel = [i for i in self._scene.selectedItems()
               if isinstance(i, TrailItem) and not i.element.closed]
        if len(sel) != 2:
            return
        item_a, item_b = sel
        result = _find_trail_join(item_a.element, item_b.element)
        if result is None:
            return
        wpts, cusps, sp = result
        joined = Trail(waypoints=wpts, cusps=cusps, starting_pairs=sp, closed=False)
        joined.free_events = list(item_a.element.free_events) + list(item_b.element.free_events)
        joined.compute_geometry()
        joined_item = TrailItem(joined)
        self.undo_stack().push(
            JoinTrailsCommand(self,
                              item_a.element, item_a,
                              item_b.element, item_b,
                              joined, joined_item))

    # ── Thread layer (Phase B) ────────────────────────────────────────────────

    def recompute_threads(self):
        """Retrace all pair paths and update the thread layer overlay.

        No-op when the layer is hidden (saves CPU during normal editing).
        """
        if not self._thread_layer.isVisible():
            return
        from app.thread_tracer import trace_pattern
        self._thread_layer.set_paths(trace_pattern(self))

    def toggle_thread_layer(self, checked=None):
        """Show or hide the thread layer, recomputing on first show."""
        visible = not self._thread_layer.isVisible()
        self._thread_layer.setVisible(visible)
        if visible:
            from app.thread_tracer import trace_pattern
            self._thread_layer.set_paths(trace_pattern(self))

    def thread_layer_visible(self):
        return self._thread_layer.isVisible()

    # ── Junction warnings (Phase C) ───────────────────────────────────────────

    def recompute_warnings(self):
        """Re-validate junction pair counts and update the warning overlay.

        Cheap (no heavy geometry), so it runs on every edit regardless of the
        thread-layer toggle.  Returns the warnings list (for a future panel).
        """
        from app.junctions import validate_canvas
        warnings = validate_canvas(self)
        self._warning_layer.set_warnings(warnings)
        self.warnings_changed.emit(warnings)
        return warnings

    def flash_junction(self, x, y):
        """Centre the view on (x, y) and blink a highlight ring there.

        Used by the warnings panel so clicking an entry makes its junction
        unmistakable — two similarly-worded warnings point to different spots.
        """
        from PySide6.QtCore import QTimer
        self.centerOn(x, y)
        self._flash_pos = (x, y)
        self._flash_count = 6                      # 6 toggles @160ms ≈ 3 blinks
        if self._flash_timer is None:
            self._flash_timer = QTimer(self)
            self._flash_timer.setInterval(160)
            self._flash_timer.timeout.connect(self._flash_tick)
        self._warning_layer.set_flash(self._flash_pos)
        self._flash_timer.start()

    def _flash_tick(self):
        self._flash_count -= 1
        if self._flash_count <= 0:
            self._flash_timer.stop()
            self._warning_layer.set_flash(None)
        else:
            self._warning_layer.set_flash(
                self._flash_pos if self._flash_count % 2 == 0 else None)

    # ── Grid ──────────────────────────────────────────────────────────────────

    def set_grid_visible(self, visible: bool):
        self._grid_item.setVisible(visible)

    # ── Zoom ──────────────────────────────────────────────────────────────────

    def zoom_in(self):
        self._zoom = min(ZOOM_MAX, self._zoom * ZOOM_STEP)
        self._zoom_anchored_to_center()

    def zoom_out(self):
        self._zoom = max(ZOOM_MIN, self._zoom / ZOOM_STEP)
        self._zoom_anchored_to_center()

    def _zoom_anchored_to_center(self):
        old = self.transformationAnchor()
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self._update_transform()
        self.setTransformationAnchor(old)

    def fit_page(self):
        """Zoom so the full page is visible with a small margin."""
        viewport = self.viewport().rect()
        margin_px = 40
        zoom_x = (viewport.width() - margin_px * 2) / (self._canvas_w * PX_PER_MM)
        zoom_y = (viewport.height() - margin_px * 2) / (self._canvas_h * PX_PER_MM)
        self._zoom = max(ZOOM_MIN, min(ZOOM_MAX, min(zoom_x, zoom_y)))
        self._update_transform()
        self.centerOn(self._canvas_w / 2, self._canvas_h / 2)

    # ── Events ────────────────────────────────────────────────────────────────

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta > 0:
            self.zoom_in()
        elif delta < 0:
            self.zoom_out()

    def mousePressEvent(self, event):
        scene_pos = self.mapToScene(event.position().toPoint())
        self._current_tool.mouse_press(scene_pos, event)

    def mouseMoveEvent(self, event):
        scene_pos = self.mapToScene(event.position().toPoint())
        self._current_tool.mouse_move(scene_pos, event)
        self.cursor_moved.emit(scene_pos.x(), scene_pos.y())

    def mouseReleaseEvent(self, event):
        scene_pos = self.mapToScene(event.position().toPoint())
        self._current_tool.mouse_release(scene_pos, event)

    def mouseDoubleClickEvent(self, event):
        scene_pos = self.mapToScene(event.position().toPoint())
        self._current_tool.mouse_double_click(scene_pos, event)

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_T and not event.isAutoRepeat():
            self.set_tool_by_name("trail")
        elif key == Qt.Key.Key_P and not event.isAutoRepeat():
            self.set_tool_by_name("plait")
        elif key == Qt.Key.Key_L and not event.isAutoRepeat():
            self.set_tool_by_name("leaf_tally")
        elif key == Qt.Key.Key_S and not event.isAutoRepeat():
            self.set_tool_by_name("select")
        elif key == Qt.Key.Key_N and not event.isAutoRepeat():
            self.set_tool_by_name("node")
        elif key == Qt.Key.Key_F and not event.isAutoRepeat():
            self.set_tool_by_name("pair_flow")
        elif key == Qt.Key.Key_H and not event.isAutoRepeat():
            if self._current_tool is not self._pan_tool:
                self._temp_pan_prev = self._current_tool
                self.set_tool(self._pan_tool)
        elif key in (Qt.Key.Key_Left, Qt.Key.Key_Right,
                     Qt.Key.Key_Up,   Qt.Key.Key_Down):
            # Let the active tool handle arrow keys first (e.g. nudge selection).
            # Fall back to canvas scroll only if the tool doesn't consume the event.
            self._current_tool.key_press(event)
            if not event.isAccepted():
                sb_h = self.horizontalScrollBar()
                sb_v = self.verticalScrollBar()
                if key == Qt.Key.Key_Left:
                    sb_h.setValue(sb_h.value() - ARROW_KEY_SCROLL_PX)
                elif key == Qt.Key.Key_Right:
                    sb_h.setValue(sb_h.value() + ARROW_KEY_SCROLL_PX)
                elif key == Qt.Key.Key_Up:
                    sb_v.setValue(sb_v.value() - ARROW_KEY_SCROLL_PX)
                elif key == Qt.Key.Key_Down:
                    sb_v.setValue(sb_v.value() + ARROW_KEY_SCROLL_PX)
        elif key == Qt.Key.Key_Escape:
            self._current_tool.cancel()
        else:
            self._current_tool.key_press(event)
            if not event.isAccepted():
                super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_H and not event.isAutoRepeat():
            if self._temp_pan_prev is not None:
                self.set_tool(self._temp_pan_prev)
                self._temp_pan_prev = None
        else:
            super().keyReleaseEvent(event)

    def focusNextPrevChild(self, next: bool) -> bool:
        return False

    def showEvent(self, event):
        super().showEvent(event)
        if not self._initial_fit_done:
            self._initial_fit_done = True
            # Defer fit_page until the maximized window has its final size,
            # then grab keyboard focus so shortcuts work immediately.
            from PySide6.QtCore import QTimer
            QTimer.singleShot(100, self._on_first_show)

    def _on_first_show(self):
        self.fit_page()
        self.setFocus()
