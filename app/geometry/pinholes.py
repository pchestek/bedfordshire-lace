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

    _fill_edge_gaps(pins, worker, left_edge, right_edge, pin_spacing_mm, closed)

    for hit, npd in notch_pins.items():
        worker = _rebalance_corner(pins, worker, npd, cinfo[hit]['spike'],
                                   left_edge, right_edge, pin_spacing_mm, closed)

    worker_order = [(p['x'], p['y']) for p in worker]
    return pins, worker_order


_GAP_FACTOR = 1.4     # a same-edge gap wider than this × spacing gets filled


def _polyline_cum(poly):
    import numpy as np
    P = np.asarray(poly, dtype=float)
    seg = np.hypot(np.diff(P[:, 0]), np.diff(P[:, 1]))
    return np.concatenate(([0.0], np.cumsum(seg)))


def _project_arc(poly, cum, pt):
    """Arc position along `poly` of the point nearest `pt`, and its distance
    (vectorised over all segments)."""
    import numpy as np
    P = np.asarray(poly, dtype=float)
    A, D = P[:-1], P[1:] - P[:-1]
    L2 = (D * D).sum(axis=1)
    W = np.asarray(pt, dtype=float) - A
    t = np.where(L2 > 1e-12, (W * D).sum(axis=1) / np.where(L2 > 1e-12, L2, 1.0), 0.0)
    t = np.clip(t, 0.0, 1.0)
    C = A + D * t[:, None]
    d = np.hypot(C[:, 0] - pt[0], C[:, 1] - pt[1])
    i = int(np.argmin(d))
    return float(cum[i] + t[i] * (cum[i + 1] - cum[i])), float(d[i])


def _point_at_arc(poly, cum, a):
    a = max(0.0, min(cum[-1], a))
    for i in range(len(poly) - 1):
        if cum[i + 1] >= a:
            seg = (cum[i + 1] - cum[i]) or 1.0
            t = (a - cum[i]) / seg
            return (poly[i][0] + t * (poly[i+1][0] - poly[i][0]),
                    poly[i][1] + t * (poly[i+1][1] - poly[i][1]))
    return tuple(poly[-1])


def _fill_edge_gaps(pins, worker, left_edge, right_edge, spacing, closed):
    """Add pins where an edge has a gap much wider than the pin spacing.

    Rows are spaced along the CENTRELINE, so around a sharp corner the outside
    edge (which travels further) spreads its pins apart, and the inside edge
    loses the rows folded into its corner pin.  Each such gap gets evenly
    spaced extra pins ALONG THE EDGE.  The worker visits each one and turns on
    the opposite pin it was already using there — the usual way of working
    round a corner.  Existing pins never move (attached ends stay put)."""
    polys = []
    for poly in (left_edge, right_edge):
        pts = [(float(x), float(y)) for x, y in poly]
        if len(pts) >= 2:
            polys.append((pts, _polyline_cum(pts)))
    if not polys:
        return
    for side in ('a', 'b'):
        seq = sorted([p for p in pins if p['side'] == side], key=lambda p: p['arc'])
        if len(seq) < 2:
            continue
        pairs = list(zip(seq, seq[1:]))
        if closed:
            pairs.append((seq[-1], seq[0]))
        for p, q in pairs:
            gap = math.hypot(q['x'] - p['x'], q['y'] - p['y'])
            if gap <= _GAP_FACTOR * spacing:
                continue
            # The edge both pins lie on (edge names can be swapped on loops).
            best = None
            for pts, cum in polys:
                ap, dp = _project_arc(pts, cum, (p['x'], p['y']))
                aq, dq = _project_arc(pts, cum, (q['x'], q['y']))
                if best is None or dp + dq < best[0]:
                    best = (dp + dq, pts, cum, ap, aq)
            off, pts, cum, ap, aq = best
            if off > 0.2 * spacing:
                continue                       # pins not on a drawn edge: leave
            total = cum[-1]
            fwd = aq - ap
            if closed:
                fwd %= total
                if fwd > total / 2.0:
                    fwd -= total               # go the short way round
            L = abs(fwd)
            n_new = int(round(L / spacing)) - 1
            if n_new < 1 or L > 4.0 * spacing + gap:
                continue
            new_pins = []
            for k in range(1, n_new + 1):
                a = ap + fwd * k / (n_new + 1)
                if closed:
                    a %= total
                x, y = _point_at_arc(pts, cum, a)
                new_pins.append({'x': x, 'y': y, 'side': side, 'corner': False,
                                 'arc': p['arc'] + (q['arc'] - p['arc']) * k / (n_new + 1),
                                 'filled': True})
            pins.extend(new_pins)
            # Worker: p, X, q  →  p, X, new1, X, new2, X, q
            jq = next((i for i, w in enumerate(worker) if w is q), None)
            jp = None
            if jq is not None:
                jp = max((i for i in range(jq) if worker[i] is p), default=None)
            if jp is None:
                continue
            between = worker[jp + 1:jq]
            pivot = between[-1] if between else None
            ins = []
            for np_ in new_pins:
                ins.append(np_)
                if pivot is not None:
                    ins.append(pivot)
            worker[jq:jq] = ins


