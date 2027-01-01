"""Trace worker / pair paths through the pattern (Phase B + Phase C M1).

For each element in working order, produce one PairPath per worker/pair showing
the geometric path that pair takes through the element.

Routing model (Phase C, Milestone 1 — 2026-06-23)
-------------------------------------------------
Pairs flow through **junctions** (clusters of coincident element ports) rather
than a one-to-one endpoint map.  A connector (plait / leaf tally) attached to a
trail — at an endpoint OR mid-edge — inherits the trail's two passive pairs
*nearest its attaching edge*; the trail's worker always stays with the trail
(user decisions, docs/phase-c-junctions.md §11).  This makes mid-edge connectors
recolour correctly and pairs flow continuously trail → connector → trail.

Element tracing itself is unchanged from Phase B (`_trace_trail` replays the
stored worker order; `_trace_two_pair` draws a connector's two pair paths).

Auto-narrow (Phase C Step 2, resumed 2026-07-16): `connector_trail_events`
derives the implicit width events a mid-edge connector imposes on a trail — a
connector taking pairs OUT cuts the trail (narrows downstream), one delivering
pairs IN adds (widens).  `canvas.recompute_connector_widths` feeds these into
`Trail.implicit_events` before geometry/tracing, so the trail's drawn width
follows the pair flow.  Rides on the Step-1 variable-width pin pipeline
(worker_order + cusp apex pins), which is why it renders correctly now.
See docs/phase-c-junctions.md §7, §11.
"""
import math
from collections import deque
from dataclasses import dataclass, field
from app.thread_settings import pin_spacing_mm, pair_width_mm, plait_half_width_mm
from app.elements.base_element import PAIRS_PER_END, new_pairs_at

_CONN_SNAP_MM = 3.0   # matches SNAP_RADIUS_MM in trail tool
_ENDPOINT_EPS_MM = 0.5  # a trail pin this close to waypoint[0]/[-1] is an endpoint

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


# ── Route junction model ─────────────────────────────────────────────────────

@dataclass
class _RJ:
    """A routing junction: connector ports + the trail pins that coincide.

    cports: [{'elem', 'loc', 'x', 'y', 'state'}]  (plait/tally endpoints)
    tports: [{'trail', 'x', 'y', 'side', 'kind', 'endloc'}]
            kind ∈ {'entry', 'exit'} for a trail endpoint (with endloc
            'start'/'end'), or 'side' for a mid-edge attachment (endloc None).
    """
    cports: list = field(default_factory=list)
    tports: list = field(default_factory=list)


def _build_junctions(elements, trails):
    """Cluster connector endpoints (union-find by proximity); attach the nearest
    trail pin per trail to each cluster (end OR mid-edge).  Mirrors
    junctions.build_junctions but keeps the entry/exit/side detail tracing needs.
    """
    from app.elements.trail import Trail

    cports = []
    for elem, _item in elements:
        if isinstance(elem, Trail):
            continue
        fn = getattr(elem, 'direction_endpoints', None)
        if fn is None:
            continue
        for x, y, _dx, _dy, state, loc in fn():
            cports.append({'elem': elem, 'loc': loc,
                           'x': float(x), 'y': float(y), 'state': state})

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
            if math.hypot(cports[i]['x'] - cports[j]['x'],
                          cports[i]['y'] - cports[j]['y']) < _CONN_SNAP_MM:
                union(i, j)

    clusters = {}
    for i in range(len(cports)):
        clusters.setdefault(find(i), []).append(cports[i])

    junctions = []
    for members in clusters.values():
        rj = _RJ(cports=list(members))
        for trail in trails:
            tp = _nearest_trail_pin(trail, members)
            if tp is not None:
                px, py, side = tp
                kind, endloc = _trail_pin_kind(trail, px, py)
                rj.tports.append({'trail': trail, 'x': px, 'y': py,
                                  'side': side, 'kind': kind, 'endloc': endloc})
        junctions.append(rj)
    return junctions


