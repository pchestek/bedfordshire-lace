"""Phase B: trace worker paths through the pattern.

For each element in working order, produce one PairPath per worker/pair
showing the geometric path that pair takes through the element.

Phase B scope
-------------
- Trails       : one worker path (zigzag through all pins sorted by arc-length)
- Plaits        : both pair paths (straight line between endpoints)
- Leaf tallies  : both pair paths (straight line between endpoints)
- Free events   : pair count tracked; don't affect worker geometry in Phase B
- Connections   : pair IDs carry across connected endpoints where counts match
- Closed trails, junctions, crossings: deferred to Phase C
"""
import math
from dataclasses import dataclass, field

_CONN_SNAP_MM = 3.0   # matches SNAP_RADIUS_MM in trail tool

PAIR_COLORS = [
    "#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4",
    "#42d4f4", "#f032e6", "#91cf50", "#469990", "#dcbeff",
    "#9a6324", "#800000", "#aaffc3", "#808000", "#ffd8b1",
    "#000075", "#a9a9a9", "#4169e1", "#ff6347", "#20b2aa",
]


@dataclass
class PairPath:
    pair_id: int
    color: str
    points: list = field(default_factory=list)  # [(x, y), ...]


def trace_pattern(canvas):
    """Return list[PairPath] for all traceable elements in the canvas."""
    from app.elements.trail import Trail
    from app.elements.plait import Plait
    from app.elements.leaf_tally import LeafTally

    elements = list(canvas._elements)

    # ── Collect direction endpoints ───────────────────────────────────────────
    # ep_info: (id(elem), ep_id) → (elem, ep_id, x, y, state)
    ep_info = {}
    for elem, _item in elements:
        fn = getattr(elem, 'direction_endpoints', None)
        if fn is None:
            continue
        for x, y, _dx, _dy, state, ep_id in fn():
            ep_info[(id(elem), ep_id)] = (elem, ep_id, float(x), float(y), state)

    # ── Build connection map ──────────────────────────────────────────────────
    # conn: key → key  (bidirectional; only endpoint pairs within snap distance)
    #
    # Trail↔trail proximity does NOT create a connection: two separate trails
    # that merely touch must keep independent worker colours (user 2026-06-11).
    # To make pairs flow continuously from one trail into another, the user joins
    # them (the Join button), which merges them into a single trail — so there is
    # nothing to detect here.  Proximity attachment is still used for plaits and
    # tallies, which legitimately attach to trail pins as connectors.
    ep_list = list(ep_info.items())
    conn = {}
    for i, (ka, (ea, _eid_a, xa, ya, _sa)) in enumerate(ep_list):
        for kb, (eb, _eid_b, xb, yb, _sb) in ep_list[i + 1:]:
            if isinstance(ea, Trail) and isinstance(eb, Trail):
                continue
            if math.hypot(xa - xb, ya - yb) < _CONN_SNAP_MM:
                conn[ka] = kb
                conn[kb] = ka

    # ── Pair count per element ────────────────────────────────────────────────
    def pair_count(elem):
        return elem.starting_pairs if isinstance(elem, Trail) else 2

    # ── Find free entry endpoints ─────────────────────────────────────────────
    # Free = state 'entry' with no upstream 'exit' connected to it.
    free_entry_keys = []
    for key, (elem, ep_id, x, y, state) in ep_info.items():
        if state != 'entry':
            continue
        if key not in conn:
            free_entry_keys.append(key)
        else:
            other_state = ep_info[conn[key]][4]
            if other_state != 'exit':
                free_entry_keys.append(key)

    # ── Trace from free entries (BFS) ─────────────────────────────────────────
    from collections import deque

    next_id = [0]

    def fresh_ids(n):
        ids = list(range(next_id[0], next_id[0] + n))
        next_id[0] += n
        return ids

    result = []
    traced = set()   # id(elem)
    active_paths = {}  # pair_id → PairPath growing at the "current tip"
    # deque: free-entry seeds go to the back; BFS-propagated items go to the
    # front so they are processed before leftover free entries.  This ensures
    # that an element reached via a connection (e.g. exit-to-exit) gets the
    # propagated pair IDs rather than fresh ones from its own free entry.
    queue = deque()

    for key in free_entry_keys:
        elem = ep_info[key][0]
        if id(elem) not in traced:
            queue.append((key, fresh_ids(pair_count(elem))))

    while queue:
        entry_key, pair_ids = queue.popleft()
        if entry_key not in ep_info:
            continue
        elem, ep_id, _x, _y, _state = ep_info[entry_key]
        if id(elem) in traced:
            continue
        traced.add(id(elem))

        paths, exit_ids = _trace_element(elem, ep_id, pair_ids)
        for path in paths:
            if path.pair_id in active_paths:
                # Continue the existing path segment: just extend its points.
                active_paths[path.pair_id].points.extend(path.points)
            else:
                active_paths[path.pair_id] = path
                result.append(path)

        exit_key = (id(elem), _opposite_ep(ep_id))
        if exit_key in conn:
            next_key = conn[exit_key]
            next_elem = ep_info[next_key][0]
            if id(next_elem) not in traced:
                nc = pair_count(next_elem)
                if len(exit_ids) == nc:
                    incoming = list(exit_ids)
                elif len(exit_ids) > nc:
                    incoming = exit_ids[:nc]
                else:
                    incoming = exit_ids + fresh_ids(nc - len(exit_ids))
                queue.append((next_key, incoming))

    # ── Trace any unvisited elements ─────────────────────────────────────────
    for elem, _item in elements:
        if id(elem) in traced:
            continue
        # Closed trails have no direction endpoints — trace from arc-start.
        if isinstance(elem, Trail) and elem.closed:
            paths, _ = _trace_trail(elem, 'start', fresh_ids(pair_count(elem)))
            result.extend(paths)
            traced.add(id(elem))
            continue
        fn = getattr(elem, 'direction_endpoints', None)
        if fn is None:
            continue
        eps = list(fn())
        if not eps:
            continue
        entry = next((e for e in eps if e[4] == 'entry'), eps[0])
        _x, _y, _dx, _dy, _state, ep_id = entry
        paths, _ = _trace_element(elem, ep_id, fresh_ids(pair_count(elem)))
        result.extend(paths)
        traced.add(id(elem))

    return result


