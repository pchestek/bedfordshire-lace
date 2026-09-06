"""Phase C — junction model (Milestone 1).

A *junction* is a node where two or more element ports meet at one point.  This
module clusters coincident ports into junctions and validates pair counts at
each one, so structural errors (e.g. two plaits = 4 pairs feeding a 2-pair leaf
tally) can be flagged.

Scope of this module (Milestone 1):
- Build junctions by clustering ports (replaces the thread tracer's old
  one-to-one connection map for analysis purposes).
- Connectors (plait / leaf tally / bud) attach to other connectors AND to any
  trail pin, including mid-edge (decision 2, 2026-06-19).
- Trails never junction with each other (decision 1).
- Count-mismatch validation → warnings (badge + panel render in a later step).

Pair-flow *routing* (recolouring mid-edge connectors) is a later Milestone-1
step; this module is analysis only and does not touch trace_pattern.

See docs/phase-c-junctions.md.
"""
import math
from dataclasses import dataclass, field

_CONN_SNAP_MM = 3.0   # matches the thread tracer / trail snap radius

# Elements with a fixed pair count (a violation if fed the wrong number).
# Trails and (future) cloth figures vary legitimately via free events.
_FIXED_PAIR_COUNT = {'plait': 2, 'leaf': 2, 'bud': 2}


@dataclass
class Port:
    """One place an element hands pairs off at a junction."""
    elem: object
    loc: str            # 'start'/'end'/'pin1'/'pin2', or 'pin' for a trail pin
    x: float
    y: float
    state: str          # 'entry' | 'exit' for a marked endpoint; None for a trail pin
    count: int          # pairs this port carries (fixed elements) / trail pair count
    is_trail: bool

    @property
    def role(self):
        # exit = pairs leave the element → flow INTO the junction (inflow).
        # entry = pairs enter the element → flow OUT of the junction (outflow).
        if self.is_trail:
            return 'trail'
        return 'inflow' if self.state == 'exit' else 'outflow'


@dataclass
class Junction:
    ports: list = field(default_factory=list)
    x: float = 0.0
    y: float = 0.0

    @property
    def has_trail(self):
        return any(p.is_trail for p in self.ports)


# ── building ───────────────────────────────────────────────────────────────────

