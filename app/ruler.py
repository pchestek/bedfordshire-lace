"""Horizontal and vertical ruler widgets for the lace canvas.

Rulers can show inches, centimetres or millimetres (View → Ruler Units).
The choice is remembered between sessions.  Internally everything stays in mm.
"""
import math

from PySide6.QtCore import QPointF, QSettings
from PySide6.QtGui import QPainter, QPen, QColor, QFont
from PySide6.QtWidgets import QWidget

from app.constants import PX_PER_MM, SELECTION_COLOR

RULER_THICKNESS = 20   # pixels — width of VRuler, height of HRuler

_BG    = QColor("#f0f0f0")
_TICK  = QColor("#909090")
_LABEL = QColor("#404040")
_EDGE  = QColor("#b0b0b0")

_LABEL_MIN_PX = 50     # labelled ticks at least this far apart on screen
_MINOR_MIN_PX = 5      # unlabelled ticks at least this far apart

# unit key → (mm per unit, short name, labelled-interval choices in units,
#             subdivision steps: each labelled interval is divided repeatedly
#             by these factors while the ticks stay >= _MINOR_MIN_PX apart)
UNITS = {
    "in": (25.4, "in", (1/16, 1/8, 1/4, 1/2, 1, 2, 5, 10), (2, 2, 2, 2, 2)),
    "cm": (10.0, "cm", (0.1, 0.5, 1, 2, 5, 10, 20, 50),   (2, 5)),
    "mm": (1.0,  "mm", (1, 2, 5, 10, 20, 50, 100, 200),   (2, 5)),
}
UNIT_NAMES = {"in": "Inches", "cm": "Centimetres", "mm": "Millimetres"}
DEFAULT_UNIT = "in"

_SETTINGS_KEY = "ruler/unit"


def current_unit() -> str:
    try:
        u = QSettings().value(_SETTINGS_KEY, DEFAULT_UNIT)
    except Exception:
        u = DEFAULT_UNIT
    return u if u in UNITS else DEFAULT_UNIT


def set_current_unit(unit: str):
    if unit in UNITS:
        QSettings().setValue(_SETTINGS_KEY, unit)


def format_length(mm: float, unit: str = None) -> str:
    """A position/length in mm as text in the given (or current) unit."""
    unit = unit or current_unit()
    per, name, _, _ = UNITS[unit]
    v = mm / per
    if unit == "in":
        return f"{v:.2f} in"
    if unit == "cm":
        return f"{v:.2f} cm"
    return f"{v:.1f} mm"


def _label(value_units: float, unit: str) -> str:
    """Text for a labelled tick."""
    if unit != "in":
        s = f"{value_units:.1f}".rstrip("0").rstrip(".")
        return "0" if s in ("-0", "") else s
    # Inches: whole numbers, or mixed fractions like 1½, 2¼, 3/8.
    sixteenths = int(round(value_units * 16))
    whole, rem = divmod(abs(sixteenths), 16)
    sign = "-" if sixteenths < 0 else ""
    if rem == 0:
        return f"{sign}{whole}"
    num, den = rem, 16
    while num % 2 == 0:
        num //= 2
        den //= 2
    glyph = {(1, 2): "½", (1, 4): "¼", (3, 4): "¾"}.get((num, den),
                                                       f" {num}/{den}")
    return f"{sign}{whole if whole else ''}{glyph}".strip()


def _ticks(lo_mm: float, hi_mm: float, px_per_mm: float, unit: str):
    """Yield (position_mm, level, label_or_None) for ticks between lo and hi.
    level 0 = labelled (tallest), 1 = first subdivision, 2+ = finer."""
    per, _, label_steps, subdivs = UNITS[unit]
    px_per_unit = per * px_per_mm
    step = label_steps[-1]
    for s in label_steps:
        if s * px_per_unit >= _LABEL_MIN_PX:
            step = s
            break
    # Build the subdivision hierarchy below the labelled step.
    levels = [step]
    for f in subdivs:
        nxt = levels[-1] / f
        if nxt * px_per_unit < _MINOR_MIN_PX:
            break
        levels.append(nxt)
    finest = levels[-1]
    lo_u, hi_u = lo_mm / per, hi_mm / per
    i = math.floor(lo_u / finest) - 1
    end = math.ceil(hi_u / finest) + 1
    while i <= end:
        v = i * finest
        level = len(levels) - 1
        for k, lv in enumerate(levels):
            ratio = v / lv
            if abs(ratio - round(ratio)) < 1e-6:
                level = k
                break
        yield v * per, level, (_label(v, unit) if level == 0 else None)
        i += 1