# ── Helpers ───────────────────────────────────────────────────────────────────

def _opposite_ep(ep_id):
    return {'start': 'end', 'end': 'start',
            'pin1': 'pin2', 'pin2': 'pin1'}.get(ep_id, ep_id)


def _trace_element(elem, entry_ep_id, pair_ids):
    """Returns (list[PairPath], exit_pair_ids)."""
    from app.elements.trail import Trail
    if isinstance(elem, Trail):
        return _trace_trail(elem, entry_ep_id, pair_ids)
    return _trace_two_pair(elem, entry_ep_id, pair_ids)


def _trace_trail(trail, entry_ep_id, pair_ids):
    """Worker path: the worker zigzags across the trail, strictly alternating
    edges — left pin, right pin, left, right — one crossing per row, reusing a
    shared pin 2–3 times where a sharp corner makes it turn at the same hole.

    For single-piece trails the visiting order (including corner reuse) is
    precomputed at placement time and stored in `trail.worker_order`; we just
    replay it, reversed when the worker enters from the 'end'.  Multi-piece
    trails (figure-8 / variable-width) have no stored order, so fall back to
    interleaving the two edges' pins by stored arc-length.
    """
    from app.elements.trail import _polyline_arcs, _nearest_arc

    worker_id = pair_ids[0]
    color = PAIR_COLORS[worker_id % len(PAIR_COLORS)]

    if trail.worker_order:
        points = list(trail.worker_order)
        if entry_ep_id == 'end':
            points = list(reversed(points))
        return [PairPath(pair_id=worker_id, color=color, points=points)], list(pair_ids)

    unsuppressed = [p for p in trail.pin_positions if not p.get('suppressed')]
    if not unsuppressed or not trail.centerline:
        return [], pair_ids

    arcs = _polyline_arcs(trail.centerline)

    def arc_key(p):
        if 'arc' in p:
            return p['arc']
        return _nearest_arc(trail.centerline, arcs, (p['x'], p['y']))

    a_pins = sorted([p for p in unsuppressed if p.get('side') == 'a'], key=arc_key)
    b_pins = sorted([p for p in unsuppressed if p.get('side') == 'b'], key=arc_key)
    other  = sorted([p for p in unsuppressed if p.get('side') not in ('a', 'b')],
                    key=arc_key)

    if entry_ep_id == 'end':
        a_pins = list(reversed(a_pins))
        b_pins = list(reversed(b_pins))
        other  = list(reversed(other))

    ordered = []
    for i in range(max(len(a_pins), len(b_pins))):
        if i < len(a_pins):
            ordered.append(a_pins[i])
        if i < len(b_pins):
            ordered.append(b_pins[i])
    ordered.extend(other)

    points = [(p['x'], p['y']) for p in ordered]
    return [PairPath(pair_id=worker_id, color=color, points=points)], list(pair_ids)


def _trace_two_pair(elem, entry_ep_id, pair_ids):
    """Both pair paths for a plait or leaf tally (same line, different IDs)."""
    from app.elements.plait import Plait

    if isinstance(elem, Plait):
        ep_a, ep_b = elem.start, elem.end
    else:
        ep_a, ep_b = elem.pin1, elem.pin2

    if entry_ep_id in ('end', 'pin2'):
        ep_a, ep_b = ep_b, ep_a

    paths = []
    for pid in pair_ids[:2]:
        color = PAIR_COLORS[pid % len(PAIR_COLORS)]
        paths.append(PairPath(pair_id=pid, color=color,
                              points=[tuple(ep_a), tuple(ep_b)]))
    return paths, list(pair_ids[:2])
