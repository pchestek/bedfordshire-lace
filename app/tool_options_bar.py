from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QLabel, QSpinBox, QDoubleSpinBox, QStackedWidget,
    QPushButton, QComboBox,
)
from PySide6.QtCore import Qt, Signal


class _SelectPage(QWidget):
    """Options bar content for the Select tool."""

    join_requested = Signal()
    pairs_changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(8)

        # Pair-count editor for a single selected trail (edit-after-draw).
        # Placed FIRST so it's the obvious thing when a trail is selected.
        self._pairs_lbl = QLabel("Pairs:")
        self._pairs_lbl.setStyleSheet("font-size: 9pt; font-weight: 600;")
        layout.addWidget(self._pairs_lbl)
        self._pairs_spin = QSpinBox()
        self._pairs_spin.setRange(3, 30)
        self._pairs_spin.setFixedWidth(52)
        self._pairs_spin.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._pairs_spin.setToolTip("Pair count of the selected trail")
        self._pairs_spin.valueChanged.connect(self.pairs_changed)
        layout.addWidget(self._pairs_spin)
        self._pairs_lbl.setVisible(False)
        self._pairs_spin.setVisible(False)

        self._hint = QLabel(
            "Select — click to select · Tab cycle · Shift+click multi · "
            "[ / ] rotate · arrows nudge · Ctrl+D duplicate")
        self._hint.setStyleSheet("color: #606060; font-size: 9pt;")
        layout.addWidget(self._hint)

        layout.addStretch()

        self._join_btn = QPushButton("Join  [J]")
        self._join_btn.setFixedHeight(22)
        self._join_btn.setEnabled(False)
        self._join_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._join_btn.setToolTip(
            "Join two selected trails end-to-end into one trail  [J]")
        self._join_btn.clicked.connect(self.join_requested)
        layout.addWidget(self._join_btn)

    def set_join_enabled(self, enabled: bool):
        self._join_btn.setEnabled(enabled)

    def show_pairs(self, value, editable=True):
        """Show the pair-count editor at `value` (None hides it).  `editable`
        False shows the value greyed out — e.g. a merge output whose count is
        auto-set."""
        shown = value is not None
        self._pairs_lbl.setVisible(shown)
        self._pairs_spin.setVisible(shown)
        if not shown:
            return
        self._pairs_spin.blockSignals(True)
        self._pairs_spin.setValue(int(value))
        self._pairs_spin.blockSignals(False)
        self._pairs_spin.setEnabled(editable)
        self._pairs_lbl.setText("Pairs:" if editable else "Pairs (auto):")


class _BlankPage(QWidget):
    """Empty page used for tools that have no options."""


class _TrailPage(QWidget):
    """Options bar content for the Trail tool."""

    pairs_changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(6)

        layout.addWidget(QLabel(
            "Trail — click: add point  |  Shift+click: sharp corner  |  "
            "double-click: finish  |  click start point: close trail"))

        lbl = QLabel("Starting pairs:")
        lbl.setStyleSheet("color: #606060; font-size: 9pt;")
        layout.addWidget(lbl)

        self._spin = QSpinBox()
        self._spin.setRange(3, 30)
        self._spin.setValue(3)
        self._spin.setFixedWidth(48)
        self._spin.setToolTip("Number of pairs at the start of this trail")
        self._spin.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        layout.addWidget(self._spin)

        layout.addStretch()

        self._spin.valueChanged.connect(self.pairs_changed)

    def pairs(self) -> int:
        return self._spin.value()


