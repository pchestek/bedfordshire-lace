"""Plait-crossing detection for windmills (Phase D / Arc 4).

A *windmill* is the point where plaits cross (Underwood Lesson 1, Fig 1d): two
plaits crossing = 4 pairs = a windmill; three through one point = 6 pairs = a
six-pair crossing.  A pricking marks it with one centre support pin.

We detect crossings from the drawn plait geometry (each plait is a straight
segment start→end), matching the app's "figures first, plaits filled in later"
flow: draw plaits between the figures and, where they cross, a pin appears.
Only *interior* crossings count — plaits that merely share an endpoint (an
end-to-end lattice node) are not body-crossings.  Nearby crossings are clustered
so three plaits through one point become a single (six-pair) node.
"""
import math
from app.thread_settings import pin_spacing_mm, pair_width_mm, plait_half_width_mm


def _cluster_mm():
    return pin_spacing_mm() * 0.5   # merge crossings closer than this into one node
_END_EPS    = 0.08                   # exclude intersections this close (in t/u) to an endpoint


def _seg_intersect(p1, p2, p3, p4):
    """Interior intersection point of segments p1p2 and p3p4, else None.

    Excludes intersections within _END_EPS (parametric) of any endpoint, so a
    shared endpoint doesn't read as a body-crossing."""
    x1, y1 = p1; x2, y2 = p2
    x3, y3 = p3; x4, y4 = p4
    den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(den) < 1e-9:
        return None                          # parallel / degenerate
    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
    u = ((x1 - x3) * (y1 - y2) - (y1 - y3) * (x1 - x2)) / den
    if _END_EPS < t < 1 - _END_EPS and _END_EPS < u < 1 - _END_EPS:
        return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))
    return None


def find_plait_crossings(plaits):
    """Return windmill nodes from crossing plait bodies.

    `plaits` — list of Plait objects (each with `.start`, `.end`).
    Returns list of dicts: {'P': (x, y), 'n_plaits': int, 'plaits': [Plait, …]}.
    n_plaits 2 → windmill (4 pairs); 3 → six-pair; etc.
    """
    hits = []
    n = len(plaits)
    for i in range(n):
        for j in range(i + 1, n):
            P = _seg_intersect(plaits[i].start, plaits[i].end,
                               plaits[j].start, plaits[j].end)
            if P is not None:
                hits.append((P, plaits[i], plaits[j]))

    # Cluster nearby crossing points into single nodes (three plaits through one
    # point produce three pairwise hits that should collapse to one six-pair).
    nodes = []   # each: {'pts': [P, …], 'plaits': set(Plait)}
    for P, pa, pb in hits:
        placed = False
        for node in nodes:
            cx = sum(p[0] for p in node['pts']) / len(node['pts'])
            cy = sum(p[1] for p in node['pts']) / len(node['pts'])
            if math.hypot(P[0] - cx, P[1] - cy) <= _cluster_mm():
                node['pts'].append(P)
                node['plaits'].update((pa, pb))
                placed = True
                break
        if not placed:
            nodes.append({'pts': [P], 'plaits': {pa, pb}})

    out = []
    for node in nodes:
        cx = sum(p[0] for p in node['pts']) / len(node['pts'])
        cy = sum(p[1] for p in node['pts']) / len(node['pts'])
        out.append({'P': (cx, cy),
                    'n_plaits': len(node['plaits']),
                    'plaits': list(node['plaits'])})
    return out