def _nearest_trail_pin(trail, members):
    """Closest unsuppressed (x, y, side) pin of `trail` within snap of any
    member port, else None."""
    best = None
    best_d2 = _CONN_SNAP_MM ** 2
    for p in trail.pin_positions:
        if p.get('suppressed'):
            continue
        for m in members:
            d2 = (p['x'] - m['x']) ** 2 + (p['y'] - m['y']) ** 2
            if d2 < best_d2:
                best_d2 = d2
                best = (p['x'], p['y'], p.get('side'))
    return best


def _trail_pin_kind(trail, px, py):
    """Classify a trail attachment pin as the trail's entry/exit endpoint or a
    mid-edge 'side' attachment.  Returns (kind, endloc)."""
    if not trail.closed and len(trail.waypoints) >= 2:
        if math.hypot(px - trail.waypoints[0][0],
                      py - trail.waypoints[0][1]) < _ENDPOINT_EPS_MM:
            return trail.direction_start, 'start'
        if math.hypot(px - trail.waypoints[-1][0],
                      py - trail.waypoints[-1][1]) < _ENDPOINT_EPS_MM:
            return trail.direction_end, 'end'
    return 'side', None


def _entry_loc(elem):
    """Endpoint id of the element's 'entry' marker, or None (closed trail)."""
    for _x, _y, _dx, _dy, state, loc in elem.direction_endpoints():
        if state == 'entry':
            return loc
    return None


def _near_trail_end(trail, px, py):
    """True if pin (px, py) is within ~one pin-spacing (arc-length) of an open
    trail's start or end.  `_trail_pin_kind`'s 0.5 mm endpoint test misses these
    on a WIDE trail — the end pins sit half-a-width off the centreline endpoint,
    so they get mislabelled 'side'.  We re-check by arc position: an attachment
    at the very end is a handoff, not a mid-trail branch, and must NOT narrow the
    whole trail."""
    from app.elements.trail import _polyline_arcs, _nearest_arc
    if trail.closed or not trail.centerline:
        return False
    arcs = _polyline_arcs(trail.centerline)
    total = arcs[-1] if arcs else 0.0
    a = _nearest_arc(trail.centerline, arcs, (px, py))
    tol = pin_spacing_mm() * 0.75
    return a <= tol or a >= total - tol


def connector_trail_events(elements):
    """Auto-narrow (Step 2): derive the implicit width events a mid-edge connector
    imposes on a trail (docs/phase-c-junctions.md §7).

    Returns {id(trail): [{'x','y','count','is_cut'}, ...]}.  Only **mid-edge**
    attachments generate width events; endpoint attachments are handoffs handled
    by the tracer's pair-flow (no double-count, no whole-trail narrowing).  A
    connector whose endpoint is an 'entry' there takes pairs OUT of the trail
    (cut → narrow); an 'exit' delivers pairs INTO the trail (add → widen).  Net
    deltas at one pin combine.
    """
    from app.elements.trail import Trail
    trails = [e for e, _ in elements if isinstance(e, Trail)]
    out = {}
    for j in _build_junctions(elements, trails):
        side_tports = [tp for tp in j.tports
                       if tp['kind'] == 'side'
                       and not _near_trail_end(tp['trail'], tp['x'], tp['y'])]
        if not side_tports:
            continue
        # Pairs added at the pin go into a connector starting there first:
        # only the rest of its pairs are taken from the trail.
        delta = sum(PAIRS_PER_END if cp['state'] == 'exit' else
                    -(PAIRS_PER_END - new_pairs_at(cp['elem'], cp['loc']))
                    for cp in j.cports)
        if delta == 0:
            continue
        for tp in side_tports:
            out.setdefault(id(tp['trail']), []).append(
                {'x': tp['x'], 'y': tp['y'],
                 'count': abs(delta), 'is_cut': delta < 0,
                 'side': tp['side']})   # one-sided: narrow/widen the attach edge
    return out


def connector_trail_attachments(elements):
    """Connector ends attached MID-EDGE to a trail, as the width logic sees them:
    [{'elem', 'loc', 'trail', 'x', 'y'}] where (x, y) is the trail pin the end
    attaches to (it may sit up to _CONN_SNAP_MM away from it).  Used to put
    such ends exactly on their pin, so a narrowing edge can carry them along."""
    from app.elements.trail import Trail
    trails = [e for e, _ in elements if isinstance(e, Trail)]
    out = []
    for j in _build_junctions(elements, trails):
        for tp in j.tports:
            if tp['kind'] != 'side' or _near_trail_end(tp['trail'], tp['x'], tp['y']):
                continue
            for cp in j.cports:
                out.append({'elem': cp['elem'], 'loc': cp['loc'],
                            'trail': tp['trail'], 'x': tp['x'], 'y': tp['y']})
    return out