class _LeafTallyPage(QWidget):
    """Options bar content for the Leaf Tally tool."""

    ratio_changed = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(6)

        layout.addWidget(QLabel(
            "Leaf Tally — click: set first pin  |  drag: set angle and length  |  release: place"))

        lbl = QLabel("Width ratio:")
        lbl.setStyleSheet("color: #606060; font-size: 9pt;")
        layout.addWidget(lbl)

        self._spin = QDoubleSpinBox()
        self._spin.setRange(0.05, 1.0)
        self._spin.setSingleStep(0.05)
        self._spin.setDecimals(2)
        self._spin.setValue(0.40)
        self._spin.setFixedWidth(60)
        self._spin.setToolTip(
            "Width as a proportion of length (0.40 = leaf is 40% as wide as it is long)")
        self._spin.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        layout.addWidget(self._spin)

        layout.addStretch()

        self._spin.valueChanged.connect(self.ratio_changed)

    def ratio(self) -> float:
        return self._spin.value()


class _CirclePage(QWidget):
    """Options bar content for the Circle Trail tool."""

    pairs_changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(6)

        layout.addWidget(QLabel(
            "Circle Trail — click: set centre  |  drag: set radius  |  release: place"))

        lbl = QLabel("Starting pairs:")
        lbl.setStyleSheet("color: #606060; font-size: 9pt;")
        layout.addWidget(lbl)

        self._spin = QSpinBox()
        self._spin.setRange(3, 30)
        self._spin.setValue(5)
        self._spin.setFixedWidth(48)
        self._spin.setToolTip("Number of pairs around the ring")
        self._spin.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        layout.addWidget(self._spin)

        layout.addStretch()

        self._spin.valueChanged.connect(self.pairs_changed)

    def pairs(self) -> int:
        return self._spin.value()


class _RectTallyPage(QWidget):
    """Options bar content for the Rect Tally tool."""

    ratio_changed = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(6)

        layout.addWidget(QLabel(
            "Rect Tally — click: set first pin  |  drag: set angle and length  |  release: place"))

        lbl = QLabel("Width ratio:")
        lbl.setStyleSheet("color: #606060; font-size: 9pt;")
        layout.addWidget(lbl)

        self._spin = QDoubleSpinBox()
        self._spin.setRange(0.05, 1.0)
        self._spin.setSingleStep(0.05)
        self._spin.setDecimals(2)
        self._spin.setValue(0.40)
        self._spin.setFixedWidth(60)
        self._spin.setToolTip(
            "Width as a proportion of length (0.40 = tally is 40% as wide as it is long)")
        self._spin.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        layout.addWidget(self._spin)

        layout.addStretch()

        self._spin.valueChanged.connect(self.ratio_changed)

    def ratio(self) -> float:
        return self._spin.value()


class _ClothFigurePage(QWidget):
    """Options bar content for the Cloth Figure tool."""

    vein_kind_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(6)

        layout.addWidget(QLabel(
            "Cloth Figure — click: outline point  |  Shift+click: sharp corner  |  "
            "close ring: finish  |  then click inside to add a vein"))

        lbl = QLabel("Vein:")
        lbl.setStyleSheet("color: #606060; font-size: 9pt;")
        layout.addWidget(lbl)

        self._combo = QComboBox()
        self._combo.addItem("Pinned (holes)", "pinned")
        self._combo.addItem("Twist (guide)", "twist")
        self._combo.setToolTip(
            "Pinned = a printed row of pinholes; Twist = an on-screen guide, no pins")
        self._combo.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        layout.addWidget(self._combo)

        layout.addStretch()

        self._combo.currentIndexChanged.connect(
            lambda _i: self.vein_kind_changed.emit(self._combo.currentData()))

    def vein_kind(self) -> str:
        return self._combo.currentData()


class _PlaitPage(QWidget):
    """Options bar content for the Plait tool."""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.addWidget(QLabel(
            "Plait — click pinhole: start/end plait  |  "
            "click plait body: add/remove picot at nearest quarter-point"))
        layout.addStretch()


class _NodePage(QWidget):
    """Options bar content for the Node tool."""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.addWidget(QLabel(
            "Node — drag handle: move waypoint  |  "
            "click trail: insert waypoint  |  "
            "Shift+click handle: toggle cusp/smooth  |  "
            "Delete: remove waypoint"))
        layout.addStretch()


