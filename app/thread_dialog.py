"""Thread dialog — enter thread weight as wraps per measure.

Shows the derived thread diameter, pair width and pin spacing live so the
lacemaker can see (and tune, via the spacing factor) what the pattern will use.
The last-entered values are remembered between sessions (QSettings) to prefill
the next prompt.
"""

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QDialog, QFormLayout, QDoubleSpinBox, QComboBox, QLabel, QDialogButtonBox,
    QVBoxLayout, QHBoxLayout, QWidget,
)

from app.thread_settings import ThreadSettings, DEFAULT_SPACING_FACTOR

_UNITS = [('inch', 'inch'), ('cm', 'cm')]


def _remembered() -> ThreadSettings:
    s = QSettings()
    try:
        return ThreadSettings(
            wraps=float(s.value('thread/wraps', 40.0)),
            length=float(s.value('thread/length', 1.0)),
            unit=str(s.value('thread/unit', 'inch')),
            spacing_factor=float(s.value('thread/spacing_factor', DEFAULT_SPACING_FACTOR)),
        )
    except (TypeError, ValueError):
        return ThreadSettings(wraps=40.0)


def _remember(t: ThreadSettings):
    s = QSettings()
    s.setValue('thread/wraps', t.wraps)
    s.setValue('thread/length', t.length)
    s.setValue('thread/unit', t.unit)
    s.setValue('thread/spacing_factor', t.spacing_factor)


class ThreadDialog(QDialog):
    def __init__(self, parent=None, initial: ThreadSettings | None = None,
                 intro: str | None = None):
        super().__init__(parent)
        self.setWindowTitle("Thread")
        t = initial or _remembered()

        layout = QVBoxLayout(self)
        if intro:
            lbl = QLabel(intro)
            lbl.setWordWrap(True)
            layout.addWidget(lbl)

        form = QFormLayout()

        self._wraps = QDoubleSpinBox()
        self._wraps.setRange(1.0, 1000.0)
        self._wraps.setDecimals(1)
        self._wraps.setValue(t.wraps)
        self._wraps.setToolTip("Turns of thread lying touching, side by side, across the length below.")

        self._length = QDoubleSpinBox()
        self._length.setRange(0.1, 100.0)
        self._length.setDecimals(2)
        self._length.setSingleStep(0.5)
        self._length.setValue(t.length)

        self._unit = QComboBox()
        for label, key in _UNITS:
            self._unit.addItem(label, key)
        self._unit.setCurrentIndex(max(0, self._unit.findData(t.unit)))

        measure = QWidget()
        mrow = QHBoxLayout(measure)
        mrow.setContentsMargins(0, 0, 0, 0)
        mrow.addWidget(QLabel("wraps in"))
        mrow.addWidget(self._length)
        mrow.addWidget(self._unit)

        wraps_row = QWidget()
        wrow = QHBoxLayout(wraps_row)
        wrow.setContentsMargins(0, 0, 0, 0)
        wrow.addWidget(self._wraps)
        wrow.addWidget(measure)
        form.addRow("Thread:", wraps_row)

        # Shown as the GAP between neighbouring threads, in thread widths
        # (0 = packed solid, as on the wrapping stick).  Stored internally as
        # spacing_factor = 1 + gap (room per thread, in thread widths).
        self._gap = QDoubleSpinBox()
        self._gap.setRange(0.0, 3.0)
        self._gap.setDecimals(2)
        self._gap.setSingleStep(0.05)
        self._gap.setSuffix(" thread widths")
        self._gap.setValue(max(0.0, t.spacing_factor - 1.0))
        self._gap.setToolTip(
            "Space left between neighbouring threads, measured in thread widths.\n"
            "0 = packed solid (as on the wrapping stick); 0.5 = half a thread's width.\n"
            "Raise it if the pins are too close together, lower it if too far apart.")
        form.addRow("Gap between threads:", self._gap)

        self._diam = QLabel()
        self._pair = QLabel()
        self._pin = QLabel()
        form.addRow("Thread diameter:", self._diam)
        form.addRow("Pair width:", self._pair)
        form.addRow("Pin spacing:", self._pin)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        for w in (self._wraps, self._length, self._gap):
            w.valueChanged.connect(self._refresh)
        self._unit.currentIndexChanged.connect(self._refresh)
        self._refresh()

    def settings(self) -> ThreadSettings:
        return ThreadSettings(
            wraps=self._wraps.value(),
            length=self._length.value(),
            unit=self._unit.currentData(),
            spacing_factor=1.0 + self._gap.value(),
        )

    def _refresh(self):
        t = self.settings()
        self._diam.setText(f"{t.diameter_mm:.3f} mm")
        self._pair.setText(f"{t.pair_width_mm:.2f} mm")
        self._pin.setText(f"{t.pin_spacing_mm:.2f} mm  (between pins on one edge)")

    def accept(self):
        _remember(self.settings())
        super().accept()


def ask_thread(parent, initial=None, intro=None) -> ThreadSettings | None:
    dlg = ThreadDialog(parent, initial=initial, intro=intro)
    if dlg.exec() == QDialog.DialogCode.Accepted:
        return dlg.settings()
    return None