# ── Merge/split trail junctions (Phase C M2) ─────────────────────────────────

def _trail_ends(trail):
    """Yield (loc, (x, y), state) for an open trail's two ends.

    state is the end's ▶ direction: 'exit' = pairs leave the trail here (an
    inflow to a junction), 'entry' = pairs enter here (an outflow of a junction).
    Closed trails have no ends and yield nothing.
    """
    if trail.closed or len(trail.waypoints) < 2:
        return
    yield ('start', (float(trail.waypoints[0][0]), float(trail.waypoints[0][1])),
           trail.direction_start)
    yield ('end', (float(trail.waypoints[-1][0]), float(trail.waypoints[-1][1])),
           trail.direction_end)


def _build_marker_junctions(markers, trails):
    """Group trail ends around each explicit junction marker (docs §8).

    Returns a list of {'x','y','inflow':[rec],'outflow':[rec]} where each rec is
    {'trail','loc','x','y'}.  A marker with two inflow + one outflow trail is a
    merge; one inflow + two outflow is a split — the tracer routes pairs
    accordingly.  Markers with no trail ends yet (still being drawn) contribute
    nothing.
    """
    mjs = []
    for m in markers:
        inflow, outflow = [], []
        for trail in trails:
            for loc, (ex, ey), state in _trail_ends(trail):
                if math.hypot(ex - m['x'], ey - m['y']) < _CONN_SNAP_MM:
                    rec = {'trail': trail, 'loc': loc, 'x': ex, 'y': ey}
                    (inflow if state == 'exit' else outflow).append(rec)
        if inflow or outflow:
            mjs.append({'x': m['x'], 'y': m['y'],
                        'inflow': inflow, 'outflow': outflow})
    return mjs


def _split_slice(mj, trail, merged):
    """The slice of `merged` pair ids that this outflow `trail` should receive.

    Merge (one outflow) → the whole list.  Split (several outflows) → a
    contiguous slice sized by each outflow trail's pair count, assigned in a
    stable order (by end position) so it doesn't jump between recomputes.
    """
    outs = mj['outflow']
    if len(outs) <= 1:
        return merged
    ordered = sorted(outs, key=lambda r: (r['x'], r['y'], id(r['trail'])))
    offset = 0
    for rec in ordered:
        k = rec['trail'].effective_starting_pairs()
        if rec['trail'] is trail:
            return merged[offset:offset + k]
        offset += k
    return merged


# ── Tracing ──────────────────────────────────────────────────────────────────

@dataclass
class TieOff:
    """A pair thrown out (tied off) where the trail narrows by a free cut.
    (x, y) is where the mark is drawn: the trail's middle at the cut, since
    the pair thrown out is one of the centre passives."""
    pair_id: int
    color: str
    x: float
    y: float


class _Lane:
    """One run of passives worked along a trail: the whole of an open trail,
    or one half of a loop worked both ways from its Start Point.  `dq` holds
    the passive pair ids from the a-edge to the b-edge; `events` are what
    happens along the way, in working order, and `i` is how far it has got."""

    def __init__(self, trail, passives, events):
        self.trail = trail
        self.worker = None
        self.dq = deque(passives)
        self.events = events
        self.i = 0

    @property
    def finished(self):
        return self.i >= len(self.events)


def _kind(elem):
    """'plait' or 'tally' — pairs keep to their kind at a crossing."""
    from app.elements.plait import Plait
    return 'plait' if isinstance(elem, Plait) else 'tally'