def build_junctions(elements):
    """Cluster coincident ports into Junctions.

    `elements` is the canvas `_elements` list of (element, item) pairs.
    Connector endpoints are clustered among themselves; each cluster then picks
    up any trail whose pin lands on it (end OR mid-edge).
    """
    from app.elements.trail import Trail

    # 1. Connector endpoint ports (plaits, tallies, buds — anything that isn't a
    #    trail and exposes direction_endpoints).
    cports = []
    for elem, _item in elements:
        if isinstance(elem, Trail):
            continue
        fn = getattr(elem, 'direction_endpoints', None)
        if fn is None:
            continue
        count = _FIXED_PAIR_COUNT.get(getattr(elem, 'element_type', ''), 2)
        for x, y, _dx, _dy, state, loc in fn():
            cports.append(Port(elem, loc, float(x), float(y), state, count, False))

    # 2. Union-find cluster the connector ports by proximity.
    parent = list(range(len(cports)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        parent[find(i)] = find(j)

    for i in range(len(cports)):
        for j in range(i + 1, len(cports)):
            if math.hypot(cports[i].x - cports[j].x,
                          cports[i].y - cports[j].y) < _CONN_SNAP_MM:
                union(i, j)

    clusters = {}
    for i, p in enumerate(cports):
        clusters.setdefault(find(i), []).append(p)

    # 3. Build a Junction per cluster; attach any trail with a pin on the cluster.
    trails = [elem for elem, _ in elements if isinstance(elem, Trail)]
    junctions = []
    for members in clusters.values():
        cx = sum(p.x for p in members) / len(members)
        cy = sum(p.y for p in members) / len(members)
        ports = list(members)
        for trail in trails:
            tp = _trail_pin_near(trail, members)
            if tp is not None:
                ports.append(Port(trail, 'pin', tp[0], tp[1], None,
                                  getattr(trail, 'starting_pairs', 0), True))
        junctions.append(Junction(ports, cx, cy))
    return junctions


def _trail_pin_near(trail, members):
    """Return (x, y) of a trail pin within snap of any member port, else None.

    Picks the closest pin so end and mid-edge attachments both work."""
    best = None
    best_d2 = (_CONN_SNAP_MM) ** 2
    for p in trail.pin_positions:
        if p.get('suppressed'):
            continue
        for m in members:
            d2 = (p['x'] - m.x) ** 2 + (p['y'] - m.y) ** 2
            if d2 < best_d2:
                best_d2 = d2
                best = (p['x'], p['y'])
    return best


# ── validation ─────────────────────────────────────────────────────────────────

def junction_warnings(junctions):
    """Return [{'x', 'y', 'message'}] for junctions that violate a fixed count.

    Rule (decision 2026-06-11): flag only when fixed-count elements can't balance
    and there is no variable element (trail / cloth figure) present to absorb the
    difference.  inflow pairs (connector exits) vs outflow demand (connector
    entries) must match when no trail is at the junction.
    """
    warnings = []
    for j in junctions:
        if len(j.ports) < 2:
            continue                      # a free end, not a junction
        if j.has_trail:
            continue                      # a trail can absorb/supply the difference
        inflow = sum(p.count for p in j.ports if p.role == 'inflow')
        outflow = sum(p.count for p in j.ports if p.role == 'outflow')
        if inflow and outflow and inflow != outflow:
            warnings.append({
                'x': j.x, 'y': j.y,
                'message': f'Pair-count mismatch: {inflow} pairs in, {outflow} out',
            })
    return warnings


def marker_warnings(markers, trails):
    """Warnings for explicit merge/split junctions (Phase C M2).

    At a marker, the pairs flowing in must equal the pairs flowing out —
    conservation, regardless of merge vs split.  Pairs in = sum of the
    `starting_pairs` of trails whose ▶ exits here; pairs out = sum of those
    whose ▶ enters here.  Flag only when *both* sides are present (an incomplete
    junction is just mid-drawing, not an error).
    """
    from app.thread_tracer import _build_marker_junctions
    warnings = []
    for mj in _build_marker_junctions(markers, trails):
        inflow = sum(r['trail'].effective_starting_pairs() for r in mj['inflow'])
        outflow = sum(r['trail'].effective_starting_pairs() for r in mj['outflow'])
        if inflow and outflow and inflow != outflow:
            warnings.append({
                'x': mj['x'], 'y': mj['y'],
                'message': f'Merge/split mismatch: {inflow} pairs in, {outflow} out',
            })
    return warnings


def bud_warnings(elements):
    """Flag buds whose pairs don't balance (Arc 4).

    A bud conserves pairs (Underwood): pairs in = pairs out.  Each spoke carries
    2 pairs, classed in/out by its plait's ▶ direction (set in
    canvas.recompute_buds).  A through-plait auto-balances (1 in + 1 out); an
    imbalance means plaits terminating at the bud don't balance.
    """
    from app.elements.bud import Bud
    warnings = []
    for elem, _ in elements:
        if isinstance(elem, Bud) and elem.pairs_in != elem.pairs_out:
            warnings.append({
                'x': elem.center[0], 'y': elem.center[1],
                'message': f'Bud unbalanced: {elem.pairs_in} pairs in, '
                           f'{elem.pairs_out} out',
            })
    return warnings


def validate_canvas(canvas):
    """Convenience: build junctions for a canvas and return count warnings."""
    import math
    from app.elements.trail import Trail
    from app.elements.bud import Bud, BUD_CAPTURE_MM
    elements = list(canvas._elements)

    # A bud owns the validation of the plaits that meet it (bud_warnings below),
    # so drop generic junction warnings that fall inside a bud — otherwise the
    # clustered plait ends there would double-report.
    bud_centers = [e.center for e, _ in elements if isinstance(e, Bud)]
    jw = [w for w in junction_warnings(build_junctions(elements))
          if not any(math.hypot(w['x'] - bx, w['y'] - by) < BUD_CAPTURE_MM
                     for bx, by in bud_centers)]

    trails = [e for e, _ in elements if isinstance(e, Trail)]
    warnings = jw
    warnings += marker_warnings(getattr(canvas, '_junction_markers', []), trails)
    warnings += bud_warnings(elements)
    return warnings
