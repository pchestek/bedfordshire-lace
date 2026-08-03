"""Pinhole placement — row-walk / normal-offset approach.

`trail_edge_pinholes` walks the trail in ROWS (one worker crossing per row).
Rows are sampled along the centreline every half-spacing; even rows pin the
left ('a') edge, odd rows the right ('b') edge — the cloth-stitch stagger.
Each pin is the centreline sample offset along its local unit normal by
half_width.  This guarantees:

  - Matched counts: one pin per row per side, so the two edges stay equal and
    pin a[i] is radially opposite pin b[i] (the worker crosses perpendicular).
  - Curves fall out for free: equal centreline arc-steps fan apart on the outer
    edge and bunch on the inner edge, so outer pins spread and inner pins
    crowd — exactly as in real lace — without any projection onto the edges.

Cusp corners
------------
At a cusp the inner (concave) edge folds back on itself.  `_cusp_corner_info`
finds, per cusp, the inner side (from the turn cross-product sign), the inner
mitre NOTCH, the outer mitre SPIKE, and a fold-zone radius (hw·tan(turn/2)).
Inner-side rows inside the fold zone COLLAPSE onto a single notch pin, which the
worker REVISITS once per collapsed row — this is how a lacemaker turns a sharp
corner: a single pin used two or three times.  The outer edge keeps one pin per
row; the nearest outer pin is snapped to the spike tip.  Endpoint cusps snap the
end pins onto the actual edge cap corners.

Output
------
Returns (pins, worker_order): `pins` is the visible pricking (one physical pin
per hole); `worker_order` is the worker's visiting sequence in start→end order,
WITH reuse (a shared corner pin appears multiple times).  The thread tracer
replays `worker_order`; `Trail` stores it as `worker_order`.

Deduplication (0.55 × spacing): a row whose pin coincides with the previous
same-side pin reuses it instead of adding a duplicate (also catches the
closed-trail closure near-duplicate).
"""
import math

from app.geometry.bezier import sample_uniform


def _rows_from_polyline(polyline, step):
    """Uniformly resample a polyline every `step` mm, returning [(pt, unit_tan)]
    — the same shape sample_uniform() yields, so it can drive the row-walk when
    the centreline has been reshaped (e.g. a merge leg bent to run adjacent to
    the trunk) and no longer matches the bezier `segs`."""
    pts = [(float(x), float(y)) for x, y in polyline]
    if len(pts) < 2:
        return []
    arcs = [0.0]
    for i in range(1, len(pts)):
        arcs.append(arcs[-1] + math.hypot(pts[i][0] - pts[i-1][0],
                                          pts[i][1] - pts[i-1][1]))
    total = arcs[-1]
    rows = []
    d = 0.0
    j = 0
    while d <= total + 1e-9:
        while j < len(pts) - 2 and arcs[j+1] < d:
            j += 1
        seg = (arcs[j+1] - arcs[j]) or 1.0
        t = (d - arcs[j]) / seg
        x = pts[j][0] + t * (pts[j+1][0] - pts[j][0])
        y = pts[j][1] + t * (pts[j+1][1] - pts[j][1])
        tx, ty = pts[j+1][0] - pts[j][0], pts[j+1][1] - pts[j][1]
        L = math.hypot(tx, ty) or 1.0
        rows.append(((x, y), (tx / L, ty / L)))
        d += step
    return rows


