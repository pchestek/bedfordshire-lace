# Known Issues

Logged defects not yet scheduled. Each entry: symptom, root cause, repro, and a
sketch of the fix. Status: 🔴 open · 🟡 in progress · ✅ fixed.

---

## 1. 🔴 Stray pinholes inside a closed trail at a sharp near-doubling cusp

**Symptom.** On a *closed*, constant-width trail with a sharp cusp where the trail
nearly doubles back on itself (a "beak"/spike), extra pinholes appear *inside* the
trail band instead of on its edges.

**Repro.** `Trail-extra-pricks.blace` — a closed 7-pair trail with two adjacent
cusps (waypoints 4 & 5) forming a right-hand spike.

**Root cause.** Pins are placed by offsetting the centreline a *fixed* half-width
(here 3.81 mm for 7 pairs) to each side. Where the band pinches **narrower than
the offset** — as it does at the beak, because the trail's own two sides come
close together — the inner-side pins get pushed *past the pinch, across the
centreline, into the interior*. Cusp-forcing then also drops corner pins at the
mitre, which land oddly. Same family as figure-8 self-approach: offset-from-
centreline breaks down where a wide trail's two sides converge.

**Not a regression.** Independent of the Step 1 variable-width work — pins are
byte-identical with and without it (this is the closed, constant-width path, which
Step 1 does not touch). The bug predates Step 1.

**Fix sketch.** Teach the closed-trail pin path to detect the pinch and **clamp
the per-row offset to the local band half-width** (distance from centreline to the
*nearest* opposite-side edge), or collapse pins in the pinch zone the way the
cusp-notch logic already does at a smaller scale. Self-contained; lives in
`app/geometry/pinholes.py` (row-walk offset) + cusp handling.

**Priority.** Deferred (2026-07-16) — logged during Step 1 testing. Revisit only
if sharp near-doubling cusps on wide closed trails turn up in real patterns.

---

## 2. 🟡 Closed trails cannot change width (free/width events ignored)

> **Update 2026-11-29 — fixed when the loop has a Start Point.** A closed loop
> with the pattern's Start Point on it now narrows/widens: it is worked from the
> start down BOTH sides at once, the halves meeting half-way round
> (`Trail._closed_width_fn` / `_compute_closed_variable`).  Pins stay at the
> same places along the loop.  A loop WITHOUT a Start Point still draws at
> constant width (it has no beginning to count pairs from) — by design.
> Original notes below.

**Symptom.** Adding a `+N` / `−N` width event to a *closed* trail (or attaching a
connector that should narrow it) records the event and shows the `±N` label, but
the trail does **not** narrow or widen — nothing changes geometrically. Reported
during Step 1 testing: a closed "fish" loop with plaits + a leaf tally attached
showed the `−2` label but kept full width.

**Repro.** Draw any closed trail (click back on the first waypoint to close it),
then use the Pair Flow tool to cut pairs at a pin. The `−2` label appears; width
is unchanged.

**Root cause.** `compute_geometry` sends closed trails down `_compute_closed_edges`
(a Shapely `buffer()` of the ring), which takes a single scalar `half_width` and
**ignores `free_events` entirely** — by design so far:

```python
if self.closed:
    # Variable width inside a closed-loop trail is not handled yet —
    # ignore free events for closed trails for now (Phase A scope).
    self._compute_closed_edges(dense, half_width)
```

The whole variable-width machinery (`_width_segments`, piecewise `offset_polyline`,
the row-walk half-width function fixed in Step 1) is built for the **open**-trail
path only. Closed trails never reach it.

**Scope note.** This is **larger than Phase C Step 2 (auto-narrow)**, which builds
on the open-trail variable-width path. Making a *closed* loop narrow needs a
variable-width buffer/offset for a ring (the offset distance varies around the
loop, and the two edges are the ring's outer/inner rather than left/right
offsets), plus a matching pin path. Until this lands, **no looped shape can
narrow**, regardless of Step 2.

**Fix sketch.** Give closed trails a piecewise-width edge builder analogous to
`_compute_variable_width_edges` but for a ring (variable-radius buffer, or
per-arc offset of the closed centreline reconnected into two closed edges), then
route pins through the Step 1 row-walk with `half_width_fn`. Non-trivial; schedule
explicitly when looped variable-width patterns are needed.

**Priority.** Deferred (2026-07-16) — logged during Step 1 testing.
