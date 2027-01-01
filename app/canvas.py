import math

from PySide6.QtCore import Qt, QEvent, QPointF, QRectF, Signal
from PySide6.QtGui import QTransform, QPainter, QPen, QColor, QBrush, QUndoStack
from PySide6.QtWidgets import QGraphicsView, QGraphicsScene, QGraphicsRectItem, QGraphicsItem

from app.constants import (
    PX_PER_MM, DEFAULT_CANVAS_WIDTH_MM, DEFAULT_CANVAS_HEIGHT_MM,
    ZOOM_MIN, ZOOM_MAX, ZOOM_STEP, ARROW_KEY_SCROLL_PX,
)
from app.tools.select_tool import SelectTool
from app.tools.pan_tool import PanTool
from app.tools.trail_tool import TrailTool
from app.tools.plait_tool import PlaitTool
from app.tools.leaf_tally_tool import LeafTallyTool
from app.tools.rect_tally_tool import RectTallyTool
from app.tools.bud_tool import BudTool
from app.tools.circle_tool import CircleTool
from app.tools.cloth_figure_tool import ClothFigureTool
from app.tools.node_tool import NodeTool
from app.tools.pair_flow_tool import PairFlowTool
from app.tools.junction_tool import JunctionTool
from app.tools.start_point_tool import StartPointTool
from app.thread_layer_item import ThreadLayerItem
from app.thread_settings import pin_spacing_mm, pair_width_mm, plait_half_width_mm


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
        if pin_spacing_mm() * PX_PER_MM * zoom < 4.0:
            return

        exposed = option.exposedRect
        step = pin_spacing_mm()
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
    thread_changed = Signal()            # pattern thread (→ spacing) changed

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
        self._rect_tally_tool = RectTallyTool(self)
        self._bud_tool = BudTool(self)
        self._circle_tool = CircleTool(self)
        self._cloth_figure_tool = ClothFigureTool(self)
        self._pair_flow_tool = PairFlowTool(self)
        self._junction_tool = JunctionTool(self)
        self._start_point_tool = StartPointTool(self)
        self._current_tool = self._select_tool
        self._temp_pan_prev = None  # tool active before H-key pan

        # Document data
        self._elements = []  # list of (element, item) for all lace elements
        # Derived: crossings auto-computed from trail centerline intersections.
        # Each entry: (Crossing, CrossingItem).  Never saved, never in undo stack.
        self._crossings = []
        # Derived: windmills auto-computed from crossing plait bodies (Arc 4).
        # Each entry: (Windmill, WindmillItem).  Never saved, never in undo stack.
        self._windmills = []

        # Thread layer (Phase B): derived, not saved, toggled with W.
        self._thread_layer = ThreadLayerItem()
        self._scene.addItem(self._thread_layer)

        # Junction pair-count warnings (Phase C): derived, not saved, always shown.
        from app.junction_warning_item import JunctionWarningItem
        self._warning_layer = JunctionWarningItem()
        self._scene.addItem(self._warning_layer)

        # Explicit merge/split junction markers (Phase C M2): document-level
        # points where trail ends form a real junction.  Saved; drawn by an
        # overlay layer.
        self._junction_markers = []   # [{'x', 'y'}]
        from app.junction_marker_item import JunctionMarkerItem
        self._marker_layer = JunctionMarkerItem()
        self._scene.addItem(self._marker_layer)

        # Pair-count labels (Phase C M2 aid): a small number at each trail's
        # start showing its effective pair count — the only place a trail's
        # count (especially a merge's auto-set width) is shown after drawing.
        from app.trail_pair_count_item import TrailPairCountItem
        self._pair_count_layer = TrailPairCountItem()
        self._scene.addItem(self._pair_count_layer)

        # Start Point: where the lace begins (one per pattern; saved).  On a
        # closed loop it lets the loop narrow — see recompute_start_anchors.
        self._start_point = None      # {'x', 'y'} or None
        from app.start_point_item import StartPointItem
        self._start_point_layer = StartPointItem()
        self._scene.addItem(self._start_point_layer)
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

        # Track the mouse even with no button held, so tools get hover
        # mouse_move events (snap indicators, etc.) as the cursor moves.
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)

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
        # A stuck application-wide pointer would hide the new tool's own.
        from app.tools.transform_handles import clear_override_cursor
        clear_override_cursor()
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
            "rect_tally": self._rect_tally_tool,
            "bud":        self._bud_tool,
            "circle":     self._circle_tool,
            "cloth_figure": self._cloth_figure_tool,
            "pair_flow":  self._pair_flow_tool,
            "junction":   self._junction_tool,
            "start_point": self._start_point_tool,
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
        if self._current_tool is self._rect_tally_tool:
            return "rect_tally"
        if self._current_tool is self._bud_tool:
            return "bud"
        if self._current_tool is self._circle_tool:
            return "circle"
        if self._current_tool is self._cloth_figure_tool:
            return "cloth_figure"
        if self._current_tool is self._pair_flow_tool:
            return "pair_flow"
        if self._current_tool is self._junction_tool:
            return "junction"
        if self._current_tool is self._start_point_tool:
            return "start_point"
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
        pins.extend(pos for _, item in self._windmills for pos in item.pin_positions())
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
        for _, item in self._windmills:
            self._scene.removeItem(item)
        self._windmills.clear()
        self._thread_layer.set_paths([])
        self._warning_layer.set_warnings([])
        self._junction_markers.clear()
        self._marker_layer.set_markers([])
        self._start_point = None
        self._start_point_layer.set_point(None)
        self._pair_count_layer.set_labels([])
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
        if not path.lower().endswith('.pdf'):
            path += '.pdf'        # the dialog doesn't add it on Linux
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
        if not path.lower().endswith('.svg'):
            path += '.svg'        # the dialog doesn't add it on Linux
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
        from app import thread_settings
        t = thread_settings.current()
        return {
            'version': 3,
            'thread': t.to_dict() if t else None,
            'elements': [item.get_state() for _, item in self._elements],
            'junctions': [dict(m) for m in self._junction_markers],
            'start_point': dict(self._start_point) if self._start_point else None,
            # The derived narrowing as laid out when saved (per element, None
            # for non-trails).  Not needed to rebuild the pattern, but it lets
            # load restore EXACTLY this layout before re-deriving, so ends on
            # narrowed pins are recognised (re-deriving from full width alone
            # can attach an end to the wrong side of a narrowed trail).
            'narrowing': [
                [dict(e) for e in getattr(elem, 'implicit_events', [])]
                if elem.element_type == 'trail' else None
                for elem, _ in self._elements],
        }

    def load_document(self, data: dict):
        """Clear the canvas and rebuild it from a serialised document dict."""
        from app.elements.trail import Trail, TrailItem
        from app.elements.plait import Plait, PlaitItem, Picot
        from app.elements.leaf_tally import LeafTally, LeafTallyItem
        from app.elements.rect_tally import RectTally, RectTallyItem
        from app.elements.bud import Bud, BudItem
        from app.elements.cloth_figure import ClothFigure, ClothFigureItem

        from app import thread_settings
        self.clear()
        # Thread first: every element's geometry is built from its spacing.
        # Older files have no thread → legacy fixed spacing.
        thread_settings.set_current(
            thread_settings.ThreadSettings.from_dict(data.get('thread')))
        self._grid_item.update()
        self.thread_changed.emit()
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
            elif etype == 'rect':
                element = RectTally(
                    pin1=tuple(ed['pin1']),
                    pin2=tuple(ed['pin2']),
                    tally_width=ed['tally_width'],
                )
                element.direction_pin1 = ed.get('direction_pin1', 'entry')
                element.direction_pin2 = ed.get('direction_pin2', 'exit')
                item = RectTallyItem(element)
            elif etype == 'bud':
                element = Bud(center=tuple(ed['center']))
                item = BudItem(element)
            elif etype == 'cloth_figure':
                element = ClothFigure(
                    waypoints=[tuple(p) for p in ed['waypoints']],
                    cusps=list(ed.get('cusps', [])),
                    veins=ed.get('veins', []),   # dicts or legacy lists; normalised inside
                )
                item = ClothFigureItem(element)
            else:
                continue
            if hasattr(element, 'new_pairs'):        # pairs added at its ends
                from app.elements.base_element import load_new_pairs
                element.new_pairs = load_new_pairs(ed.get('new_pairs'))
            self._scene.addItem(item)
            self.add_element(element, item)
        self._junction_markers = [
            {'x': float(m['x']), 'y': float(m['y'])}
            for m in data.get('junctions', [])
        ]
        self._marker_layer.set_markers(self._junction_markers)
        sp = data.get('start_point')
        self._start_point = ({'x': float(sp['x']), 'y': float(sp['y'])}
                             if sp else None)
        self._start_point_layer.set_point(self._start_point)
        # Saved connector ends sit on the NARROWED pins, but the trails were
        # just built at full width.  Lay the narrowing out once first, so the
        # snapshot below recognises which pin each end is on.
        self.recompute_start_anchors()
        saved = data.get('narrowing')
        if isinstance(saved, list) and len(saved) == len(self._elements):
            from app.elements.trail import Trail
            for (elem, item), evs in zip(self._elements, saved):
                if isinstance(elem, Trail) and evs:
                    elem.implicit_events = [dict(e) for e in evs]
                    elem.compute_geometry()
                    item.update_data(elem)
        else:
            self._prime_narrowing()        # older file: re-derive step by step
        attach = self.snapshot_connector_attachments()
        self.recompute_start_anchors()
        self.recompute_merge_pairs()
        self.recompute_connector_widths(attach)
        self.recompute_merge_geometry()
        self.recompute_crossings()
        self.recompute_windmills()
        self.recompute_buds()
        self.recompute_threads()
        self.recompute_warnings()
        self.recompute_pair_labels()

    # ── Thread / spacing ──────────────────────────────────────────────────────

    def apply_thread(self, settings, restore_states=None):
        """Set the pattern thread (None = legacy spacing) and re-lay-out every
        element at the new spacing.  Not undoable by itself — use
        change_thread() for an undoable edit.  `restore_states` = exact
        [(item, state)] to put back instead of re-attaching (used by undo)."""
        from app import thread_settings
        thread_settings.set_current(settings)
        if restore_states is not None:
            for item, state in restore_states:
                item.set_state(state)
            self._grid_item.update()
            self._on_undo_redo()
        else:
            self.relayout_all()
        self.thread_changed.emit()

    def change_thread(self, settings):
        """Undoable thread change (Pattern → Thread…)."""
        from app import thread_settings
        from app.undo_commands import SetThreadCommand
        self._undo_stack.push(
            SetThreadCommand(self, thread_settings.current(), settings))

    def relayout_all(self):
        """Rebuild every element's geometry from its saved state (picks up a
        new pin spacing / pair width), then the whole derived-state chain."""
        from app.thread_settings import pin_spacing_mm
        # Before re-spacing: note which trail pin each plait/tally end (and
        # each manual add/cut event) sits on, by (trail, side, arc, corner).
        # The centreline doesn't change with spacing, so arc position is a
        # stable way to find "the same pin" afterwards.
        attach = self._snapshot_pin_attachments(tol=0.4 * pin_spacing_mm())
        for _, item in self._elements:
            item.set_state(item.get_state())
        self._grid_item.update()
        self._on_undo_redo()
        # Move attached ends onto their pin's new position.  Moving a connector
        # can shift auto-narrow steps slightly, so settle in a couple of rounds.
        for _ in range(3):
            if not self._reattach_pins(attach):
                break
            self._on_undo_redo()

    # Connector end keys: which state fields are pin positions, per type.
    # Keyed by element.element_type (NOT the saved 'type', which is 'leaf'/'rect').
    _CONNECTOR_END_KEYS = {'plait': ('start', 'end'),
                           'leaf_tally': ('pin1', 'pin2'),
                           'rect_tally': ('pin1', 'pin2')}

    def _snapshot_pin_attachments(self, tol):
        """Record every connector end / free event that sits on a trail pin.

        Returns a list of dicts:
          {'kind': 'end', 'item', 'key'} or {'kind': 'event', 'trail', 'index'}
          + {'trail', 'side', 'arc', 'corner', 'old': (x, y)}
        Also records connector ends chained to another moved end (a plait
        hanging off a tally's pin) as {'kind': 'end', 'follow': (x, y)}.
        """
        from app.elements.trail import Trail
        trails = [e for e, _ in self._elements if isinstance(e, Trail)]

        def on_pin(x, y):
            best, best_d = None, tol
            for t in trails:
                for p in t.pin_positions:
                    d = math.hypot(p['x'] - x, p['y'] - y)
                    if d < best_d and 'arc' in p:
                        best, best_d = (t, p), d
            return best

        out, moved_old = [], []
        for e, item in self._elements:
            if isinstance(e, Trail):
                for i, ev in enumerate(e.free_events):
                    hit = on_pin(ev['x'], ev['y'])
                    if hit:
                        t, p = hit
                        out.append({'kind': 'event', 'owner': e, 'index': i,
                                    'trail': t, 'side': p['side'], 'arc': p['arc'],
                                    'corner': p.get('corner', False),
                                    'old': (ev['x'], ev['y'])})
                continue
            keys = self._CONNECTOR_END_KEYS.get(getattr(e, 'element_type', None))
            if not keys:
                continue
            st = item.get_state()
            for key in keys:
                x, y = st[key]
                hit = on_pin(x, y)
                if hit:
                    t, p = hit
                    out.append({'kind': 'end', 'item': item, 'key': key,
                                'trail': t, 'side': p['side'], 'arc': p['arc'],
                                'corner': p.get('corner', False), 'old': (x, y)})
                    moved_old.append((x, y))
        # Second pass: ends not on a trail pin but sitting exactly on another
        # end that IS (e.g. a plait attached to a tally's trail-side pin).
        for e, item in self._elements:
            keys = self._CONNECTOR_END_KEYS.get(getattr(e, 'element_type', None))
            if not keys:
                continue
            st = item.get_state()
            for key in keys:
                x, y = st[key]
                if any(r.get('item') is item and r['key'] == key for r in out
                       if r['kind'] == 'end'):
                    continue
                for ox, oy in moved_old:
                    if math.hypot(ox - x, oy - y) < 0.05:
                        out.append({'kind': 'follow', 'item': item, 'key': key,
                                    'old': (x, y), 'leader': (ox, oy)})
                        break
        return out

    def _reattach_pins(self, attach):
        """Move each recorded end/event onto the trail pin now at the same
        (side, arc).  Returns True if anything moved."""
        def new_pin(rec):
            pins = [p for p in rec['trail'].pin_positions
                    if p.get('side') == rec['side'] and 'arc' in p]
            if rec['corner']:
                corners = [p for p in pins if p.get('corner')]
                pins = corners or pins
            if not pins:
                return None
            p = min(pins, key=lambda p: abs(p['arc'] - rec['arc']))
            return (p['x'], p['y'])

        moved = False
        leader_new = {}
        touched_trails = set()
        for rec in attach:
            if rec['kind'] == 'follow':
                continue
            pos = new_pin(rec)
            if pos is None:
                continue
            leader_new[rec['old']] = pos
            if rec['kind'] == 'end':
                st = rec['item'].get_state()
                cur = st[rec['key']]
                if math.hypot(cur[0] - pos[0], cur[1] - pos[1]) > 1e-4:
                    st[rec['key']] = pos
                    rec['item'].set_state(st)
                    moved = True
            else:
                ev = rec['owner'].free_events[rec['index']]
                if math.hypot(ev['x'] - pos[0], ev['y'] - pos[1]) > 1e-4:
                    ev['x'], ev['y'] = pos
                    touched_trails.add(id(rec['owner']))
                    moved = True
        for rec in attach:
            if rec['kind'] != 'follow' or rec['leader'] not in leader_new:
                continue
            pos = leader_new[rec['leader']]
            st = rec['item'].get_state()
            cur = st[rec['key']]
            if math.hypot(cur[0] - pos[0], cur[1] - pos[1]) > 1e-4:
                st[rec['key']] = pos
                rec['item'].set_state(st)
                moved = True
        for e, item in self._elements:
            if id(e) in touched_trails:
                item.set_state(item.get_state())
        return moved

    def node_tool(self):
        return self._node_tool

    def trail_tool(self):
        return self._trail_tool

    def plait_tool(self):
        return self._plait_tool

    def leaf_tally_tool(self):
        return self._leaf_tally_tool

    def rect_tally_tool(self):
        return self._rect_tally_tool

    def bud_tool(self):
        return self._bud_tool

    def circle_tool(self):
        return self._circle_tool

    def cloth_figure_tool(self):
        return self._cloth_figure_tool

    def pair_flow_tool(self):
        return self._pair_flow_tool

    def junction_tool(self):
        return self._junction_tool

    def start_point_tool(self):
        return self._start_point_tool

    # ── Start Point ───────────────────────────────────────────────────────────

    def start_point(self):
        return self._start_point

    def set_start_point(self, pt):
        """Set ({'x','y'}) or remove (None) the Start Point.  Derived geometry is
        refreshed by _on_undo_redo, which the undo command triggers."""
        self._start_point = ({'x': float(pt['x']), 'y': float(pt['y'])}
                             if pt else None)
        self._start_point_layer.set_point(self._start_point)

    def _prime_narrowing(self):
        """Apply the connector width events to the trails WITHOUT moving any
        ends (used on load, before taking the attachment snapshot)."""
        from app.elements.trail import Trail
        from app.thread_tracer import connector_trail_events
        # Repeat until the events settle: attachments are recognised against
        # the CURRENT layout, so each pass gets closer to the saved one (an end
        # on a narrowed corner pin is only recognised as such once the corner
        # has narrowed).
        prev = None
        for _ in range(4):
            events = connector_trail_events(list(self._elements))
            key = sorted((tid, round(e['x'], 6), round(e['y'], 6), e['count'], e['is_cut'])
                         for tid, evs in events.items() for e in evs)
            if key == prev:
                break
            prev = key
            for elem, item in self._elements:
                if isinstance(elem, Trail) and events.get(id(elem)):
                    elem.implicit_events = events[id(elem)]
                    elem.compute_geometry()
                    item.update_data(elem)

    def snapshot_connector_attachments(self):
        """Which trail pin each connector end sits on — taken BEFORE any trail
        geometry is rebuilt, so recompute_connector_widths can keep the ends
        on their pins."""
        # Half a pin spacing: an end that close to a pin is attached to it
        # (attachment detection itself allows 3 mm); same-side pins are a full
        # spacing apart, so the nearest pin is unambiguous.
        recs = [r for r in self._snapshot_pin_attachments(tol=0.5 * pin_spacing_mm())
                if r['kind'] in ('end', 'follow')]
        from app.elements.trail import Trail
        for r in recs:
            t = r.get('trail')
            if t is not None:
                r['was_narrowing'] = t.varies_width()
        return recs

    def recompute_start_anchors(self):
        """Hand the Start Point to the closed loop it sits on (if any), so that
        loop can narrow/widen.  A loop whose anchor changes is recomputed here;
        loops with connector events are recomputed again by
        recompute_connector_widths anyway."""
        import math
        from app.elements.trail import Trail
        sp = self._start_point
        owner = None
        if sp is not None:
            best = None
            for elem, _ in self._elements:
                if not isinstance(elem, Trail) or not elem.closed:
                    continue
                reach = elem.half_width + pin_spacing_mm()
                for x, y in elem.centerline:
                    d = math.hypot(x - sp['x'], y - sp['y'])
                    if d <= reach and (best is None or d < best):
                        best, owner = d, elem
        for elem, item in self._elements:
            if not isinstance(elem, Trail):
                continue
            new = (sp['x'], sp['y']) if elem is owner else None
            if getattr(elem, 'start_anchor', None) != new:
                elem.start_anchor = new
                if elem.closed:
                    elem.compute_geometry()
                    item.update_data(elem)

    # ── Merge/split junction markers (Phase C M2) ─────────────────────────────

    def junction_markers(self):
        return self._junction_markers

    _MARKER_EPS_MM = 0.05

    def find_junction_marker(self, x, y, eps_mm=None):
        """Index of the marker within eps of (x, y), else None."""
        eps = self._MARKER_EPS_MM if eps_mm is None else eps_mm
        best_i, best_d2 = None, eps * eps
        for i, m in enumerate(self._junction_markers):
            d2 = (m['x'] - x) ** 2 + (m['y'] - y) ** 2
            if d2 <= best_d2:
                best_d2, best_i = d2, i
        return best_i

    def add_junction_marker(self, marker):
        if self.find_junction_marker(marker['x'], marker['y']) is None:
            self._junction_markers.append({'x': float(marker['x']),
                                           'y': float(marker['y'])})
        self._refresh_after_marker_change()

    def remove_junction_marker(self, marker):
        i = self.find_junction_marker(marker['x'], marker['y'])
        if i is not None:
            self._junction_markers.pop(i)
        self._refresh_after_marker_change()

    # ── Document points that ride on trails (Start Point, junction markers) ──

    def doc_point_anchors(self):
        """Record what the Start Point and each merge/split marker sit on,
        BEFORE elements are moved / scaled / rotated, so reanchor_doc_points
        can carry them along.  The Start Point sits on a trail pin: remember
        that trail, the pin's edge and how far round (as a fraction, since
        scaling re-lays the pins at the thread's spacing).  A marker sits at
        trail ends: remember each end's position."""
        from app.elements.trail import Trail, _polyline_arcs
        from app.thread_tracer import _CONN_SNAP_MM
        trails = [e for e, _ in self._elements if isinstance(e, Trail)]
        rec = {'start': None, 'markers': []}
        sp = self._start_point
        if sp is not None:
            best = None
            for t in trails:
                if len(t.centerline) < 2:
                    continue
                total = _polyline_arcs(t.centerline)[-1] or 1.0
                for p in t.pin_positions:
                    if 'arc' not in p or p.get('suppressed'):
                        continue
                    d = math.hypot(p['x'] - sp['x'], p['y'] - sp['y'])
                    if d < 0.5 and (best is None or d < best[0]):
                        best = (d, t, p.get('side'), p['arc'] / total,
                                [tuple(w) for w in t.waypoints])
            if best is not None:
                rec['start'] = best[1:]
        for m in self._junction_markers:
            ends = []
            for t in trails:
                if t.closed or len(t.waypoints) < 2:
                    continue
                for idx in (0, -1):
                    w = t.waypoints[idx]
                    if math.hypot(w[0] - m['x'], w[1] - m['y']) < _CONN_SNAP_MM:
                        ends.append((t, idx, (float(w[0]), float(w[1]))))
            rec['markers'].append((m, (m['x'], m['y']), ends))
        return rec

    def end_pin_attachments(self, items):
        """Before scaling / rotating `items`: which pin of a trail among them
        each tally/plait end among them sits on, as [(item, key, trail, side)].
        A trail's width comes from its pairs and its pins from the thread, so
        they don't scale with the shape — the ends must be put back on pins.
        Each record also carries the pin it was on, (x, y), so ends sharing a
        pin stay together and ends on different pins stay apart."""
        from app.elements.trail import Trail
        sel = set(items)
        trails = [e for e, it in self._elements if isinstance(e, Trail) and it in sel]
        tol = 0.5 * pin_spacing_mm()
        recs = []
        for e, item in self._elements:
            if item not in sel:
                continue
            keys = self._CONNECTOR_END_KEYS.get(getattr(e, 'element_type', None))
            if not keys:
                continue
            st = item.get_state()
            for key in keys:
                x, y = st[key]
                best = None
                for t in trails:
                    for p in t.pin_positions:
                        if p.get('suppressed'):
                            continue
                        d = math.hypot(p['x'] - x, p['y'] - y)
                        if d < tol and (best is None or d < best[0]):
                            best = (d, t, p.get('side'), (p['x'], p['y']))
                if best is not None:
                    recs.append((item, key, best[1], best[2], best[3]))
        return recs

    def resnap_end_pins(self, recs):
        """After scaling / rotating: put each recorded end on the nearest pin
        on the same edge of its trail.  Ends that shared a pin get one pin
        together; no two former pins end up on the same pin (nearest first).
        Returns True if anything moved."""
        groups = {}
        for rec in recs:
            item, key, t, side, old_pin = rec
            groups.setdefault((id(t), side, old_pin), []).append(rec)
        # Where each group's ends are now (they moved together, so any one).
        todo = []
        for (tid, side, _old), members in groups.items():
            item, key, t, side, _ = members[0]
            x, y = item.get_state()[key]
            pins = [p for p in t.pin_positions
                    if not p.get('suppressed') and p.get('side') == side] or \
                   [p for p in t.pin_positions if not p.get('suppressed')]
            for p in pins:
                todo.append((math.hypot(p['x'] - x, p['y'] - y), id(members[0]),
                             members, (p['x'], p['y']), id(t)))
        todo.sort(key=lambda r: r[0])
        placed, used = set(), set()
        moved = False
        for _d, gid, members, pos, tid in todo:
            if gid in placed or (tid, pos) in used:
                continue
            placed.add(gid)
            used.add((tid, pos))
            for item, key, *_ in members:
                st = item.get_state()
                x, y = st[key]
                if math.hypot(pos[0] - x, pos[1] - y) > 1e-6:
                    st[key] = pos
                    item.set_state(st)
                    moved = True
        return moved

    def reanchor_doc_points(self, rec):
        """After a move / scale / rotate: put the Start Point back on its
        trail (same edge, same fraction of the way round, on a pin) and move
        each marker with a trail end it sat on that moved.  Only points whose
        trail actually changed move.  Returns True if anything moved."""
        from app.elements.trail import _polyline_arcs
        moved = False
        elems = {id(e) for e, _ in self._elements}
        if rec['start'] is not None:
            t, side, frac, old_wps = rec['start']
            if id(t) in elems and [tuple(w) for w in t.waypoints] != old_wps \
                    and len(t.centerline) >= 2:
                total = _polyline_arcs(t.centerline)[-1] or 1.0
                pins = [p for p in t.pin_positions
                        if 'arc' in p and not p.get('suppressed')
                        and p.get('side') == side] or \
                       [p for p in t.pin_positions if 'arc' in p]
                if pins:
                    p = min(pins, key=lambda p: abs(p['arc'] / total - frac))
                    self.set_start_point({'x': p['x'], 'y': p['y']})
                    moved = True
        for m, (ox, oy), ends in rec['markers']:
            for t, idx, (ex, ey) in ends:
                if id(t) not in elems:
                    continue
                nx, ny = t.waypoints[idx]
                if math.hypot(nx - ex, ny - ey) > 1e-6:
                    m['x'], m['y'] = ox + (nx - ex), oy + (ny - ey)
                    moved = True
                    break
        if moved:
            self._marker_layer.set_markers(self._junction_markers)
        return moved

    def _refresh_after_marker_change(self):
        """Redraw the marker overlay.  The derived layers (merge widths, threads,
        warnings) are recomputed by _on_undo_redo, which the marker undo command
        triggers when it's pushed/undone."""
        self._marker_layer.set_markers(self._junction_markers)

    def prune_orphaned_markers(self):
        """Drop junction markers that no longer have any trail end near them —
        e.g. after their trails were deleted, which would otherwise leave a
        stranded diamond that only the Merge/Split tool could remove.  A marker
        can only be created snapped to a trail endpoint, so 'no trail near it'
        always means orphaned.  Returns the removed markers (for undo)."""
        import math
        from app.elements.trail import Trail
        from app.thread_tracer import _CONN_SNAP_MM
        trails = [e for e, _ in self._elements
                  if isinstance(e, Trail) and not e.closed and len(e.waypoints) >= 2]

        def has_trail(m):
            for t in trails:
                for wp in (t.waypoints[0], t.waypoints[-1]):
                    if math.hypot(wp[0] - m['x'], wp[1] - m['y']) <= _CONN_SNAP_MM:
                        return True
            return False

        removed = [dict(m) for m in self._junction_markers if not has_trail(m)]
        for m in removed:
            self.remove_junction_marker(m)
        return removed

    def recompute_merge_pairs(self):
        """Derive each merge output trail's pair count from its incoming trails
        (Phase C M2 auto-set).  A merge junction (one outflow trail, ≥1 inflow)
        gives its output trail `implicit_starting_pairs` = the sum of the inflow
        trails' pair counts — so the user never types C's width; C = A + B, and
        the (pairs-1) width rule draws in the demoted worker automatically.

        Split junctions (>1 outflow) are left alone: how a trunk's pairs divide
        across the arms is the user's design choice, validated not auto-set.
        Runs before recompute_connector_widths so connector detection sees the
        merged width.  Derived state — not saved, not in the undo stack.
        """
        from app.elements.trail import Trail
        from app.thread_tracer import _build_marker_junctions

        trail_items = {id(e): (e, it) for e, it in self._elements
                       if isinstance(e, Trail)}
        trails = [e for e, _ in trail_items.values()]
        old = {id(t): t.implicit_starting_pairs for t in trails}
        for t in trails:
            t.implicit_starting_pairs = None

        mjs = _build_marker_junctions(self._junction_markers, trails) \
            if self._junction_markers else []
        for _ in range(10):                       # fixpoint for chained merges
            changed = False
            for mj in mjs:
                if len(mj['outflow']) == 1 and mj['inflow']:
                    out_t = mj['outflow'][0]['trail']
                    total = sum(r['trail'].effective_starting_pairs()
                                for r in mj['inflow'])
                    if out_t.implicit_starting_pairs != total:
                        out_t.implicit_starting_pairs = total
                        changed = True
            if not changed:
                break

        for t in trails:
            if t.implicit_starting_pairs != old[id(t)]:
                t.compute_geometry()
                trail_items[id(t)][1].update_data(t)

    def recompute_merge_geometry(self):
        """Bend each junction LEG near the join so it runs adjacent to the single
        wide TRUNK (outer edge continuous), instead of the legs converging to the
        centre point and the trunk popping to full width.  This is the real-lace
        join geometry (Underwood Lesson 12): the trails run side by side and
        become one at the join pin; outer edges continuous, inner edges meet.

        Serves BOTH a **merge** (≥2 inflow legs + 1 outflow trunk — the legs
        arrive and continue as the trunk) and a **split / divide** (1 inflow
        trunk + ≥2 outflow legs — the trunk parts into the legs).  Same
        construction: the multi-side trails are the legs, the single-side trail
        is the trunk.  `_apply_merge_reshape` reverses on each leg's join end, so
        the trunk's into-body direction works as the tangent for both.

        Sets each leg's derived `merge_reshape` (a centreline bend to a target
        offset from the marker by trunk_half_width − leg_half_width, arriving
        parallel to the trunk) and recomputes only the trails whose reshape
        changed.  Runs after recompute_merge_pairs (needs the trunk's auto-set
        pair count).  Derived state — not saved, not in the undo stack.
        """
        import math
        from app.elements.trail import Trail
        from app.thread_tracer import _build_marker_junctions

        trail_items = {id(e): (e, it) for e, it in self._elements
                       if isinstance(e, Trail)}
        trails = [e for e, _ in trail_items.values()]
        old = {id(t): getattr(t, 'merge_reshape', None) for t in trails}
        for t in trails:
            t.merge_reshape = None

        def half_w(pairs):
            return (max(1, pairs - 1) * pair_width_mm()) / 2.0

        def leg_body_len(t):
            pts = t.centerline if t.centerline else t.waypoints
            if len(pts) < 2:
                return 0.0
            return sum(math.hypot(pts[i][0] - pts[i-1][0], pts[i][1] - pts[i-1][1])
                       for i in range(1, len(pts)))

        def which_end(t, x, y):
            d0 = (t.waypoints[0][0] - x) ** 2 + (t.waypoints[0][1] - y) ** 2
            d1 = (t.waypoints[-1][0] - x) ** 2 + (t.waypoints[-1][1] - y) ** 2
            return 'start' if d0 <= d1 else 'end'

        def into_dir(t, end):
            # Unit vector pointing from the join end into the trail body.
            if end == 'start':
                ax, ay = t.waypoints[0]; bx, by = t.waypoints[1]
            else:
                ax, ay = t.waypoints[-1]; bx, by = t.waypoints[-2]
            dx, dy = bx - ax, by - ay
            n = math.hypot(dx, dy) or 1.0
            return dx / n, dy / n

        def trunk_and_legs(mj):
            # (trunk, [legs]) for a merge (1 outflow, ≥2 inflow) or a split
            # (1 inflow, ≥2 outflow); (None, None) otherwise.
            if len(mj['outflow']) == 1 and len(mj['inflow']) >= 2:
                return mj['outflow'][0]['trail'], [r['trail'] for r in mj['inflow']]
            if len(mj['inflow']) == 1 and len(mj['outflow']) >= 2:
                return mj['inflow'][0]['trail'], [r['trail'] for r in mj['outflow']]
            return None, None

        mjs = _build_marker_junctions(self._junction_markers, trails) \
            if self._junction_markers else []
        for mj in mjs:
            trunk, legs = trunk_and_legs(mj)
            if trunk is None:
                continue
            px, py = mj['x'], mj['y']
            d = into_dir(trunk, which_end(trunk, px, py))   # trunk into-body dir
            nx, ny = -d[1], d[0]                             # trunk left normal
            h_trunk = half_w(trunk.effective_starting_pairs())
            for leg in legs:
                if len(leg.waypoints) < 2:
                    continue
                delta = h_trunk - half_w(leg.effective_starting_pairs())
                if delta <= 1e-6:
                    continue
                leg_end = which_end(leg, px, py)
                nb = leg.waypoints[1] if leg_end == 'start' else leg.waypoints[-2]
                side = 1.0 if ((nb[0] - px) * nx + (nb[1] - py) * ny) >= 0 else -1.0
                target = (px + side * delta * nx, py + side * delta * ny)
                leg.merge_reshape = {
                    'end': leg_end, 'target': target, 'tangent': d,
                    # Long blend so the outer edge sweeps in like physical
                    # thread rather than kinking; clamped to most of the leg.
                    'blend_len': min(leg_body_len(leg) * 0.85,
                                     max(6.0 * delta, 18.0)),
                }

        for t in trails:
            if getattr(t, 'merge_reshape', None) != old[id(t)]:
                t.compute_geometry()
                trail_items[id(t)][1].update_data(t)

        # Tidy the join: converge the two legs' inner edges to a single notch.
        for mj in mjs:
            trunk, legs = trunk_and_legs(mj)
            if trunk is not None and len(legs) == 2:
                self._tidy_merge_notch(mj, trunk, legs, trail_items)

    def _tidy_merge_notch(self, mj, trunk, legs, trail_items):
        """For a two-leg junction (merge or split), make both legs' INNER edges
        converge to a single notch point (the midpoint of their tips ≈ the join
        pin), instead of overrunning into a crossed lens or ending short with a
        gap.  Each inner edge is trimmed of any points past the notch (measured
        along the trunk's into-body direction) and ended exactly at the notch;
        inner pins past the notch are suppressed (hidden from the pricking).
        Idempotent."""
        import math
        px, py = mj['x'], mj['y']

        # Trunk downstream direction d at the join (points into the trunk body).
        if (trunk.waypoints[0][0]-px)**2 + (trunk.waypoints[0][1]-py)**2 <= \
           (trunk.waypoints[-1][0]-px)**2 + (trunk.waypoints[-1][1]-py)**2:
            (ax, ay), (bx, by) = trunk.waypoints[0], trunk.waypoints[1]
        else:
            (ax, ay), (bx, by) = trunk.waypoints[-1], trunk.waypoints[-2]
        dx, dy = bx - ax, by - ay
        dn = math.hypot(dx, dy) or 1.0
        dx, dy = dx / dn, dy / dn

        info = []
        for leg in legs:
            it = trail_items.get(id(leg))
            if it is None or not leg.left_edge or not leg.right_edge:
                return
            e0 = (leg.waypoints[0][0]-px)**2 + (leg.waypoints[0][1]-py)**2
            e1 = (leg.waypoints[-1][0]-px)**2 + (leg.waypoints[-1][1]-py)**2
            join_end = 'start' if e0 <= e1 else 'end'
            lp = leg.left_edge[0][0] if join_end == 'start' else leg.left_edge[0][-1]
            rp = leg.right_edge[0][0] if join_end == 'start' else leg.right_edge[0][-1]
            is_left = ((lp[0]-px)**2 + (lp[1]-py)**2) <= ((rp[0]-px)**2 + (rp[1]-py)**2)
            inner = leg.left_edge[0] if is_left else leg.right_edge[0]
            oriented = list(inner) if join_end == 'end' else list(reversed(inner))
            info.append({'leg': leg, 'item': it[1], 'join_end': join_end,
                         'is_left': is_left, 'side': 'a' if is_left else 'b',
                         'oriented': oriented, 'tip': oriented[-1]})

        t0, t1 = info[0]['tip'], info[1]['tip']
        notch = ((t0[0] + t1[0]) / 2.0, (t0[1] + t1[1]) / 2.0)
        # Trim the last stretch and let the inner edge converge straight into the
        # notch, instead of running flat then jumping to it (which made a beak).
        converge = pair_width_mm() * 1.3

        candidates = []                       # near-notch inner pins, for the join pin
        for inf in info:
            oriented = inf['oriented']
            # Keep the body up to the notch (drop points downstream of it)...
            kept = [p for p in oriented
                    if (p[0]-notch[0]) * dx + (p[1]-notch[1]) * dy <= 1e-9]
            if not kept:
                kept = [oriented[0]]
            # ...then drop the flat tail within `converge` of the notch so the
            # final segment is one clean diagonal into it (a proper V notch).
            while len(kept) > 1 and \
                    math.hypot(kept[-1][0]-notch[0], kept[-1][1]-notch[1]) < converge:
                kept.pop()
            trimmed = kept + [notch]
            new_poly = trimmed if inf['join_end'] == 'end' else list(reversed(trimmed))
            leg = inf['leg']
            if inf['is_left']:
                leg.left_edge = [new_poly]
            else:
                leg.right_edge = [new_poly]
            # Hide inner pins past the notch OR in the trimmed converge zone.
            # Use a dedicated flag so crossing-suppression (which runs next and
            # rewrites 'suppressed') preserves it — see _apply_pin_suppression.
            for p in leg.pin_positions:
                if p.get('side') != inf['side']:
                    continue
                past = (p['x']-notch[0]) * dx + (p['y']-notch[1]) * dy > 1e-9
                near = math.hypot(p['x']-notch[0], p['y']-notch[1]) < converge
                p['notch_hidden'] = bool(past or near)
                if p['notch_hidden']:
                    p['suppressed'] = True
                if near and not past:
                    candidates.append(
                        (math.hypot(p['x']-notch[0], p['y']-notch[1]), p))

        # The join is worked with ONE pin between the two workers (Underwood
        # Lesson 12).  Keep the nearest hidden inner pin, move it onto the notch,
        # and un-hide it — the redundant ones stay hidden.
        if candidates:
            candidates.sort(key=lambda t: t[0])
            jp = candidates[0][1]
            jp['x'], jp['y'] = notch[0], notch[1]
            jp['corner'] = True
            jp['notch_hidden'] = False
            jp['suppressed'] = False

        for inf in info:
            inf['item'].update_data(inf['leg'])

    def recompute_pair_labels(self):
        """Position a pair-count label just inside each trail's start.

        Shows `effective_starting_pairs()` so a merge's auto-set output count is
        visible.  The label sits a little way along the trail from its start and
        offset to one side, so numbers near a shared junction don't stack on the
        endpoint.  Derived state — not saved, not in the undo stack.  Runs after
        recompute_merge_pairs so the effective counts are current.
        """
        import math
        from app.elements.trail import Trail

        labels = []
        for e, _ in self._elements:
            if not isinstance(e, Trail):
                continue
            pts = e.pair_count_points()
            if not pts:
                continue
            # A loop with the Start Point on it is worked as two trails of
            # n pairs each from the start: label "n + n = 2n" beside the start.
            if e.closed and e.start_anchor is not None and e.centerline:
                n = e.effective_starting_pairs()
                ax, ay = e.start_anchor
                cl = e.centerline
                # Just OUTSIDE the loop at the start (away from its middle),
                # shifted left of the flag so it covers no pins or edges.
                mx = sum(p[0] for p in cl) / len(cl)
                my = sum(p[1] for p in cl) / len(cl)
                ox, oy = ax - mx, ay - my
                d = math.hypot(ox, oy) or 1.0
                ox, oy = ox / d, oy / d
                labels.append({'x': ax + ox * 4.0 - 9.0, 'y': ay + oy * 4.0,
                               'count': f"{n} + {n} = {2 * n}"})
                for ex, ey, cnt in pts[1:]:
                    labels.append(self._event_label(e, ex, ey, cnt))
                continue
            # First point = trail start: offset a little way into the trail and
            # to one side so it clears the endpoint / any junction diamond.
            sx, sy, scount = pts[0]
            (ax, ay), (nx, ny) = e.waypoints[0], e.waypoints[1]
            dx, dy = nx - ax, ny - ay
            d = math.hypot(dx, dy) or 1.0
            ux, uy = dx / d, dy / d          # unit along, into the trail
            px, py = -uy, ux                 # unit perpendicular (left)
            labels.append({'x': sx + ux * 4.5 + px * 2.6,
                           'y': sy + uy * 4.5 + py * 2.6, 'count': scount})
            # Remaining points = manual add/cut pins: drop the running count
            # below-right of the pin, clear of the +N/−N glyph (up-right).
            for ex, ey, cnt in pts[1:]:
                labels.append(self._event_label(e, ex, ey, cnt))
        self._pair_count_layer.set_labels(labels)

    @staticmethod
    def _event_label(trail, ex, ey, cnt):
        """Running-count label for a manual add/cut at (ex, ey): just OUTSIDE
        the trail beside its pin, so it covers neither the band (where the
        thread layer draws tie-off marks) nor the pins."""
        import math
        pins = [p for p in trail.pin_positions if not p.get('suppressed')]
        if pins:
            pin = min(pins, key=lambda p: math.hypot(p['x'] - ex, p['y'] - ey))
            other = [p for p in pins if p.get('side') != pin.get('side')]
            if other:
                opp = min(other, key=lambda p: math.hypot(p['x'] - pin['x'],
                                                          p['y'] - pin['y']))
                ux, uy = pin['x'] - opp['x'], pin['y'] - opp['y']
                d = math.hypot(ux, uy)
                if d > 1e-6:
                    ux, uy = ux / d, uy / d
                    x, y = pin['x'] + ux * 3.4, pin['y'] + uy * 3.4
                    if abs(uy) < 0.7:
                        y += 2.6        # below the +N/−N glyph (up-right of pin)
                    return {'x': x, 'y': y, 'count': cnt}
        return {'x': ex + 2.2, 'y': ey + 2.4, 'count': cnt}

    def _on_undo_redo(self):
        """Rebuild tool handles + derived state after any undo/redo."""
        self.recompute_derived()

    def recompute_derived(self):
        """Re-derive narrowing, junctions, threads, labels etc. from the
        elements' current state, and refresh the active tool's handles."""
        attach = self.snapshot_connector_attachments()
        self.recompute_start_anchors()
        self.recompute_merge_pairs()
        self.recompute_connector_widths(attach)
        self.recompute_merge_geometry()
        self.recompute_crossings()
        self.recompute_windmills()
        self.recompute_buds()
        self.recompute_threads()
        self.recompute_warnings()
        self.recompute_pair_labels()
        if self._current_tool is self._node_tool:
            self._node_tool._remove_handles()
            self._node_tool._build_handles()
        elif self._current_tool is self._select_tool:
            self._select_tool._update_handles()

    # ── Auto-narrow (derived state) ───────────────────────────────────────────

    def recompute_connector_widths(self, attach=None):
        """Re-derive each trail's implicit width events from connector
        attachments and recompute the affected trails' geometry (auto-narrow,
        Phase C Step 2), keeping attached tally/plait ends ON their pins.

        1. Note which trail pin (side + position along the trail) every
           connector end / manual event sits on — full-width or narrowed.
        2. Clear implicit events, recompute every trail at full width and put
           the attached ends back on their full-width pins, so attachment
           detection is exact however far an edge had narrowed.
        3. Detect mid-edge attachments, set the implicit events, recompute the
           trails that have any.
        4. Move attached ends onto the (possibly narrowed) pin at the same
           place — so where a trail narrows, the tallies/plaits on that edge
           follow it in.  Pins along a trail keep their positions, only their
           offset changes, so (side, arc) finds the same pin in every layout.

        Closed loops narrow only when the Start Point is on them.
        """
        from app.elements.trail import Trail
        from app.thread_tracer import connector_trail_events

        if attach is None:
            attach = self.snapshot_connector_attachments()

        def narrowing_only(recs):
            """Keep ends on trails that narrow/widen (now or before this
            recompute) — elsewhere the pins don't move, so leave ends alone
            rather than nudging slightly-off ends on every load."""
            keep = [r for r in recs if r['kind'] == 'end'
                    and (r.get('was_narrowing') or r['trail'].varies_width())]
            leaders = {r['old'] for r in keep}
            keep += [r for r in recs if r['kind'] == 'follow'
                     and r['leader'] in leaders]
            return keep

        trail_items = {}
        for elem, item in self._elements:
            if isinstance(elem, Trail):
                trail_items[id(elem)] = (elem, item)
                if elem.implicit_events:
                    elem.implicit_events = []
                    elem.compute_geometry()
                    item.update_data(elem)
        if attach:
            self._reattach_pins(narrowing_only(attach))

        events_by_trail = connector_trail_events(list(self._elements))

        # An end that counts as leaving/joining a trail that will narrow is put
        # exactly ON its pin (it may have been drawn up to 3 mm off), so it can
        # then follow that pin in — otherwise it would be left floating.
        from app.thread_tracer import connector_trail_attachments
        items_by_elem = {id(e): it for e, it in self._elements}
        snapped = False
        for att in connector_trail_attachments(list(self._elements)):
            t = att['trail']
            will_vary = bool(events_by_trail.get(id(t)) or t.free_events) and \
                (not t.closed or t.start_anchor is not None)
            item = items_by_elem.get(id(att['elem']))
            if not will_vary or item is None:
                continue
            st = item.get_state()
            if att['loc'] not in st:
                continue
            x, y = st[att['loc']]
            if math.hypot(x - att['x'], y - att['y']) > 1e-6:
                st[att['loc']] = (att['x'], att['y'])
                item.set_state(st)
                snapped = True
        if snapped:
            events_by_trail = connector_trail_events(list(self._elements))
        attach = self.snapshot_connector_attachments()

        changed = False
        for tid, (elem, item) in trail_items.items():
            ev = events_by_trail.get(tid, [])
            if ev:
                elem.implicit_events = ev
                elem.compute_geometry()
                item.update_data(elem)
                changed = True
        if attach and changed:
            self._reattach_pins(narrowing_only(attach))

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
        self._reroute_workers_through_crossings(trails)

    def recompute_windmills(self):
        """Rebuild windmill centre pins from crossing plait bodies (Arc 4).

        A windmill is where plaits cross (Underwood Fig 1d) — the pricking marks
        it with one centre pin, its kind (windmill / six-pair) derived from how
        many plaits meet.  Auto-detected from geometry like trail crossings;
        derived state — not saved, not in the undo stack.  Rebuilt wholesale each
        cycle (windmills are few and cheap).
        """
        from app.elements.plait import Plait
        from app.elements.windmill import Windmill, WindmillItem
        from app.geometry.plait_crossings import find_plait_crossings

        for _, item in self._windmills:
            self._scene.removeItem(item)
        self._windmills = []

        from app.elements.bud import Bud, BUD_CAPTURE_MM
        import math as _math
        plaits = [e for e, _ in self._elements if isinstance(e, Plait)]
        bud_centers = [e.center for e, _ in self._elements if isinstance(e, Bud)]
        for node in find_plait_crossings(plaits):
            px, py = node['P']
            # A crossing that sits on a bud belongs to the bud, not a windmill.
            if any(_math.hypot(px - bx, py - by) < BUD_CAPTURE_MM
                   for bx, by in bud_centers):
                continue
            wm = Windmill(node['P'], node['n_plaits'])
            item = WindmillItem(wm)
            self._scene.addItem(item)
            self._windmills.append((wm, item))

    def recompute_buds(self):
        """Derive each bud's ring from the plaits it captures (Arc 4).

        A plait feeds a bud when its BODY passes within the bud's capture radius
        of the centre — this catches both plaits drawn *to* the bud and plaits
        drawn *across* it (the user's flow: draw plaits between figures, drop a
        bud on the crossing).  Each plait is treated as TERMINATING at the ring
        (Underwood: plaits stop at the bud, their pairs rewoven): every plait
        endpoint that lies OUTSIDE the bud contributes one ring pin, on the ring
        in that endpoint's bearing.  So a plait ending at the bud = 1 spoke; a
        plait passing through = 2 spokes (in one side, out the other — balanced).

        The ring scales with the number of spokes.  Derived state — the centre is
        saved; radius / ring pins rebuilt each cycle.
        """
        import math
        from app.elements.bud import Bud, BUD_CAPTURE_MM
        from app.elements.plait import Plait

        def pt_seg_dist(px, py, ax, ay, bx, by):
            dx, dy = bx - ax, by - ay
            L2 = dx * dx + dy * dy
            if L2 < 1e-12:
                return math.hypot(px - ax, py - ay)
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
            return math.hypot(px - (ax + t * dx), py - (ay + t * dy))

        buds = [(e, it) for e, it in self._elements if isinstance(e, Bud)]
        plaits = [e for e, _ in self._elements if isinstance(e, Plait)]
        for bud, item in buds:
            cx, cy = bud.center
            bearings = []
            pairs_in = pairs_out = 0
            for p in plaits:
                if pt_seg_dist(cx, cy, p.start[0], p.start[1],
                               p.end[0], p.end[1]) >= BUD_CAPTURE_MM:
                    continue                       # not this bud's plait
                for (ex, ey), state in (((p.start), p.direction_start),
                                        ((p.end), p.direction_end)):
                    if math.hypot(ex - cx, ey - cy) >= BUD_CAPTURE_MM:
                        bearings.append(math.atan2(ey - cy, ex - cx))  # outward spoke
                        # ▶ at the outward end: 'entry' = pairs enter the plait
                        # there and flow toward the bud (inflow); 'exit' = pairs
                        # leave the plait there, i.e. flow out of the bud.
                        if state == 'entry':
                            pairs_in += 2
                        else:
                            pairs_out += 2
            n = len(bearings)
            bud.n_plaits = n
            bud.pairs_in = pairs_in
            bud.pairs_out = pairs_out
            if n == 0:
                bud.radius = 0.0
                bud.ring_pins = []
            else:
                bud.radius = max(2.4, n * pin_spacing_mm() / (2 * math.pi))
                bud.ring_pins = [(cx + bud.radius * math.cos(a),
                                  cy + bud.radius * math.sin(a)) for a in bearings]
            item.update_data(bud)

    def _reroute_workers_through_crossings(self, trails):
        """Route each crossing trail's worker through the crossing's 4 pins
        instead of the now-suppressed inner pins (Phase C M3).

        `worker_order` is baked at pin-placement, before crossings exist, so it
        still zig-zags to the pins that later get suppressed inside the overlap —
        the tracer then draws the worker straight through the dead overlap.  Here
        we replace that suppressed run with the crossing's 4 pins, ordered along
        the trail's travel direction: both trails share the 4 pins but visit them
        in different zig-zag orders (the interweave — Underwood Fig 6a).  Derived
        state; recomputed each cycle after _apply_pin_suppression.
        """
        import math
        id_map = {t.id: t for t, _ in trails}
        for cr, _ in self._crossings:
            ids = getattr(cr, '_trail_ids', None)
            if not ids:
                continue
            px, py = cr.P
            pins = [(float(x), float(y)) for x, y in cr.pins()]
            R = max(math.hypot(x - px, y - py) for x, y in pins) \
                + 0.5 * pin_spacing_mm()
            for tid in ids:
                t = id_map.get(tid)
                if t is None or not t.worker_order:
                    continue
                wo = t.worker_order
                inside = [k for k, (x, y) in enumerate(wo)
                          if math.hypot(x - px, y - py) <= R]
                if not inside:
                    continue
                lo, hi = min(inside), max(inside)
                before = wo[lo - 1] if lo > 0 else None
                after = wo[hi + 1] if hi + 1 < len(wo) else None
                if before and after:
                    tx, ty = after[0] - before[0], after[1] - before[1]
                elif before:
                    tx, ty = px - before[0], py - before[1]
                elif after:
                    tx, ty = after[0] - px, after[1] - py
                else:
                    tx, ty = 1.0, 0.0
                ordered = sorted(pins, key=lambda q: (q[0] - px) * tx
                                                     + (q[1] - py) * ty)
                t.worker_order = wo[:lo] + ordered + wo[hi + 1:]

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
            zones.append((cr.P, max_corner + 0.5 * pin_spacing_mm()))

        for trail, item in trails:
            changed = False
            for pin in trail.pin_positions:
                was = pin.get('suppressed', False)
                now = pin.get('notch_hidden', False)   # keep merge/split notch hides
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

    def selected_single_trail(self):
        """The Trail if exactly one trail is selected, else None (for the
        edit-after-draw pair-count editor)."""
        from app.elements.trail import TrailItem
        sel = [i for i in self._scene.selectedItems()
               if isinstance(i, TrailItem)]
        return sel[0].element if len(sel) == 1 else None

    def change_trail_pairs(self, trail, new_pairs):
        """Set an existing trail's starting pair count (undo-able)."""
        from app.undo_commands import SetTrailPairsCommand
        if trail is None or int(new_pairs) == trail.starting_pairs:
            return
        self._undo_stack.push(SetTrailPairsCommand(self, trail, int(new_pairs)))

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
        from app.thread_tracer import trace_pattern_full
        self._thread_layer.set_paths(*trace_pattern_full(self))

    def toggle_thread_layer(self, checked=None):
        """Show or hide the thread layer, recomputing on first show."""
        visible = not self._thread_layer.isVisible()
        self._thread_layer.setVisible(visible)
        if visible:
            from app.thread_tracer import trace_pattern_full
            self._thread_layer.set_paths(*trace_pattern_full(self))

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

    def _zoom_at(self, factor, view_pos):
        """Multiply the zoom by `factor`, keeping the scene point under
        `view_pos` (viewport pixel coords) fixed on screen."""
        new_zoom = max(ZOOM_MIN, min(ZOOM_MAX, self._zoom * factor))
        if new_zoom == self._zoom:
            return
        anchor_scene = self.mapToScene(view_pos.toPoint())
        old = self.transformationAnchor()
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self._zoom = new_zoom
        self._update_transform()
        self.setTransformationAnchor(old)
        # Scroll so the anchor point lands back under the cursor/fingers.
        drift = self.mapFromScene(anchor_scene) - view_pos.toPoint()
        h = self.horizontalScrollBar()
        v = self.verticalScrollBar()
        h.setValue(h.value() + drift.x())
        v.setValue(v.value() + drift.y())

    def _scroll_by(self, dx, dy):
        h = self.horizontalScrollBar()
        v = self.verticalScrollBar()
        h.setValue(h.value() - int(round(dx)))
        v.setValue(v.value() - int(round(dy)))

    def wheelEvent(self, event):
        """Standard touchpad/mouse behaviour:
        - two-finger swipe (touchpad) or mouse wheel  → move around the page
        - Shift + mouse wheel                         → move sideways
        - Ctrl + swipe / wheel                        → zoom at the cursor
        (Pinch-to-zoom arrives separately, see _handle_native_gesture.)"""
        pos = event.position()
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            dy = event.angleDelta().y()
            if dy:
                # 120 units = one mouse-wheel notch = one ZOOM_STEP.
                self._zoom_at(ZOOM_STEP ** (dy / 120.0), pos)
            event.accept()
            return
        pd = event.pixelDelta()
        if not pd.isNull():
            # Touchpad: smooth pixel-precise scrolling.
            self._scroll_by(pd.x(), pd.y())
        else:
            ad = event.angleDelta()
            dx, dy = ad.x(), ad.y()
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier and dx == 0:
                dx, dy = dy, 0
            # One wheel notch (120) scrolls ~ 3 lines' worth.
            self._scroll_by(dx * 0.5, dy * 0.5)
        event.accept()

    def _handle_native_gesture(self, event):
        """Touchpad pinch → zoom around the fingers. Returns True if handled."""
        if event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
            pos = self.viewport().mapFromGlobal(event.globalPosition().toPoint())
            self._zoom_at(1.0 + event.value(), QPointF(pos))
            event.accept()
            return True
        if event.gestureType() == Qt.NativeGestureType.SmartZoomNativeGesture:
            self.fit_page()
            event.accept()
            return True
        return False

    def viewportEvent(self, event):
        if event.type() == QEvent.Type.NativeGesture:
            if self._handle_native_gesture(event):
                return True
        return super().viewportEvent(event)

    def event(self, event):
        if event.type() == QEvent.Type.NativeGesture:
            if self._handle_native_gesture(event):
                return True
        return super().event(event)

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
        elif key == Qt.Key.Key_R and not event.isAutoRepeat():
            self.set_tool_by_name("rect_tally")
        elif key == Qt.Key.Key_B and not event.isAutoRepeat():
            self.set_tool_by_name("bud")
        elif key == Qt.Key.Key_O and not event.isAutoRepeat():
            self.set_tool_by_name("circle")
        elif key == Qt.Key.Key_C and not event.isAutoRepeat():
            self.set_tool_by_name("cloth_figure")
        elif key == Qt.Key.Key_S and not event.isAutoRepeat():
            self.set_tool_by_name("select")
        elif key == Qt.Key.Key_N and not event.isAutoRepeat():
            self.set_tool_by_name("node")
        elif key == Qt.Key.Key_F and not event.isAutoRepeat():
            self.set_tool_by_name("pair_flow")
        elif key == Qt.Key.Key_M and not event.isAutoRepeat():
            self.set_tool_by_name("junction")
        elif key == Qt.Key.Key_Period and not event.isAutoRepeat():
            self.set_tool_by_name("start_point")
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

    def refresh_cursor(self):
        """Re-assert the current tool's pointer.  On Wayland, after a dialog
        (Save, Open, Thread…) closes, the window doesn't always re-send its
        pointer, leaving e.g. the dialog-edge resize arrow showing.  Clearing
        any override and flicking the cursor forces it to be re-sent."""
        from app.tools.transform_handles import clear_override_cursor
        clear_override_cursor()
        shape = self.cursor().shape()
        other = (Qt.CursorShape.ArrowCursor if shape != Qt.CursorShape.ArrowCursor
                 else Qt.CursorShape.CrossCursor)
        self.setCursor(other)
        self.setCursor(shape)
        # Don't leave a cursor pinned on the viewport — it would override the
        # next tool's setCursor() on the canvas.
        self.viewport().unsetCursor()

    def enterEvent(self, event):
        super().enterEvent(event)
        self.refresh_cursor()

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