def trail_edge_pinholes(left_edge, right_edge, pin_spacing_mm, segs, half_width,
                        cusps=None, closed=False, half_width_fn=None,
                        centerline=None):
    """
    Place staggered pinholes along the two edge polylines.

    left_edge, right_edge — lists of (x, y) from offset_polyline() or buffer().
    pin_spacing_mm        — centreline spacing between same-side consecutive pins.
    segs                  — Bezier segments from waypoints_to_bezier().
    half_width            — trail half-width in mm (constant-width fallback).
    cusps                 — optional list of bool parallel to waypoints;
                            True = cusp at that waypoint → force corner pin.
    half_width_fn         — optional callable `(x, y, side) → offset` giving the
                            LOCAL offset from the centreline to edge `side`
                            ('a', 'b', or None) at a centreline point.  When given,
                            each row is offset by the width for its side at that
                            point instead of the scalar `half_width`.  This lets a
                            variable-width trail get a proper worker_order + cusp
                            apex pins, AND lets the two edges narrow independently
                            (one-sided narrowing — a plait leaving edge 'b' pulls
                            in 'b' only).  side=None asks for a representative
                            width (used for cusp mitres).  None → constant.

    Returns (pins, worker_order):
        pins         — list of {'x', 'y', 'side': 'a'|'b', 'corner': bool, 'arc'}
                       (the visible pricking; one physical pin per hole).
        worker_order — list of (x, y) in start→end order, the path the worker
                       takes.  A shared corner pin appears multiple times (the
                       worker turns at it 2–3 times to round a sharp corner).
    """
    if not segs or not left_edge or not right_edge:
        return [], []

    # ── Walk the trail in ROWS (one worker crossing per row) ─────────────────
    # Rows are sampled every half-spacing; even rows pin the 'a' (left) edge,
    # odd rows the 'b' (right) edge — the cloth-stitch stagger.  Each pin is the
    # centreline sample offset along its local normal, which gives the two edges
    # matched counts with a[i] radially opposite b[i] (perpendicular worker
    # crossings, outer-curve pins fanning apart, inner bunching).
    #
    # At a CUSP the inner (concave) edge folds back on itself.  Rows whose
    # centreline point falls inside the fold zone collapse onto a single notch
    # pin, which the worker then revisits once per collapsed row — this is how a
    # lacemaker turns a sharp corner: a single pin used two or three times.  The
    # outer (convex) edge keeps one pin per row along its spike.
    half_step = pin_spacing_mm / 2.0
    if centerline is not None:
        rows = _rows_from_polyline(centerline, half_step)
    else:
        rows = sample_uniform(segs, half_step, n_dense=50, start_offset=0.0)

    def hw_at(x, y, side=None):
        return half_width_fn(x, y, side) if half_width_fn else half_width

    cinfo = _cusp_corner_info(segs, cusps, half_width, pin_spacing_mm,
                              left_edge, right_edge, closed=closed,
                              half_width_fn=half_width_fn)

    pins = []
    worker = []                 # list of pin-dict references (resolved at end)
    last = {'a': None, 'b': None}
    notch_pins = {}             # cusp index → shared notch pin dict
    _DEDUP_MM = pin_spacing_mm * 0.55

    for k, (pt, tan) in enumerate(rows):
        px, py = float(pt[0]), float(pt[1])
        side = 'a' if k % 2 == 0 else 'b'
        arc = k * half_step

        # Collapse onto a cusp notch when this inner-side row is inside its fold
        # zone.  The first such row creates the notch pin; the rest reuse it.
        hit = next((ci for ci, cu in enumerate(cinfo)
                    if side == cu['inner']
                    and math.hypot(px - cu['x'], py - cu['y']) < cu['zone']),
                   None)
        if hit is not None:
            if hit not in notch_pins:
                npd = {'x': cinfo[hit]['notch'][0], 'y': cinfo[hit]['notch'][1],
                       'side': side, 'corner': True, 'arc': arc}
                pins.append(npd)
                notch_pins[hit] = npd
            worker.append(notch_pins[hit])
            continue

        hw = hw_at(px, py, side)
        if side == 'a':
            x = px - hw * float(tan[1])
            y = py + hw * float(tan[0])
        else:
            x = px + hw * float(tan[1])
            y = py - hw * float(tan[0])

        lp = last[side]
        if lp is not None and math.hypot(x - lp['x'], y - lp['y']) < _DEDUP_MM:
            worker.append(lp)        # coincident pin — reuse it
        else:
            pd = {'x': x, 'y': y, 'side': side, 'corner': False, 'arc': arc}
            pins.append(pd)
            last[side] = pd
            worker.append(pd)

    # Put a pin exactly at each outer (convex) spike tip so the worker has a
    # turning pin there, and snap end pins to the edge caps for endpoint cusps.
    for cu in cinfo:
        # Snap the nearest outer pin to the spike tip.  Project the spike mitre
        # onto whichever edge it actually lies on — NOT the one named after the
        # outer pin side: on a closed trail the buffer-based left/right edges can
        # be swapped relative to the pin sides, so trusting the name puts the
        # apex pin on the inner ring and leaves the spike bare.
        ca = _nearest_on_polyline(left_edge, cu['spike'])
        cb = _nearest_on_polyline(right_edge, cu['spike'])
        spx, spy = cu['spike']
        sx, sy = ca if ((ca[0]-spx)**2 + (ca[1]-spy)**2) <= ((cb[0]-spx)**2 + (cb[1]-spy)**2) else cb
        _snap_nearest_pin(pins, cu['outer'], cu['x'], cu['y'], sx, sy)

    if not closed and cusps and left_edge and right_edge:
        if cusps[-1]:
            _snap_nearest_pin(pins, 'a', left_edge[-1][0], left_edge[-1][1],
                              left_edge[-1][0], left_edge[-1][1])
            _snap_nearest_pin(pins, 'b', right_edge[-1][0], right_edge[-1][1],
                              right_edge[-1][0], right_edge[-1][1])
        if cusps[0]:
            _snap_nearest_pin(pins, 'a', left_edge[0][0], left_edge[0][1],
                              left_edge[0][0], left_edge[0][1])
            _snap_nearest_pin(pins, 'b', right_edge[0][0], right_edge[0][1],
                              right_edge[0][0], right_edge[0][1])

    worker_order = [(p['x'], p['y']) for p in worker]
    return pins, worker_order


