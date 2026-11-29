"""Shift-constrained drawing: snap a drawn direction to fixed angle steps.

While Shift is held, the line from the start point to the cursor snaps to the
nearest ANGLE_STEP_DEG (0°, 15°, 30° … — so 90° is exactly vertical).  The
length follows the cursor.  The end may still snap to a pin, but only to a pin
lying ON the constrained line, so the angle stays exact.
"""
import math

from PySide6.QtCore import Qt

ANGLE_STEP_DEG = 15.0
_ON_LINE_MM = 0.3          # a pin this close to the constrained line counts as on it


def shift_held(event) -> bool:
    try:
        return bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
    except Exception:
        return False


def snap_angle_deg(deg, step=ANGLE_STEP_DEG):
    return round(deg / step) * step


def constrained_end(start, cursor, pins, capture_mm, step=ANGLE_STEP_DEG):
    """End point for a line from `start` toward `cursor`, its direction snapped
    to the nearest `step` degrees.  Returns (end_xy, snapped_pin_or_None).

    `pins` — candidate pin positions [(x, y)]; one within `capture_mm` of the
    constrained end AND on the constrained line is used as the end."""
    sx, sy = start
    cx, cy = cursor
    L = math.hypot(cx - sx, cy - sy)
    if L < 1e-9:
        return (sx, sy), None
    ang = math.radians(snap_angle_deg(math.degrees(math.atan2(cy - sy, cx - sx)), step))
    ux, uy = math.cos(ang), math.sin(ang)
    ex, ey = sx + L * ux, sy + L * uy
    best, best_d = None, capture_mm
    for px, py in pins:
        along = (px - sx) * ux + (py - sy) * uy
        if along <= 0:
            continue
        off_line = abs((px - sx) * uy - (py - sy) * ux)
        if off_line > _ON_LINE_MM:
            continue
        d = math.hypot(px - ex, py - ey)
        if d < best_d:
            best_d, best = d, (px, py)
    if best is not None:
        return best, best
    return (ex, ey), None