_TICK_LEN = (RULER_THICKNESS - 6, 7, 4, 3, 2, 2)


class _RulerBase(QWidget):
    def __init__(self, canvas, parent=None):
        super().__init__(parent)
        self._canvas = canvas
        self._cursor = None
        self._unit = current_unit()

    def set_unit(self, unit: str):
        self._unit = unit
        self.update()

    def _font(self):
        font = QFont()
        font.setPixelSize(9)
        return font


class HRuler(_RulerBase):
    """Horizontal ruler drawn above the canvas viewport."""

    def __init__(self, canvas, parent=None):
        super().__init__(canvas, parent)
        self.setFixedHeight(RULER_THICKNESS)

    def update_cursor(self, x_mm, _y_mm):
        self._cursor = x_mm
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), _BG)
        painter.setFont(self._font())

        px_per_mm = PX_PER_MM * self._canvas._zoom
        vp = self._canvas.viewport().rect()
        left_mm  = self._canvas.mapToScene(vp.topLeft()).x()
        right_mm = self._canvas.mapToScene(vp.topRight()).x()

        for t, level, text in _ticks(left_mm, right_mm, px_per_mm, self._unit):
            x = int(self._canvas.mapFromScene(QPointF(t, 0)).x())
            if not (0 <= x <= self.width()):
                continue
            ln = _TICK_LEN[min(level, len(_TICK_LEN) - 1)]
            painter.setPen(QPen(_TICK))
            painter.drawLine(x, RULER_THICKNESS - ln, x, RULER_THICKNESS - 1)
            if text is not None:
                painter.setPen(QPen(_LABEL))
                painter.drawText(x + 2, 10, text)

        if self._cursor is not None:
            x = int(self._canvas.mapFromScene(QPointF(self._cursor, 0)).x())
            if 0 <= x <= self.width():
                painter.setPen(QPen(QColor(SELECTION_COLOR)))
                painter.drawLine(x, 0, x, RULER_THICKNESS - 1)

        painter.setPen(QPen(_EDGE))
        painter.drawLine(0, RULER_THICKNESS - 1, self.width(), RULER_THICKNESS - 1)


class VRuler(_RulerBase):
    """Vertical ruler drawn to the left of the canvas viewport."""

    def __init__(self, canvas, parent=None):
        super().__init__(canvas, parent)
        self.setFixedWidth(RULER_THICKNESS)

    def update_cursor(self, _x_mm, y_mm):
        self._cursor = y_mm
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), _BG)
        painter.setFont(self._font())

        px_per_mm = PX_PER_MM * self._canvas._zoom
        vp = self._canvas.viewport().rect()
        top_mm    = self._canvas.mapToScene(vp.topLeft()).y()
        bottom_mm = self._canvas.mapToScene(vp.bottomLeft()).y()

        for t, level, text in _ticks(top_mm, bottom_mm, px_per_mm, self._unit):
            y = int(self._canvas.mapFromScene(QPointF(0, t)).y())
            if not (0 <= y <= self.height()):
                continue
            ln = _TICK_LEN[min(level, len(_TICK_LEN) - 1)]
            painter.setPen(QPen(_TICK))
            painter.drawLine(RULER_THICKNESS - ln, y, RULER_THICKNESS - 1, y)
            if text is not None:
                painter.save()
                painter.setPen(QPen(_LABEL))
                painter.translate(10, y - 2)
                painter.rotate(-90)
                painter.drawText(0, 0, text)
                painter.restore()

        if self._cursor is not None:
            y = int(self._canvas.mapFromScene(QPointF(0, self._cursor)).y())
            if 0 <= y <= self.height():
                painter.setPen(QPen(QColor(SELECTION_COLOR)))
                painter.drawLine(0, y, RULER_THICKNESS - 1, y)

        painter.setPen(QPen(_EDGE))
        painter.drawLine(RULER_THICKNESS - 1, 0, RULER_THICKNESS - 1, self.height())
