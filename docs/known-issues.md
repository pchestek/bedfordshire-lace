# Known Issues

Logged defects not yet scheduled. Each entry: symptom, root cause, repro, and a
sketch of the fix. Status: 🔴 open · 🟡 in progress · ✅ fixed.

---

## 1. 🔴 Stray pinholes inside a closed trail at a sharp near-doubling cusp

> **Update 2026-12-30.** The new sharp-corner re-spacing (`_rebalance_corner`)
> cut the worst pin reuse in `Trail-extra-pricks.blace` from 10 to 5, but the
> beak itself (pins pushed into the interior) is unchanged — still open.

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

---

## 3. 🔴 `+N` label drifts off its pin near a corner (cosmetic)

**Symptom.** Add pairs with Pair Flow at a pin near (or at) a sharp corner: as
the trail widens, the corner pin moves, but the trail's `+N` label stays where
the pairs were first added — up to ~1 mm off the pin after a few presses.  The
count and the width are right; the focus ring does follow the pin.

**Root cause.** A free event is found and placed by its stored (x, y).  Moving
it onto the moved pin (tried 2026-12-30) changes its nearest-centreline arc,
which can move it in/out of the corner span (`Trail._corner_spans`) — the
corner then re-lays out again and the event creeps away.  So the event's
stored position (the "anchor", `PairFlowTool._focus`) is deliberately left
alone and only the ring moves (`_follow_focused_pin`).

**Fix sketch.** Draw the label at the pin nearest the event (same side) rather
than at the event's stored point — display only, so the layout is unaffected.
Or classify corner events by pin identity rather than by raw arc.

## 4. ✅ Thread layer ignores pairs added/cut on a trail

> **Fixed 2026-12-31.** `trace_pattern_full` now follows each trail's
> passives along the trail in working order (`_Lane`, one per half of a loop
> with a Start Point): connectors leaving take the passives at their edge,
> pairs arriving join at their edge, `+` adds fresh pairs to the middle, `−`
> throws out pairs from the **middle** of the passives (the user's lace rule)
> and records a `TieOff`, drawn as a ✕ in the pair's colour on the thread
> layer (prints with it).  Pins where as many pairs arrive as leave are
> pass-throughs, outside the lane.  A manual event within 2.5 mm of a
> connector's pin counts AFTER it (`trail._event_at_junction`) — the stored
> point drifts from the moved pin, see #3.  Original notes below.

**Symptom.** A `+N` / `−N` event on a trail changes its width correctly, but
the thread layer (`W`) doesn't add or remove a pair there — no new coloured
thread appears.  (Pairs added where a tally/plait STARTS do get traced: the
connector gets fresh pairs.)

**Root cause.** `thread_tracer.py` never reads `trail.free_events`; each
trail's passive pool is just its starting pairs (`pools[...]`), and connectors
take from it in topological, not along-the-trail, order.

**Fix sketch.** When tracing a trail, push fresh ids into its pool at add
events and drop ids at cut events, ordered by arc (per half for a loop with a
Start Point — see `_split_loop_worker`).  Mentioned to the user 2026-12-30;
they haven't asked for it yet.


## 5. ✅ Pairs duplicated where tallies/plaits meet away from a trail

> **Fixed 2026-12-31** with the lacemaker's rule: the pairs CROSS and keep to
> their kind — a tally's pairs go on to the next tally, a plait's to the next
> plait; leftovers are shared in order (`share_out` / `settle_at` in
> `thread_tracer.py`, also used at trail pins).  Original notes below.

**Symptom.** Where two connectors arrive and two leave at one point that is
not on a trail (e.g. the centre chain of `leaf_tally_bookmark_2.blace`),
both leaving connectors get the SAME two pair colours, and the other
arriving pairs vanish from the thread layer.

**Root cause.** `trace_conn`'s no-trail branch gives every leaver
`(all arriving ids + fresh)[:2]` instead of sharing the arrivals out.
Predates the 2026-12-31 tracer rework (old and new output identical).

**Fix sketch.** Share the arrivals out as `settle_passthrough` does, but
decide WHICH arriving pairs go to which leaver — needs the lacemaker's rule
(e.g. pairs keep to their own side).  Also a loop's running pair-count label
counted from waypoint 0 round the whole loop; fixed 2026-12-31 to count per
half from the Start Point (`Trail.pair_count_points`).

## 6. ✅ Scaling / moving broke the Start Point and left tally ends between pins

> **Fixed 2026-12-31.** Trails keep their width (pairs) and pin spacing
> (thread) when scaled — only the shape scales — but tally/plait ends were
> scaled with the shape, landing up to ~2 mm off their pins, and the Start
> Point / merge-split markers (document points, not elements) stayed put, so
> a scaled or moved loop lost its Start Point and stopped narrowing.  Now the
> resize/rotate handles and Rotate-by-angle put each selected end back on the
> nearest pin of the same edge (`canvas.end_pin_attachments` /
> `resnap_end_pins`; ends that shared a pin stay together, others stay
> apart), and move / nudge / scale / rotate carry the Start Point (back onto
> a pin of its loop, same fraction round) and markers with their trails
> (`doc_point_anchors` / `reanchor_doc_points`).  These edits are one
> whole-document undo step (`capture_document` now includes the Start Point
> and markers).
>
> **Still true:** shrinking a lot can bring two pieces onto neighbouring pins
> (2.4 mm apart); ends within 3 mm count as one joining point (`_CONN_SNAP_MM`),
> so their width changes merge.  Tallies keep their proportions (user's call):
> width follows length, even when only one direction is scaled.