def _is_passthrough(j, tp):
    """True if at this trail pin as many pairs arrive from connectors as
    leave in others (net zero, like auto-narrow), away from the trail's own
    start: the arriving pairs just carry on."""
    if tp['kind'] == 'entry':
        return False
    arrive = sum(1 for cp in j.cports if cp['state'] == 'exit')
    if not arrive:
        return False
    delta = sum(PAIRS_PER_END if cp['state'] == 'exit' else
                -(PAIRS_PER_END - new_pairs_at(cp['elem'], cp['loc']))
                for cp in j.cports)
    return delta == 0


def _across(polyline, xy):
    """Unit vector square to `polyline` at the point nearest xy."""
    best, best_d2 = (0.0, 1.0), float('inf')
    px, py = xy
    for (x1, y1), (x2, y2) in zip(polyline, polyline[1:]):
        dx, dy = x2 - x1, y2 - y1
        L2 = dx * dx + dy * dy
        if L2 == 0:
            continue
        t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
        d2 = (x1 + t * dx - px) ** 2 + (y1 + t * dy - py) ** 2
        if d2 < best_d2:
            L = math.sqrt(L2)
            best, best_d2 = (-dy / L, dx / L), d2
    return best


def _closest_point(polyline, xy):
    """The point of `polyline` nearest xy."""
    best, best_d2 = None, float('inf')
    px, py = xy
    for (x1, y1), (x2, y2) in zip(polyline, polyline[1:]):
        dx, dy = x2 - x1, y2 - y1
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
        qx, qy = x1 + t * dx, y1 + t * dy
        d2 = (qx - px) ** 2 + (qy - py) ** 2
        if d2 < best_d2:
            best, best_d2 = (qx, qy), d2
    return best if best is not None else (px, py)


def trace_pattern(canvas):
    """Return list[PairPath] for all traceable elements in the canvas."""
    return trace_pattern_full(canvas)[0]