# ── Helpers ──────────────────────────────────────────────────────────────────

def _cusp_corner_info(segs, cusps, half_width, pin_spacing_mm,
                      left_edge, right_edge, closed=False, half_width_fn=None):
    """For each cusp, return the data the row-walk needs to round it:

        {'x','y'      : cusp waypoint position,
         'inner'      : 'a' or 'b' — the concave edge (folds; pins collapse),
         'outer'      : the convex edge (spike; one pin per row),
         'notch'      : mitre corner on the inner edge (shared turning pin),
         'spike'      : mitre corner on the outer edge (spike tip),
         'zone'       : fold-zone radius (mm) around the cusp on the inner edge}

    Inner side is read from the turn cross-product sign; the fold zone half-arc
    is hw·tan(turn/2) (how far the concave offset folds back) plus half a
    spacing of margin.
    """
    info = []
    if not cusps:
        return info
    # (in_seg, out_seg, waypoint) for each interior corner.  An interior cusp at
    # waypoint w sits between seg w-1 (incoming) and seg w (outgoing).  For a
    # closed trail also include the CLOSING corner at waypoint 0, which sits
    # between the last (wrap-around) segment and seg 0 — the old loop skipped it,
    # so a cusp at a closed trail's start point got no apex pin.
    corners = [(i, i + 1, i + 1) for i in range(len(segs) - 1)]
    if closed and len(segs) >= 2:
        corners.append((len(segs) - 1, 0, 0))
    for in_seg, out_seg, wp in corners:
        if not (wp < len(cusps) and cusps[wp]):
            continue
        pt = segs[in_seg][3]
        hw = half_width_fn(float(pt[0]), float(pt[1]), None) if half_width_fn else half_width
        ix = float(segs[in_seg][3][0]) - float(segs[in_seg][0][0])
        iy = float(segs[in_seg][3][1]) - float(segs[in_seg][0][1])
        n = math.hypot(ix, iy)
        d_in = (ix / n, iy / n) if n > 1e-9 else (1.0, 0.0)
        ox = float(segs[out_seg][3][0]) - float(segs[out_seg][0][0])
        oy = float(segs[out_seg][3][1]) - float(segs[out_seg][0][1])
        n = math.hypot(ox, oy)
        d_out = (ox / n, oy / n) if n > 1e-9 else (1.0, 0.0)

        cross = d_in[0] * d_out[1] - d_in[1] * d_out[0]
        if abs(cross) < 1e-3:
            continue   # straight-through; not a real corner
        turn = math.acos(max(-1.0, min(1.0, d_in[0] * d_out[0] + d_in[1] * d_out[1])))

        # Determine which edge is concave (the NOTCH, inner) vs convex (the SPIKE,
        # outer) by GEOMETRY, not a cross-product sign — the sign flips with the
        # trail's winding (open vs closed CW/CCW) and mis-assigned the spike on
        # closed loops.  The change-of-direction vector (d_out - d_in) points into
        # the concave side, so the mitre corner more aligned with it is the notch.
        mitre_a = _compute_offset_corner(float(pt[0]), float(pt[1]), d_in, d_out,
                                         hw, positive=True)
        mitre_b = _compute_offset_corner(float(pt[0]), float(pt[1]), d_in, d_out,
                                         hw, positive=False)
        tvx, tvy = d_out[0] - d_in[0], d_out[1] - d_in[1]
        dot_a = (mitre_a[0] - float(pt[0])) * tvx + (mitre_a[1] - float(pt[1])) * tvy
        dot_b = (mitre_b[0] - float(pt[0])) * tvx + (mitre_b[1] - float(pt[1])) * tvy
        if dot_a >= dot_b:
            inner, notch, spike = 'a', mitre_a, mitre_b
        else:
            inner, notch, spike = 'b', mitre_b, mitre_a
        outer = 'b' if inner == 'a' else 'a'
        zone = hw * math.tan(turn / 2.0) + pin_spacing_mm * 0.5
        info.append({'x': float(pt[0]), 'y': float(pt[1]),
                     'inner': inner, 'outer': outer,
                     'notch': notch, 'spike': spike, 'zone': zone})
    return info


