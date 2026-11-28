"""Thread weight → pattern spacing.

The lacemaker measures thread as WRAPS PER MEASURE: wrap it around a stick so
the turns lie touching, and count the turns across a known length (an inch or a
centimetre).  That gives the thread diameter directly:

    diameter = length / wraps

From the diameter we derive the two spacings the whole pattern is built on:

    pair_width  = 2 · diameter · spacing_factor   (a passive pair: 2 threads side by side)
    pin_spacing = 2 · pair_width                  (worker goes across and back between
                                                   two pins on the same edge → "square" cloth stitch)

`spacing_factor` is the looseness allowance (1.0 = threads packed solid).  It is
user-adjustable in the Thread dialog so the result can be calibrated against
real work.

The CURRENT settings are module state (one thread per pattern).  Every geometry
module reads spacing through `pin_spacing_mm()` / `pair_width_mm()` rather than
a constant, so changing the thread + recomputing re-lays-out the whole pattern.
A pattern with no thread set (older files) uses the legacy fixed spacing.
"""

from dataclasses import dataclass, asdict

MM_PER_UNIT = {'inch': 25.4, 'cm': 10.0}

LEGACY_PIN_SPACING_MM = 2.54      # the old hardcoded value; used when no thread is set
DEFAULT_SPACING_FACTOR = 1.5      # starting looseness allowance — calibrate in-app


@dataclass
class ThreadSettings:
    wraps: float
    length: float = 1.0
    unit: str = 'inch'            # 'inch' | 'cm'
    spacing_factor: float = DEFAULT_SPACING_FACTOR

    @property
    def diameter_mm(self) -> float:
        return self.length * MM_PER_UNIT.get(self.unit, 25.4) / max(self.wraps, 1e-6)

    @property
    def pair_width_mm(self) -> float:
        return 2.0 * self.diameter_mm * self.spacing_factor

    @property
    def pin_spacing_mm(self) -> float:
        return 2.0 * self.pair_width_mm

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d) -> 'ThreadSettings | None':
        if not d:
            return None
        try:
            return cls(wraps=float(d['wraps']),
                       length=float(d.get('length', 1.0)),
                       unit=d.get('unit', 'inch'),
                       spacing_factor=float(d.get('spacing_factor',
                                                  DEFAULT_SPACING_FACTOR)))
        except (KeyError, TypeError, ValueError):
            return None


_current: ThreadSettings | None = None


def current() -> ThreadSettings | None:
    return _current


def set_current(settings: ThreadSettings | None):
    global _current
    _current = settings


def pin_spacing_mm() -> float:
    return _current.pin_spacing_mm if _current else LEGACY_PIN_SPACING_MM


def pair_width_mm() -> float:
    return pin_spacing_mm() / 2.0


def plait_half_width_mm() -> float:
    # A plait is 2 pairs → its half-width is one pair width.
    return pair_width_mm()