def trace_pattern_full(canvas):
    """Return (list[PairPath], list[TieOff]) for the canvas.

    Each trail's passive pairs are followed along the trail in working order
    (per half for a loop with a Start Point): a tally/plait leaving takes the
    passives nearest its edge, pairs arriving join the passives at that edge,
    `+` adds fresh pairs to the middle and `−` throws out pairs from the
    middle of the passives (tied off — the lacemaker's rule, 2026-12-31)."""
    from app.elements.trail import (Trail, _polyline_arcs, _nearest_arc,
                                    _event_at_junction)

    elements = list(canvas._elements)
    trails = [e for e, _ in elements if isinstance(e, Trail)]
    conns = [e for e, _ in elements
             if not isinstance(e, Trail) and getattr(e, 'direction_endpoints', None)]

    junctions = _build_junctions(elements, trails)

    # Index: which junction touches each connector endpoint / trail endpoint.
    conn_port_j = {}    # (id(conn), loc) -> _RJ
    trail_end_j = {}    # (id(trail), 'start'/'end') -> _RJ
    trail_juncs = {}    # id(trail) -> [(j, tport)] — junctions worked on that trail
    for j in junctions:
        for cp in j.cports:
            conn_port_j[(id(cp['elem']), cp['loc'])] = j
        for tp in j.tports:
            if tp['endloc'] is not None:
                trail_end_j[(id(tp['trail']), tp['endloc'])] = j
        if j.tports:
            tp = j.tports[0]
            trail_juncs.setdefault(id(tp['trail']), []).append((j, tp))

    # Explicit merge/split markers → trail-to-trail junctions (M2).
    markers = getattr(canvas, '_junction_markers', [])
    marker_js = _build_marker_junctions(markers, trails)
    marker_out_j = {}   # (id(trail), loc) -> mj, for each outflow (entry) end
    for mj in marker_js:
        for rec in mj['outflow']:
            marker_out_j[(id(rec['trail']), rec['loc'])] = mj

    next_id = [0]

    def fresh(n):
        ids = list(range(next_id[0], next_id[0] + n))
        next_id[0] += n
        return ids

    lanes = {}       # id(trail) -> [_Lane, ...]
    leave_ids = {}   # (id(conn), loc) -> pair ids it takes where it leaves a trail
    conn_ids = {}    # id(conn)  -> [pair_id, pair_id]
    trail_out_ids = {}  # id(trail) -> [pair_id, ...] this trail hands off at its ends
    done = set()     # id(elem) traced
    paths = []
    tie_offs = []

    def _trail_entry_loc(trail):
        if trail.closed:
            return 'start'
        return 'start' if trail.direction_start == 'entry' else 'end'

    # ── Lanes: the passives worked along each trail ──────────────────────────

    def lane_key(trail, halves):
        """xy -> (lane name, position along that lane in working order)."""
        if halves is not None:
            _f, _b, near, s0, L = halves

            def key(xy):
                r = (near(xy) - s0) % L
                return ('fwd', r) if r <= L / 2.0 else ('bwd', L - r)
            return key
        pts = list(trail.centerline or [])
        if len(pts) < 2:
            return lambda xy: ('main', 0.0)
        arcs = _polyline_arcs(pts)
        total = arcs[-1]
        rev = not trail.closed and _trail_entry_loc(trail) == 'end'

        def key(xy):
            a = _nearest_arc(pts, arcs, xy)
            return ('main', total - a if rev else a)
        return key

    def build_lanes(trail, starts, halves):
        """starts: {lane name: passive ids}.  Sort the trail's junctions and
        free add/cut events into their lanes, in working order; at one pin the
        junction comes first (pairs arriving join, then any are thrown out)."""
        key = lane_key(trail, halves)
        evs = {name: [] for name in starts}
        for j, tp in trail_juncs.get(id(trail), []):
            if _is_passthrough(j, tp):
                continue          # settled by settle_passthrough, not the lane
            name, pos = key((tp['x'], tp['y']))
            evs.setdefault(name, []).append((round(pos, 2), 0, ('j', j, tp)))
        jpins = [{'x': tp['x'], 'y': tp['y']} for _j, tp in trail_juncs.get(id(trail), [])]
        for e in trail.free_events:
            # At a connector's pin (matched by distance: the stored point can
            # drift from the moved pin) the event comes after the connector.
            at = _event_at_junction(e, jpins) or e
            name, pos = key((at['x'], at['y']))
            evs.setdefault(name, []).append((round(pos, 2), 1, ('f', e)))
        out = []
        for name, ids in starts.items():
            ev = [x[2] for x in sorted(evs.get(name, []), key=lambda x: x[:2])]
            out.append(_Lane(trail, ids, ev))
        lanes[id(trail)] = out

    def share_out(j, arrivals, use_arrivals=True):
        """Share the arriving pairs at junction `j` among the connectors
        leaving it.  The lacemaker's rule (2026-12-31): the pairs CROSS and keep
        to their kind — a tally's pairs go on to the next tally, a plait's to
        the next plait; any left over are shared out in order.  Returns
        ({(id(elem), loc): ids}, leftover ids); a leaver may get fewer than
        it needs — the caller makes up the rest."""
        by_kind = {}
        order = []
        if use_arrivals:
            for cp in arrivals:
                ids = list(conn_ids.get(id(cp['elem']), []))
                by_kind.setdefault(_kind(cp['elem']), []).append(ids)
                order.append(ids)
        got = {}
        leavers = [cp for cp in j.cports if cp['state'] == 'entry']
        for cp in leavers:
            need = PAIRS_PER_END - new_pairs_at(cp['elem'], cp['loc'])
            mine = []
            for ids in by_kind.get(_kind(cp['elem']), []):
                while ids and len(mine) < need:
                    mine.append(ids.pop(0))
            got[(id(cp['elem']), cp['loc'])] = mine
        for cp in leavers:                      # then whatever is left, in order
            need = PAIRS_PER_END - new_pairs_at(cp['elem'], cp['loc'])
            mine = got[(id(cp['elem']), cp['loc'])]
            for ids in order:
                while ids and len(mine) < need:
                    mine.append(ids.pop(0))
        leftover = [pid for ids in order for pid in ids]
        return got, leftover

    def settle_at(j):
        """Settle every leaver at `j` from the arriving pairs alone (fresh
        pairs make up any shortfall).  False if an arrival isn't traced yet."""
        arrivals = [cp for cp in j.cports if cp['state'] == 'exit']
        if any(id(cp['elem']) not in done for cp in arrivals):
            return False
        got, _left = share_out(j, arrivals)
        for cp in j.cports:
            if cp['state'] != 'entry':
                continue
            key = (id(cp['elem']), cp['loc'])
            need = PAIRS_PER_END - new_pairs_at(cp['elem'], cp['loc'])
            leave_ids[key] = fresh(PAIRS_PER_END - need) + got[key] + \
                fresh(need - len(got[key]))
        return True

    def settle_passthrough(j):
        """At a pin where exactly as many pairs arrive from tallies/plaits as
        leave in others, the arriving pairs carry straight on and the trail is
        untouched (no width change either).  False if still waiting."""
        return settle_at(j)

    def take(lane, side, k):
        """k passives from the edge nearest `side`; fresh if run out."""
        out = []
        for _ in range(k):
            if not lane.dq:
                break
            out.append(lane.dq.pop() if side == 'b' else lane.dq.popleft())
        return out + fresh(k - len(out))

    def put(lane, side, ids):
        """Lay ids in at the `side` edge ('a'/'b'), or the middle (None)."""
        if side == 'b':
            lane.dq.extend(ids)
        elif side == 'a':
            lane.dq.extendleft(reversed(ids))
        else:
            mid = len(lane.dq) // 2
            for k, pid in enumerate(ids):
                lane.dq.insert(mid + k, pid)

    deferred = set()   # id(event) put off to the end of its lane once

    def ready(ev):
        return ev[0] != 'j' or all(id(cp['elem']) in done
                                   for cp in ev[1].cports if cp['state'] == 'exit')

    def step(lane, force=False):
        """Work the lane's next event.  False (nothing changed) if it needs
        pairs from a connector not traced yet.  With `force` (everything else
        is stuck: a cycle, e.g. a loop with no Start Point, which has no real
        beginning) the event is first put off to the end of the lane so the
        rest can go on; only if it is stuck again is the connector traced
        with fresh pairs."""
        ev = lane.events[lane.i]
        if ev[0] == 'j':
            _k, j, tp = ev
            arrivals = [cp for cp in j.cports if cp['state'] == 'exit']
            if any(id(cp['elem']) not in done for cp in arrivals):
                if not force:
                    return False
                # Work the first later event that is ready, if any, then
                # come back to this one.
                for k in range(lane.i + 1, len(lane.events)):
                    if ready(lane.events[k]):
                        lane.events.insert(lane.i, lane.events.pop(k))
                        return step(lane)
                if id(ev) not in deferred:
                    deferred.add(id(ev))
                    lane.events.append(lane.events.pop(lane.i))
                    return True
            for cp in arrivals:
                if id(cp['elem']) not in done:
                    trace_conn(cp['elem'], force_fresh=True)
                    done.add(id(cp['elem']))
            # Arriving pairs carry straight on into connectors leaving here
            # first — except at the trail's own start, where they are its
            # starting pairs, already counted.
            shared, A = share_out(j, arrivals, use_arrivals=tp['kind'] != 'entry')
            for cp in j.cports:
                if cp['state'] != 'entry':
                    continue
                added = new_pairs_at(cp['elem'], cp['loc'])
                need = PAIRS_PER_END - added
                got = shared[(id(cp['elem']), cp['loc'])]
                if len(got) < need:
                    got += take(lane, tp['side'], need - len(got))
                leave_ids[(id(cp['elem']), cp['loc'])] = fresh(added) + got
            # The rest join the trail's passives at their edge — only where the
            # trail widens for them (a mid-edge join, as auto-narrow sees it).
            if A and tp['kind'] == 'side' and \
                    not _near_trail_end(tp['trail'], tp['x'], tp['y']):
                put(lane, tp['side'], A)
        else:
            e = ev[1]
            if e['is_cut']:
                cut = []
                for _ in range(int(e['count'])):
                    if not lane.dq:
                        break
                    mid = len(lane.dq) // 2
                    cut.append(lane.dq[mid])
                    del lane.dq[mid]
                add_tie_offs(lane.trail, e, cut)
            else:
                put(lane, None, fresh(int(e['count'])))
        lane.i += 1
        return True

    def add_tie_offs(trail, e, cut):
        """Marks for the pairs thrown out at free cut `e`: in the middle of
        the band at that pin (half-way to the nearest pin on the other edge —
        not the centreline, which one-sided narrowing leaves off-centre),
        side by side across the trail if several."""
        if not cut:
            return
        pins = [p for p in trail.pin_positions if not p.get('suppressed')]
        if not pins:
            return
        pin = min(pins, key=lambda p: math.hypot(p['x'] - e['x'], p['y'] - e['y']))
        other = [p for p in pins if p.get('side') != pin.get('side')]
        if other:
            opp = min(other, key=lambda p: math.hypot(p['x'] - pin['x'], p['y'] - pin['y']))
        else:
            cx, cy = _closest_point(list(trail.centerline or [(pin['x'], pin['y'])]),
                                    (pin['x'], pin['y']))
            opp = {'x': 2 * cx - pin['x'], 'y': 2 * cy - pin['y']}
        mx, my = (pin['x'] + opp['x']) / 2.0, (pin['y'] + opp['y']) / 2.0
        # Spread several marks straight across the trail (square to its
        # direction), not along the pin-to-pin line, which slants at a taper.
        ux, uy = _across(list(trail.centerline or []), (mx, my))
        if (pin['x'] - opp['x']) * ux + (pin['y'] - opp['y']) * uy < 0:
            ux, uy = -ux, -uy
        gap = 1.5
        for k, pid in enumerate(cut):
            o = (k - (len(cut) - 1) / 2.0) * gap
            tie_offs.append(TieOff(pair_id=pid,
                                   color=PAIR_COLORS[pid % len(PAIR_COLORS)],
                                   x=mx + ux * o, y=my + uy * o))

    def finish_trail(trail):
        """Once all its lanes are worked, what the trail hands on at its ends."""
        ls = lanes.get(id(trail))
        if ls is None or id(trail) in trail_out_ids or not all(l.finished for l in ls):
            return False
        out = []
        for lane in ls:
            out += [lane.worker] + list(lane.dq)
        trail_out_ids[id(trail)] = out
        return True

    # ── Elements ─────────────────────────────────────────────────────────────

    def trace_trail(trail, force_fresh=False):
        """Trace one trail.  Returns True if traced, False if it must wait for an
        upstream connector that feeds its entry."""
        eloc = _trail_entry_loc(trail)
        inflow = []
        if not force_fresh:
            j = trail_end_j.get((id(trail), eloc))
            if j:
                for cp in j.cports:
                    if cp['state'] == 'exit':          # connector feeds the trail
                        if id(cp['elem']) not in done:
                            return False               # wait for it
                        inflow += conn_ids.get(id(cp['elem']), [])
            # Merge/split: pairs arriving from other trails at this entry end.
            mj = marker_out_j.get((id(trail), eloc))
            if mj:
                merged = []
                for rec in mj['inflow']:
                    it = rec['trail']
                    if id(it) not in trail_out_ids:
                        return False                   # wait for the feeder trails
                    merged += trail_out_ids.get(id(it), [])
                inflow += _split_slice(mj, trail, merged)
        n = trail.effective_starting_pairs()
        if trail.closed and getattr(trail, 'start_anchor', None) is not None \
                and trail.worker_order and trail.centerline:
            # Loop worked from its Start Point down BOTH sides at once: two
            # trails of n pairs each (n + n hung at the start), meeting
            # half-way round.
            halves = _split_loop_worker(trail)
            if halves is not None:
                fwd_pts, bwd_pts, near, s0, L = halves
                ids_f, ids_b = fresh(n), fresh(n)
                for ids, pts in ((ids_f, fwd_pts), (ids_b, bwd_pts)):
                    wid = ids[0]
                    paths.append(PairPath(pair_id=wid,
                                          color=PAIR_COLORS[wid % len(PAIR_COLORS)],
                                          points=pts))
                build_lanes(trail, {'fwd': ids_f[1:], 'bwd': ids_b[1:]}, halves)
                lanes[id(trail)][0].worker = ids_f[0]
                lanes[id(trail)][1].worker = ids_b[0]
                return True
        pair_ids = (inflow + fresh(max(0, n - len(inflow))))[:n] if inflow else fresh(n)
        p, _ = _trace_trail(trail, eloc, pair_ids)
        paths.extend(p)
        build_lanes(trail, {'main': list(pair_ids[1:])}, None)  # worker stays
        lanes[id(trail)][0].worker = pair_ids[0] if pair_ids else None
        return True

    def trace_conn(conn, force_fresh=False):
        eloc = _entry_loc(conn)
        if eloc is None:
            eloc = next(iter(conn.direction_endpoints()))[5]
        j = None if force_fresh else conn_port_j.get((id(conn), eloc))
        if j is None:
            pair_ids = fresh(2)
        elif j.tports:
            # Leaves a trail: it takes what the trail's lane gave it when the
            # work got to this pin (arriving pairs first, then passives).
            pair_ids = leave_ids.get((id(conn), eloc))
            if pair_ids is None and _is_passthrough(j, j.tports[0]) \
                    and settle_passthrough(j):
                pair_ids = leave_ids.get((id(conn), eloc))
            if pair_ids is None:
                return False
        else:
            # Away from any trail: share the arriving pairs out among all the
            # connectors leaving this point (tally → tally, plait → plait).
            pair_ids = leave_ids.get((id(conn), eloc))
            if pair_ids is None:
                if not settle_at(j):
                    return False
                pair_ids = leave_ids.get((id(conn), eloc)) or fresh(2)
        p, _ = _trace_two_pair(conn, eloc, pair_ids)
        paths.extend(p)
        conn_ids[id(conn)] = pair_ids
        return True

    # ── Work it all out ──────────────────────────────────────────────────────

    def blocked_lanes():
        return [l for t in trails for l in lanes.get(id(t), []) if not l.finished]

    def fixpoint():
        """Trace / work whatever is ready until nothing changes."""
        changed = True
        while changed:
            changed = False
            for t in trails:
                if id(t) not in done and trace_trail(t):
                    done.add(id(t)); changed = True
            for lane in blocked_lanes():
                while not lane.finished and step(lane):
                    changed = True
            for t in trails:
                if finish_trail(t):
                    changed = True
            for c in conns:
                if id(c) not in done and trace_conn(c):
                    done.add(id(c)); changed = True

    # Break any cycle / leftover one step at a time with fresh pairs.
    while True:
        fixpoint()
        stuck = blocked_lanes()
        if stuck:
            step(stuck[0], force=True)
            continue
        t = next((t for t in trails if id(t) not in done), None)
        if t is not None:
            trace_trail(t, force_fresh=True); done.add(id(t))
            continue
        c = next((c for c in conns if id(c) not in done), None)
        if c is not None:
            trace_conn(c, force_fresh=True); done.add(id(c))
            continue
        break

    return paths, tie_offs


