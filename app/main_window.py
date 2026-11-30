import os
import json

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QGridLayout,
    QStatusBar, QLabel, QFileDialog, QMessageBox, QStackedWidget,
)

from app.ruler import (
    HRuler, VRuler, RULER_THICKNESS, UNITS, UNIT_NAMES,
    current_unit, set_current_unit, format_length,
)

from app.canvas import LaceCanvas
from app.toolbar import ToolBar
from app.tool_options_bar import ToolOptionsBar
from app.properties_panel import PropertiesPanel
from app.start_page import StartPage


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Bedfordshire Lace Designer")
        self.resize(1280, 820)
        self.setMinimumSize(800, 600)

        self._current_path = None
        self._dirty = False

        self._build_ui()
        self._build_menus()
        self._build_status_bar()
        self._connect_signals()
        self._update_title()
        self._update_thread_label()
        # Start with no pattern open: the start page offers New / Open.
        self._set_document_open(False)

    # ── UI layout ─────────────────────────────────────────────────────────────

    def _build_ui(self):
        # Tool options bar sits between menu bar and main content
        self._options_bar = ToolOptionsBar()

        # Main content row: toolbar | canvas-with-rulers | properties
        self._toolbar = ToolBar()
        self._canvas = LaceCanvas()
        self._props = PropertiesPanel()

        # Rulers + canvas in a 2×2 grid
        self._hrule = HRuler(self._canvas)
        self._vrule = VRuler(self._canvas)
        corner = QWidget()
        corner.setFixedSize(RULER_THICKNESS, RULER_THICKNESS)
        corner.setStyleSheet("background: #f0f0f0; border-right: 1px solid #b0b0b0; border-bottom: 1px solid #b0b0b0;")

        canvas_area = QWidget()
        cg = QGridLayout(canvas_area)
        cg.setContentsMargins(0, 0, 0, 0)
        cg.setSpacing(0)
        cg.addWidget(corner,        0, 0)
        cg.addWidget(self._hrule,   0, 1)
        cg.addWidget(self._vrule,   1, 0)
        cg.addWidget(self._canvas,  1, 1)

        content = QWidget()
        content_layout = QHBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        content_layout.addWidget(self._toolbar)
        content_layout.addWidget(canvas_area, stretch=1)
        content_layout.addWidget(self._props)

        # Outer vertical: options bar on top, content below
        outer = QWidget()
        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)
        outer_layout.addWidget(self._options_bar)
        outer_layout.addWidget(content, stretch=1)

        # Start page (no pattern open) ↔ editor, swapped in a stack.
        self._start_page = StartPage()
        self._start_page.new_requested.connect(self._on_new)
        self._start_page.open_requested.connect(self._on_open)
        self._central = QStackedWidget()
        self._central.addWidget(self._start_page)
        self._central.addWidget(outer)
        self._editor_page = outer
        self.setCentralWidget(self._central)

    # ── Menus ─────────────────────────────────────────────────────────────────

    def _build_menus(self):
        menu = self.menuBar()

        # File
        file_menu = menu.addMenu("&File")
        self._act_new = file_menu.addAction("&New")
        self._act_open = file_menu.addAction("&Open…")
        file_menu.addSeparator()
        self._act_save = file_menu.addAction("&Save")
        self._act_save_as = file_menu.addAction("Save &As…")
        self._act_close = file_menu.addAction("&Close")
        self._act_close.setShortcut(QKeySequence("Ctrl+W"))
        self._act_close.triggered.connect(self._on_close_pattern)
        file_menu.addSeparator()
        self._act_print = file_menu.addAction("&Print…")
        self._act_print.setShortcut(QKeySequence("Ctrl+P"))
        file_menu.addSeparator()
        self._act_export_pdf = file_menu.addAction("Export &PDF…")
        self._act_export_svg = file_menu.addAction("Export &SVG…")
        file_menu.addSeparator()
        act_quit = file_menu.addAction("&Quit")
        act_quit.setShortcut(QKeySequence("Ctrl+Q"))
        act_quit.triggered.connect(self.close)

        self._act_new.setShortcut(QKeySequence("Ctrl+N"))
        self._act_new.triggered.connect(self._on_new)
        self._act_open.setShortcut(QKeySequence("Ctrl+O"))
        self._act_open.triggered.connect(self._on_open)
        self._act_save.setShortcut(QKeySequence("Ctrl+S"))
        self._act_save.triggered.connect(self._on_save)
        self._act_save_as.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self._act_save_as.triggered.connect(self._on_save_as)
        self._act_print.triggered.connect(self._canvas.print_page)
        self._act_export_pdf.triggered.connect(self._canvas.export_pdf)
        self._act_export_svg.triggered.connect(self._canvas.export_svg)

        # Edit
        edit_menu = menu.addMenu("&Edit")
        self._act_undo = edit_menu.addAction("&Undo")
        self._act_undo.setShortcut(QKeySequence("Ctrl+Z"))
        self._act_redo = edit_menu.addAction("&Redo")
        self._act_redo.setShortcut(QKeySequence("Ctrl+Y"))
        edit_menu.addSeparator()
        self._act_select_all = edit_menu.addAction("Select &All")
        self._act_select_all.setShortcut(QKeySequence("Ctrl+A"))

        self._act_select_all.setEnabled(False)

        # Pattern
        pattern_menu = menu.addMenu("&Pattern")
        act_thread = self._act_thread = pattern_menu.addAction("&Thread…")
        act_thread.setShortcut(QKeySequence("Ctrl+T"))
        act_thread.triggered.connect(self._on_thread)

        # View
        view_menu = menu.addMenu("&View")
        act_zoom_in = view_menu.addAction("Zoom &In")
        act_zoom_in.setShortcut(QKeySequence("Ctrl+="))
        act_zoom_in.triggered.connect(self._canvas.zoom_in)

        act_zoom_out = view_menu.addAction("Zoom &Out")
        act_zoom_out.setShortcut(QKeySequence("Ctrl+-"))
        act_zoom_out.triggered.connect(self._canvas.zoom_out)

        act_fit = view_menu.addAction("&Fit Page")
        act_fit.setShortcut(QKeySequence("Ctrl+0"))
        act_fit.triggered.connect(self._canvas.fit_page)

        view_menu.addSeparator()
        self._act_thread_layer = view_menu.addAction("&Thread Layer")
        self._act_thread_layer.setShortcut(QKeySequence("W"))
        self._act_thread_layer.setCheckable(True)
        self._act_thread_layer.triggered.connect(self._toggle_thread_layer)

        # Junction warnings panel (Phase C) — dock + View-menu toggle.
        from app.junction_warning_panel import JunctionWarningPanel
        self._warning_panel = JunctionWarningPanel(self._canvas, self)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self._warning_panel)
        self._canvas.warnings_changed.connect(self._warning_panel.set_warnings)
        view_menu.addAction(self._warning_panel.toggleViewAction())

        view_menu.addSeparator()
        self._act_grid = view_menu.addAction("&Grid")
        self._act_grid.setCheckable(True)
        self._act_grid.setEnabled(True)

        self._act_snap = view_menu.addAction("&Snap")
        self._act_snap.setCheckable(True)
        self._act_snap.setChecked(True)
        self._act_snap.setEnabled(False)

        # Ruler units (remembered between sessions; default inches)
        units_menu = view_menu.addMenu("Ruler &Units")
        self._unit_group = QActionGroup(self)
        self._unit_group.setExclusive(True)
        cur = current_unit()
        for key in UNITS:
            act = units_menu.addAction(UNIT_NAMES[key])
            act.setCheckable(True)
            act.setChecked(key == cur)
            act.setData(key)
            self._unit_group.addAction(act)
        self._unit_group.triggered.connect(
            lambda a: self._set_ruler_unit(a.data()))

        # Actions that only make sense with a pattern open.
        self._doc_menus = [edit_menu, pattern_menu]
        self._doc_actions = [
            self._act_save, self._act_save_as, self._act_close,
            self._act_print, self._act_export_pdf, self._act_export_svg,
            act_zoom_in, act_zoom_out, act_fit,
            self._act_thread_layer, self._act_grid, self._act_thread,
            self._warning_panel.toggleViewAction(),
        ]

        # Help
        help_menu = menu.addMenu("&Help")
        act_about = help_menu.addAction("&About")
        act_about.triggered.connect(self._show_about)

    # ── Status bar ────────────────────────────────────────────────────────────

    def _build_status_bar(self):
        sb = QStatusBar()
        self.setStatusBar(sb)

        self._lbl_coords = QLabel("x: —  y: —")
        self._lbl_coords.setMinimumWidth(160)
        self._lbl_coords.setStyleSheet("font-size: 9pt; color: #505050;")

        self._lbl_zoom = QLabel("100%")
        self._lbl_zoom.setMinimumWidth(60)
        self._lbl_zoom.setStyleSheet("font-size: 9pt; color: #505050;")

        self._lbl_thread = QLabel()
        self._lbl_thread.setStyleSheet("font-size: 9pt; color: #505050;")
        self._lbl_thread.setToolTip("Pattern thread — Pattern ▸ Thread… (Ctrl+T) to change")

        sb.addPermanentWidget(self._lbl_thread)
        sb.addPermanentWidget(self._lbl_coords)
        sb.addPermanentWidget(self._lbl_zoom)

    # ── Signal connections ────────────────────────────────────────────────────

    def _connect_signals(self):
        self._toolbar.tool_selected.connect(self._on_tool_selected)
        self._canvas.cursor_moved.connect(self._on_cursor_moved)
        self._canvas.zoom_changed.connect(self._on_zoom_changed)
        self._canvas.thread_changed.connect(self._update_thread_label)

        # Wire the trail pairs spinner → trail tool
        self._options_bar.trail_page().pairs_changed.connect(
            self._canvas.trail_tool().set_starting_pairs)

        # Wire the leaf tally ratio spinner → leaf tally tool
        self._options_bar.leaf_tally_page().ratio_changed.connect(
            self._canvas.leaf_tally_tool().set_ratio)
        self._options_bar.rect_tally_page().ratio_changed.connect(
            self._canvas.rect_tally_tool().set_ratio)
        self._options_bar.circle_page().pairs_changed.connect(
            self._canvas.circle_tool().set_starting_pairs)
        self._options_bar.cloth_figure_page().vein_kind_changed.connect(
            self._canvas.cloth_figure_tool().set_vein_kind)

        # Join button: enabled when exactly 2 open trails are selected
        self._options_bar.select_page().join_requested.connect(
            self._canvas.join_selected_trails)
        self._canvas.scene().selectionChanged.connect(self._update_select_page)
        # Edit-after-draw: change a single selected trail's pair count in place.
        self._pairs_trail = None
        self._options_bar.select_page().pairs_changed.connect(
            self._on_pairs_edited)

        # Keep toolbar buttons and options bar in sync with keyboard shortcuts
        self._canvas.tool_changed.connect(self._on_tool_changed_by_canvas)

        # Rulers — repaint on zoom, scroll, and cursor move
        self._canvas.zoom_changed.connect(lambda _: self._hrule.update())
        self._canvas.zoom_changed.connect(lambda _: self._vrule.update())
        self._canvas.horizontalScrollBar().valueChanged.connect(
            lambda _: self._hrule.update())
        self._canvas.verticalScrollBar().valueChanged.connect(
            lambda _: self._vrule.update())
        self._canvas.cursor_moved.connect(self._hrule.update_cursor)
        self._canvas.cursor_moved.connect(self._vrule.update_cursor)

        # Undo / Redo
        stack = self._canvas.undo_stack()
        self._act_undo.triggered.connect(stack.undo)
        self._act_redo.triggered.connect(stack.redo)
        self._act_undo.setEnabled(False)
        self._act_redo.setEnabled(False)
        stack.canUndoChanged.connect(self._act_undo.setEnabled)
        stack.canRedoChanged.connect(self._act_redo.setEnabled)

        # Grid toggle
        self._act_grid.toggled.connect(self._canvas.set_grid_visible)

        # Dirty flag — any undo stack change means the document was modified
        self._canvas.undo_stack().indexChanged.connect(self._on_document_changed)

    def _on_tool_selected(self, name: str):
        self._canvas.set_tool_by_name(name)
        self._options_bar.set_tool(name)
        self._update_select_page()

    def _on_tool_changed_by_canvas(self, name: str):
        """Sync toolbar button and options bar when tool changes via keyboard."""
        self._toolbar.set_active(name)
        self._options_bar.set_tool(name)
        self._update_select_page()

    def _update_select_page(self):
        page = self._options_bar.select_page()
        page.set_join_enabled(self._canvas.can_join_selection())
        # Pair-count editor: shown for a single selected trail; disabled (shown
        # greyed) when the count is auto-set by a merge.
        trail = self._canvas.selected_single_trail()
        self._pairs_trail = trail
        if trail is None:
            page.show_pairs(None)
        elif getattr(trail, 'implicit_starting_pairs', None) is not None:
            page.show_pairs(trail.effective_starting_pairs(), editable=False)
        else:
            page.show_pairs(trail.starting_pairs, editable=True)

    def _on_pairs_edited(self, value: int):
        if self._pairs_trail is not None:
            self._canvas.change_trail_pairs(self._pairs_trail, value)

    def _toggle_thread_layer(self):
        self._canvas.toggle_thread_layer()
        self._act_thread_layer.setChecked(self._canvas.thread_layer_visible())

    def _on_cursor_moved(self, x_mm: float, y_mm: float):
        self._last_cursor = (x_mm, y_mm)
        self._lbl_coords.setText(
            f"x: {format_length(x_mm)}  y: {format_length(y_mm)}")

    def _set_ruler_unit(self, unit: str):
        set_current_unit(unit)
        self._hrule.set_unit(unit)
        self._vrule.set_unit(unit)
        last = getattr(self, "_last_cursor", None)
        if last is not None:
            self._on_cursor_moved(*last)

    def _on_zoom_changed(self, zoom: float):
        self._lbl_zoom.setText(f"{zoom * 100:.0f}%")

    # ── Misc ──────────────────────────────────────────────────────────────────

    def _update_title(self):
        if not getattr(self, "_doc_open", True):
            self.setWindowTitle("Bedfordshire Lace Designer")
            return
        name = os.path.basename(self._current_path) if self._current_path else "Untitled"
        dirty = " •" if self._dirty else ""
        self.setWindowTitle(f"{name}{dirty} — Bedfordshire Lace Designer")

    def _on_document_changed(self):
        self._dirty = True
        self._update_title()

    def _confirm_discard(self) -> bool:
        if not self._dirty:
            return True
        reply = QMessageBox.question(
            self, "Unsaved changes",
            "The pattern has unsaved changes. Discard them?",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
        )
        return reply == QMessageBox.StandardButton.Discard

    def _set_document_open(self, is_open: bool):
        """Show the editor (a pattern is open) or the start page (none)."""
        self._doc_open = is_open
        self._central.setCurrentWidget(
            self._editor_page if is_open else self._start_page)
        for act in self._doc_actions:
            act.setEnabled(is_open)
        for m in self._doc_menus:
            m.menuAction().setEnabled(is_open)
        if not is_open:
            self._warning_panel.hide()
        self.statusBar().setVisible(is_open)
        self._update_title()
        if is_open:
            self._canvas.setFocus()

    def _on_new(self):
        if not self._confirm_discard():
            return
        # Ask for the thread first; Cancel leaves things as they were.
        t = self._ask_thread_for_new()
        if t is None:
            return
        self._canvas.set_tool_by_name("select")
        self._canvas.clear()
        self._canvas.apply_thread(t)              # empty pattern: no undo entry
        self._canvas.undo_stack().clear()
        self._current_path = None
        self._dirty = False
        self._set_document_open(True)
        self._canvas.fit_page()

    def _on_close_pattern(self):
        if not self._doc_open or not self._confirm_discard():
            return
        self._canvas.set_tool_by_name("select")
        self._canvas.clear()
        self._canvas.undo_stack().clear()
        self._current_path = None
        self._dirty = False
        self._set_document_open(False)

    # ── Thread ────────────────────────────────────────────────────────────────

    def _ask_thread_for_new(self):
        """Ask for the thread for a new pattern.  Returns None on Cancel."""
        from app.thread_dialog import ask_thread
        return ask_thread(self, intro=(
            "What thread is this pattern for?\n"
            "Wrap it around a stick so the turns lie touching, and count the "
            "wraps across a known length."))

    def _on_thread(self):
        from app.thread_dialog import ask_thread
        from app import thread_settings
        t = ask_thread(self, initial=thread_settings.current())
        if t is not None and t != thread_settings.current():
            self._canvas.change_thread(t)

    def _update_thread_label(self):
        from app import thread_settings
        t = thread_settings.current()
        if t is None:
            self._lbl_thread.setText(
                f"Thread: not set · pins {thread_settings.pin_spacing_mm():.2f} mm")
        else:
            unit = 'in' if t.unit == 'inch' else 'cm'
            length = f"{t.length:g} {unit}"
            self._lbl_thread.setText(
                f"Thread: {t.wraps:g} wraps / {length} · pins {t.pin_spacing_mm:.2f} mm")

    def _on_open(self):
        if not self._confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Pattern", "", "Bedfordshire Lace patterns (*.blace)")
        if not path:
            return
        try:
            with open(path) as f:
                data = json.load(f)
            self._canvas.set_tool_by_name("select")
            self._canvas.load_document(data)
            self._current_path = path
            self._dirty = False
            self._set_document_open(True)
            self._canvas.fit_page()
        except Exception as e:
            QMessageBox.warning(self, "Open failed", f"Could not open file:\n{e}")

    def _on_save(self):
        if self._current_path:
            self._save_to(self._current_path)
        else:
            self._on_save_as()

    def _on_save_as(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Pattern", "", "Bedfordshire Lace patterns (*.blace)")
        if not path:
            return
        if not path.endswith('.blace'):
            path += '.blace'
        self._save_to(path)

    def _save_to(self, path):
        try:
            data = self._canvas.dump_document()
            with open(path, 'w') as f:
                json.dump(data, f, indent=2)
            self._current_path = path
            self._dirty = False
            self._update_title()
        except Exception as e:
            QMessageBox.warning(self, "Save failed", f"Could not save file:\n{e}")

    def event(self, event):
        # Coming back to the window (e.g. after a Save/Open/Thread dialog):
        # make sure the canvas shows its tool's pointer again.
        from PySide6.QtCore import QEvent
        if event.type() == QEvent.Type.WindowActivate and getattr(self, '_canvas', None):
            QTimer.singleShot(0, self._canvas.refresh_cursor)
        return super().event(event)

    def closeEvent(self, event):
        if not self._confirm_discard():
            event.ignore()
        else:
            event.accept()

    def _show_about(self):
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.about(
            self,
            "About Bedfordshire Lace Designer",
            "Bedfordshire Lace Designer\n\nA purpose-built tool for designing "
            "Bedfordshire bobbin lace pricking patterns.",
        )
