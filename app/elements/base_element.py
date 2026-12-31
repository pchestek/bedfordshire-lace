"""Base class for all lace design elements."""
import uuid


def _rot(cx, cy, c, s, x, y):
    """Rotate (x, y) around (cx, cy). Positive angle = CW on screen (Y-down)."""
    dx, dy = x - cx, y - cy
    return (cx + dx * c - dy * s,
            cy + dx * s + dy * c)


class LaceElement:
    def __init__(self):
        self.id = str(uuid.uuid4())
        self.element_type = "base"


# ── New pairs added where a connector starts ──────────────────────────────────
#
# A plait or tally that starts at a trail pin normally takes its 2 pairs out of
# the trail there (the trail narrows).  Pairs ADDED at that pin (Pair Flow `+`)
# go into the connector first: `elem.new_pairs[loc]` (0–2) is how many of its
# pairs are new.  Those aren't taken from the trail (it narrows by fewer), and
# the thread layer gives the connector that many fresh pairs.  Only meaningful
# on an 'entry' end (where pairs go INTO the connector).

PAIRS_PER_END = 2


def new_pairs_at(elem, loc):
    """How many of the pairs entering `elem` at end `loc` are newly added."""
    return int(getattr(elem, 'new_pairs', {}).get(loc, 0))


def load_new_pairs(value):
    """`new_pairs` from a saved state: {loc: count}.  (A list of locs, from an
    earlier draft, means those ends were made wholly from new pairs.)"""
    if isinstance(value, dict):
        return {str(k): max(0, min(PAIRS_PER_END, int(v)))
                for k, v in value.items() if int(v) > 0}
    if isinstance(value, (list, tuple)):
        return {str(k): PAIRS_PER_END for k in value}
    return {}


def new_pairs_state(elem):
    """The `new_pairs` entry for get_state — omitted when empty, so saved files
    without the feature are unchanged."""
    np_ = {k: v for k, v in sorted(getattr(elem, 'new_pairs', {}).items()) if v > 0}
    return {'new_pairs': np_} if np_ else {}


def draw_new_pairs_labels(painter, elem, color):
    """Draw '+N' beside each end with added pairs (on-screen only)."""
    if not getattr(elem, 'new_pairs', None):
        return
    from PySide6.QtGui import QFont, QColor
    from app.text_path import fill_text_at
    font = QFont()
    font.setPixelSize(2)            # ~2 mm tall at scene scale
    for x, y, _dx, _dy, state, loc in elem.direction_endpoints():
        n = new_pairs_at(elem, loc)
        if n and state == 'entry':
            fill_text_at(painter, font, f"+{n}", x + 0.6, y - 0.4, QColor(color))