class ToolOptionsBar(QWidget):
    """
    Context-sensitive options bar shown below the menu bar.
    Uses a QStackedWidget to swap content when the active tool changes.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(32)
        self.setStyleSheet("background: #f0f0f0; border-bottom: 1px solid #d0d0d0;")

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self._stack = QStackedWidget()
        outer.addWidget(self._stack)

        # Index 0 — select page (has Join button)
        self._select_page = _SelectPage()
        self._stack.addWidget(self._select_page)     # index 0

        # Index 1 — generic label page (pan, pair_flow, …)
        self._generic_page = QWidget()
        gl = QHBoxLayout(self._generic_page)
        gl.setContentsMargins(8, 0, 8, 0)
        self._label = QLabel("")
        self._label.setStyleSheet("color: #606060; font-size: 9pt;")
        gl.addWidget(self._label)
        gl.addStretch()
        self._stack.addWidget(self._generic_page)    # index 1

        # Index 2 — trail page
        self._trail_page = _TrailPage()
        self._stack.addWidget(self._trail_page)      # index 2

        # Index 3 — plait page
        self._plait_page = _PlaitPage()
        self._stack.addWidget(self._plait_page)      # index 3

        # Index 4 — leaf tally page
        self._leaf_tally_page = _LeafTallyPage()
        self._stack.addWidget(self._leaf_tally_page) # index 4

        # Index 5 — node page
        self._node_page = _NodePage()
        self._stack.addWidget(self._node_page)       # index 5

        # Index 6 — rect tally page
        self._rect_tally_page = _RectTallyPage()
        self._stack.addWidget(self._rect_tally_page) # index 6

        # Index 7 — circle trail page
        self._circle_page = _CirclePage()
        self._stack.addWidget(self._circle_page)     # index 7

        # Index 8 — cloth figure page
        self._cloth_figure_page = _ClothFigurePage()
        self._stack.addWidget(self._cloth_figure_page)  # index 8

        self._stack.setCurrentIndex(0)

    # ------------------------------------------------------------------

    def set_tool(self, tool_name: str):
        """Update the bar when the active tool changes."""
        if tool_name == "select":
            self._stack.setCurrentIndex(0)
            return
        if tool_name == "trail":
            self._stack.setCurrentIndex(2)
            return
        if tool_name == "plait":
            self._stack.setCurrentIndex(3)
            return
        if tool_name == "leaf_tally":
            self._stack.setCurrentIndex(4)
            return
        if tool_name == "node":
            self._stack.setCurrentIndex(5)
            return
        if tool_name == "rect_tally":
            self._stack.setCurrentIndex(6)
            return
        if tool_name == "circle":
            self._stack.setCurrentIndex(7)
            return
        if tool_name == "cloth_figure":
            self._stack.setCurrentIndex(8)
            return

        self._stack.setCurrentIndex(1)
        labels = {
            "pan":       "Pan — drag to scroll the canvas  |  H: hold for temporary pan",
            "bud":       "Bud — click to place a bud centre, then run plaits into it (the ring of pins scales with the plait count)",
            "start_point": "Start Point — click a trail pin to mark where the lace begins (one per pattern; click it again to remove)  |  on a closed loop the work runs from here down both sides",
            "pair_flow": "Pair Flow — click pin: focus  |  + / =: add pair  |  −: cut pair  |  0 / Del: clear  |  click ▶ marker: flip direction  |  Esc: unfocus",
        }
        self._label.setText(
            labels.get(tool_name, tool_name.replace("_", " ").title()))

    def select_page(self) -> _SelectPage:
        return self._select_page

    def trail_page(self) -> _TrailPage:
        return self._trail_page

    def leaf_tally_page(self) -> _LeafTallyPage:
        return self._leaf_tally_page

    def rect_tally_page(self) -> _RectTallyPage:
        return self._rect_tally_page

    def circle_page(self) -> _CirclePage:
        return self._circle_page

    def cloth_figure_page(self) -> _ClothFigurePage:
        return self._cloth_figure_page