_CORNER_MAX_EXTRA = 6     # most extra inner pins tried on one side of a corner
_CORNER_SEARCH = 14       # how far (worker steps) to look for a clean row
_CORNER_REACH = 2.0       # window reaches at least this × spacing from P


def _rebalance_corner(pins, worker, P, spike, left_edge, right_edge, spacing,
                      closed):
    """Re-space the pins round one sharp corner so no pin is used more than twice.

    The row-walk folds every inner-side row near a cusp onto the single notch
    pin P, so the worker fans from P to pin after pin on the outside — P used
    4–5 times.  Real lace turns a sharp corner using the inner pin only TWICE
    (either side of the outer apex pin); the rest of the turn is taken up by
    spacing the inner pins a little closer and the outer pins a little wider.

    Window: from the last clean inner row before the corner (A) to the first
    clean inner row after it (B) — "clean" = a pin used once, not a gap-fill
    pin, whose neighbouring outer pin is likewise clean.  Inside the window
    every pin except P and the outer apex is removed, and each half of the turn
    is rebuilt: with n extra inner pins between A and P, there are n + 1 outer
    pins between the outer anchor and the apex.  n is chosen per half so both
    edges' spacing stays as close to normal as possible.  P and the apex (where
    plaits and tallies attach) never move.  Returns the new worker list."""
    n = len(worker)
    visits = [i for i, w in enumerate(worker) if w is P]
    if len(visits) <= 2 or n < 8:
        return worker
    inner = P['side']
    outer = 'b' if inner == 'a' else 'a'

    # Closed loop: the corner may straddle the list's wrap — rotate so its
    # visits sit together in the middle, and rotate back afterwards.
    shift = 0
    if closed:
        gaps = [((visits[(k + 1) % len(visits)] - visits[k]) % n, k)
                for k in range(len(visits))]
        _, k = max(gaps)
        first = visits[(k + 1) % len(visits)]
        shift = (first - n // 3) % n
        worker = worker[shift:] + worker[:shift]
        visits = [i for i, w in enumerate(worker) if w is P]
    f, l = visits[0], visits[-1]

    counts = {}
    for w in worker:
        counts[id(w)] = counts.get(id(w), 0) + 1

    def clean(w, side):
        return (w is not P and w.get('side') == side and not w.get('filled')
                and not w.get('corner') and not w.get('corner_fill')
                and counts[id(w)] == 1)

    def unrotate(ws):
        if not shift:
            return ws
        k = (n - shift) % n            # original index 0, if it survived
        orig0 = (worker[k] if k < len(worker) else None)
        j = next((i for i, w in enumerate(ws) if w is orig0), None)
        return ws if j is None else ws[j:] + ws[:j]

    def bound(indices, mate):
        """Window end: walking out from the corner, the clean inner rows met
        before reaching another corner's pins; prefer one at least
        _CORNER_REACH spacings from P (room to spread the turn), else one
        spacing, else the nearest."""
        cands = []
        for i in indices:
            if not (0 <= mate(i) < len(worker)):
                break
            w = worker[i]
            if w is not P and (w.get('corner') or w.get('corner_fill')):
                break                  # a neighbouring corner: stop here
            m = worker[mate(i)]
            # The outer anchor never moves, so it may belong to a neighbouring
            # corner (its apex or re-spaced pins) — it just mustn't be reused.
            if clean(w, inner) and m is not P and m.get('side') == outer \
                    and not m.get('filled') and counts[id(m)] == 1:
                cands.append(i)
        for factor in (_CORNER_REACH, 1.0):
            for i in cands:
                w = worker[i]
                if math.hypot(w['x'] - P['x'], w['y'] - P['y']) >= factor * spacing:
                    return i
        return cands[0] if cands else None

    A = bound(range(f - 1, max(0, f - _CORNER_SEARCH) - 1, -1), lambda i: i - 1)
    B = bound(range(l + 1, min(len(worker), l + _CORNER_SEARCH)), lambda i: i + 1)
    if A is None or B is None:
        return unrotate(worker)

    inside = worker[A + 1:B]
    outs = [w for w in inside if w.get('side') == outer]
    if not outs:
        return unrotate(worker)
    apex = min(outs, key=lambda w: (w['x'] - spike[0]) ** 2 + (w['y'] - spike[1]) ** 2)
    # Never rebuild across another corner (its notch, apex or re-spaced pins).
    if any((w.get('corner') or w.get('corner_fill'))
           and w is not P and w is not apex for w in inside):
        return unrotate(worker)
    # Don't remove a pin the worker also uses outside the window.
    window_ids = {id(w) for w in inside}
    elsewhere = {id(w) for w in worker[:A + 1] + worker[B:]}
    if window_ids & elsewhere - {id(P)}:
        return unrotate(worker)

    polys = []
    for poly in (left_edge, right_edge):
        pts = [(float(x), float(y)) for x, y in poly]
        if len(pts) >= 2:
            polys.append((pts, _polyline_cum(pts)))
    if not polys:
        return unrotate(worker)

    def edge_path(p, q):
        """(points-at(t) fn, length) along the drawn edge holding p and q."""
        best = None
        for pts, cum in polys:
            ap, dp = _project_arc(pts, cum, (p['x'], p['y']))
            aq, dq = _project_arc(pts, cum, (q['x'], q['y']))
            if best is None or dp + dq < best[0]:
                best = (dp + dq, pts, cum, ap, aq)
        off, pts, cum, ap, aq = best
        if off > 0.3 * spacing:
            return None
        total = cum[-1]
        fwd = aq - ap
        if closed:
            fwd %= total
            if fwd > total / 2.0:
                fwd -= total
        def at(t):
            a = ap + fwd * t
            if closed:
                a %= total
            return _point_at_arc(pts, cum, a)
        return at, abs(fwd)

    def pick_n(L_in, L_out):
        best = None
        for k in range(_CORNER_MAX_EXTRA + 1):
            si, so = L_in / (k + 1), L_out / (k + 2)
            if si <= 0 or so <= 0:
                break
            cost = math.log(si / spacing) ** 2 + math.log(so / spacing) ** 2
            if best is None or cost < best[0]:
                best = (cost, k)
        return best[1] if best else 0

    def new_pin(at, t, side, arc0, arc1):
        x, y = at(t)
        return {'x': x, 'y': y, 'side': side, 'corner': False,
                'corner_fill': True, 'arc': arc0 + (arc1 - arc0) * t}

    A_pin, Oa, B_pin, Ob = worker[A], worker[A - 1], worker[B], worker[B + 1]
    paths = (edge_path(A_pin, P), edge_path(Oa, apex),
             edge_path(P, B_pin), edge_path(apex, Ob))
    if any(p is None for p in paths):
        return unrotate(worker)
    (in1, Li1), (out1, Lo1), (in2, Li2), (out2, Lo2) = paths
    n1, n2 = pick_n(Li1, Lo1), pick_n(Li2, Lo2)

    # Before the apex: A, O1, J1, …, On1, Jn1, On1+1, P, apex
    J1 = [new_pin(in1, (k + 1) / (n1 + 1), inner, A_pin['arc'], P['arc'])
          for k in range(n1)]
    O1 = [new_pin(out1, (k + 1) / (n1 + 2), outer, Oa['arc'], apex['arc'])
          for k in range(n1 + 1)]
    # After the apex: apex, P, O'1, J'1, …, J'n2, O'n2+1, B
    J2 = [new_pin(in2, (k + 1) / (n2 + 1), inner, P['arc'], B_pin['arc'])
          for k in range(n2)]
    O2 = [new_pin(out2, (k + 1) / (n2 + 2), outer, apex['arc'], Ob['arc'])
          for k in range(n2 + 1)]

    seq = []
    for k in range(n1 + 1):
        seq.append(O1[k])
        if k < n1:
            seq.append(J1[k])
    seq += [P, apex, P]
    for k in range(n2 + 1):
        seq.append(O2[k])
        if k < n2:
            seq.append(J2[k])

    gone = {id(w) for w in inside} - {id(P), id(apex)}
    pins[:] = [p for p in pins if id(p) not in gone]
    pins.extend(J1 + O1 + J2 + O2)
    return unrotate(worker[:A + 1] + seq + worker[B:])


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
        hw_in = hw
        if half_width_fn:
            # Variable width: each corner pin uses ITS edge's own width (the
            # average would float it between the edges), taken just before and
            # just after the corner — if the width changes AT the corner (pairs
            # leave/join at the corner pin) the pin is where the old-width and
            # new-width edges meet.
            wx_, wy_ = float(pt[0]), float(pt[1])
            eps = 0.25 * pin_spacing_mm
            bx_, by_ = wx_ - d_in[0] * eps, wy_ - d_in[1] * eps
            ax_, ay_ = wx_ + d_out[0] * eps, wy_ + d_out[1] * eps
            in1, in2 = half_width_fn(bx_, by_, inner), half_width_fn(ax_, ay_, inner)
            out1, out2 = half_width_fn(bx_, by_, outer), half_width_fn(ax_, ay_, outer)
            hw_in = max(in1, in2)
            notch = _compute_offset_corner(wx_, wy_, d_in, d_out, in1,
                                           positive=(inner == 'a'), hw_out=in2)
            spike = _compute_offset_corner(wx_, wy_, d_in, d_out, out1,
                                           positive=(outer == 'a'), hw_out=out2)
        # The fold zone must cover the WIDEST the edge gets near the corner
        # (a width step can sit just past it), or a wide-edge row just outside
        # the narrow zone would land in the fold, off the drawn edge.
        zone_hw = max(hw_in, hw, half_width) if half_width_fn else hw_in
        zone = max(zone_hw, 0.0) * math.tan(turn / 2.0) + pin_spacing_mm * 0.5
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


def _compute_offset_corner(wx, wy, d_in, d_out, hw, positive, hw_out=None):
    """
    Compute the ideal mitre corner position for an offset line at a cusp.

    For offset distance +hw (positive=True, left_edge / side 'a') the normal
    direction is n = (-dy, dx) — Shapely's mathematical left convention applied
    to screen coordinates where positive offset → visual right for rightward
    travel (Y increases downward).

    For negative offset (positive=False, right_edge / side 'b') the normal is
    n = (+dy, -dx).

    The mitre tip is found by intersecting the two offset lines: one offset from
    the incoming segment, one from the outgoing segment.  `hw_out` (optional)
    offsets the outgoing line by a different distance — a corner where the
    trail's width changes (pairs leave/join at the corner pin).
    """
    h1 = hw
    h2 = hw if hw_out is None else hw_out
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
        return (wx + h2 * nx_out, wy + h2 * ny_out)

    bx = h2 * nx_out - h1 * nx_in
    by = h2 * ny_out - h1 * ny_in
    t  = (-bx * d_out[1] + by * d_out[0]) / det

    return (wx + h1 * nx_in + t * d_in[0],
            wy + h1 * ny_in + t * d_in[1])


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