def _snap_nearest_pin(pins, side, near_x, near_y, target_x, target_y):
    """Move the same-side pin closest to (near_x, near_y) onto (target_x,
    target_y) and mark it a corner pin.  Keeps pin counts unchanged — it
    repositions an existing pin rather than adding or removing one."""
    cand = [p for p in pins if p['side'] == side]
    if not cand:
        return
    near = min(cand, key=lambda p: (p['x'] - near_x) ** 2 + (p['y'] - near_y) ** 2)
    near['x'], near['y'] = target_x, target_y
    near['corner'] = True


def _compute_offset_corner(wx, wy, d_in, d_out, hw, positive):
    """
    Compute the ideal mitre corner position for an offset line at a cusp.

    For offset distance +hw (positive=True, left_edge / side 'a') the normal
    direction is n = (-dy, dx) — Shapely's mathematical left convention applied
    to screen coordinates where positive offset → visual right for rightward
    travel (Y increases downward).

    For negative offset (positive=False, right_edge / side 'b') the normal is
    n = (+dy, -dx).

    The mitre tip is found by intersecting the two offset lines: one offset from
    the incoming segment, one from the outgoing segment.
    """
    if positive:
        nx_in, ny_in   = -d_in[1],  d_in[0]
        nx_out, ny_out = -d_out[1], d_out[0]
    else:
        nx_in, ny_in   =  d_in[1], -d_in[0]
        nx_out, ny_out =  d_out[1], -d_out[0]

    # Solve: hw*n_in + t*d_in = hw*n_out + s*d_out  (intersect the two lines)
    # det = -cross(d_in, d_out)
    det = -(d_in[0] * d_out[1] - d_in[1] * d_out[0])
    if abs(det) < 1e-9:
        return (wx + hw * nx_out, wy + hw * ny_out)

    bx = hw * (nx_out - nx_in)
    by = hw * (ny_out - ny_in)
    t  = (-bx * d_out[1] + by * d_out[0]) / det

    return (wx + hw * nx_in + t * d_in[0],
            wy + hw * ny_in + t * d_in[1])


def _nearest_on_polyline(points, target):
    """Nearest point on a polyline (including segment interiors) to target."""
    if not points:
        return target
    if len(points) == 1:
        return points[0]
    tx, ty = target
    best_d2 = float('inf')
    best = points[0]
    for i in range(len(points) - 1):
        ax, ay = points[i]
        bx, by = points[i + 1]
        dx, dy = bx - ax, by - ay
        seg_sq = dx * dx + dy * dy
        if seg_sq < 1e-12:
            px, py = ax, ay
        else:
            t = max(0.0, min(1.0, ((tx - ax) * dx + (ty - ay) * dy) / seg_sq))
            px = ax + t * dx
            py = ay + t * dy
        d2 = (tx - px) ** 2 + (ty - py) ** 2
        if d2 < best_d2:
            best_d2 = d2
            best = (px, py)
    return best


def _insert_if_not_covered(pins, x, y, side, min_dist, arc_pos=None):
    """Add a pin at (x, y) if no same-side pin is already within min_dist."""
    for p in pins:
        if p['side'] == side and math.hypot(p['x'] - x, p['y'] - y) < min_dist:
            return
    pin = {'x': x, 'y': y, 'side': side, 'corner': False}
    if arc_pos is not None:
        pin['arc'] = arc_pos
    pins.append(pin)