def _split_loop_worker(trail):
    """Split a closed loop's worker path at its Start Point and half-way round.

    Returns (forward_points, backward_points, near_fn, s0, L): the worker going
    one way round from the start to the half-way point, and the other worker
    going the other way (both listed from the start outward), plus what's needed
    to tell which half a point is on.  None if it can't be split."""
    from app.elements.trail import _polyline_arcs, _NearestArc
    pts = list(trail.centerline)
    if len(pts) < 3:
        return None
    arcs = _polyline_arcs(pts)
    L = arcs[-1]
    if L <= 0:
        return None
    near_ = _NearestArc(pts, arcs)
    near = lambda xy: near_(xy)
    s0 = near(trail.start_anchor)
    w = list(trail.worker_order)
    rel = [(near(p) - s0) % L for p in w]
    # Rotate so the sequence begins at the worker point nearest the start.
    k0 = min(range(len(w)), key=lambda i: min(rel[i], L - rel[i]))
    seq = w[k0:] + w[:k0]
    rseq = rel[k0:] + rel[:k0]
    if rseq and rseq[0] > L / 2.0:      # nearest point sits just before the start
        rseq[0] = 0.0
    m = next((i for i, r in enumerate(rseq) if i > 0 and r > L / 2.0), len(seq))
    fwd = seq[:m]
    bwd = [seq[0]] + list(reversed(seq[m:]))
    if len(fwd) < 2 or len(bwd) < 2:
        return None
    return fwd, bwd, near, s0, L


# ── Per-element tracing (unchanged from Phase B) ─────────────────────────────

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
