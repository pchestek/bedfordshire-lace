# Phase C — Junction Model (design)

Status: design agreed 2026-06-19, not yet implemented.
Builds on the Phase B thread layer (committed `8ea109a`).

## Decisions locked (2026-06-19)

1. **Trails never auto-junction with each other** — even when two trail ends
   touch. Trail continuity is explicit only: Join (end-to-end) or the future
   true Merge (parallel). Trails are independent under proximity.
2. **Connectors can attach anywhere along a trail's edge.** This already works in
   the *drawing* tools (a plait/tally tip snaps to any pinhole, including
   mid-edge). What's missing is only in the **thread-layer tracer**: Phase B sees
   connections between element ENDPOINTS only, so a mid-edge attachment is drawn
   fine but not recognised for pair flow. Phase C must teach the tracer to treat
   any trail pin as an attachment port. (Not a new capability — a tracer gap.)
3. **Connector pair-draw default = the two *nearest* pairs** at the attachment
   point (overridable per junction).
4. **True merge = one wider trail** (model (a)): merging two parallel trails
   produces a single trail whose pair count is the sum (worker accounting per
   the width formula), symmetric with how Join produces one longer trail.
   **CORRECTED 2026-07-20 (see §11 UPDATE):** the user's merges are NOT
   side-by-side parallel trails collapsing into one — a merge is a **Y-junction**
   where two trails arrive at a point from different directions and continue as
   a separate, wider trail C the user also draws. A, B, C stay three distinct
   trails linked by an explicit marker; nothing is averaged or replaced. Pair
   count C = A+B still holds (worker accounting unchanged).
5. **Build order**: junction model + count-flagging first (delivers the
   `pair-counts.blace` ask), then true merge/split, then crossings.

---

## 1. The problem today

The Phase B tracer connects elements with a **one-to-one** map
(`conn[endpoint] = endpoint`) built by pairwise proximity, and only between
element **endpoints**. It cannot represent (a) three+ ports meeting at a point
or (b) a connector attached partway along a trail. It also reconciles pair-count
mismatches **silently** (truncate/pad). Phase C replaces this with a real
**junction node** that routes pairs explicitly and validates counts.

## 2. Core concepts

**Port** = a place an element can hand pairs off: `(element, location)` where
`location` is
- a trail **pin** anywhere along its edge (generalised from endpoints — decision 2), or
- a connector endpoint (`plait.start/end`, `tally.pin1/pin2`, bud spoke ends).

Each port has a **role** from its ▶ direction marker:
- `state == 'exit'` → **inflow** to the junction (pairs leave the element → arrive at the junction)
- `state == 'entry'` → **outflow** from the junction (pairs leave the junction → enter the element)

(Mid-trail attachment pins are not endpoints, so they have no entry/exit marker
of their own — their role is inferred from the *connector* they meet and the
direction of pair transfer; see §7.)

**Junction** = a node clustering all ports whose positions coincide (within
`_CONN_SNAP_MM` = 3 mm). Holds:
- `ports`: list of `(element, location, role)`
- `kind`: classified from topology (§5), user-overridable
- `routing_override`: optional explicit inflow-pair → outflow-port assignment
- `position`: the shared point (used for the warning badge)

A one-port junction is a **free end**: a free *entry* (outflow, no inflow) seeds
fresh pair IDs; a free *exit* (inflow, no outflow) is where pairs leave the
pattern.

## 3. How junctions form

Replace the pairwise `conn` loop with **clustering** (union-find over all ports
within snap distance). Candidate ports:
- every connector endpoint (plait/tally/bud)
- every trail **pin** (so a connector endpoint can land mid-edge)
- NOT trail-to-trail end proximity (decision 1)

| meeting | auto-junction? |
|---|---|
| connector ↔ trail pin (end or mid-edge) | yes |
| connector ↔ connector | yes (e.g. plaits into a tally) |
| trail ↔ trail (ends touching) | **no** (Join/Merge only) |
| trail ✕ trail centreline crossing | geometric crossing junction (Phase C, last) |

## 4. Trace algorithm (replaces the Phase B BFS)

1. Build junctions (cluster ports).
2. Seed fresh pair IDs at every **free entry**.
3. **Topological resolution**: a junction is *ready* when all its inflow
   elements have been fully traced (their output pair IDs known). Process ready
   junctions; each routes its inflow pairs to its outflow elements, which then
   trace, readying downstream junctions. Deque ordering + closed-loop fallback
   as in Phase B.
4. Element tracing is **unchanged** (`_trace_trail` → `worker_order`;
   `_trace_two_pair` → two pair paths). Elements just receive their incoming
   pair IDs from the junction router instead of a 1-to-1 hop.

## 5. The junction router

A junction takes the **ordered inflow pairs** (concatenated across inflow ports)
and produces, per **outflow port**, an ordered list of pair IDs. Chosen by `kind`:

| kind | topology | default routing |
|---|---|---|
| **pass-through** | 1 inflow, 1 outflow | identity |
| **connector attach** | a fixed-count element is an outflow | it claims its required count using the **two nearest pairs** (decision 3); the rest continue to other outflows |
| **merge** *(explicit)* | N inflow trails → 1 outflow trail | concatenate; one worker stays, others become passives (width adds — decision 4) |
| **split** *(explicit)* | 1 inflow trail → N outflow trails | partition; each outflow promotes a passive to worker |
| **crossing** | 2 trails cross | 2+2 interleave at the 4-pin diamond (Underwood Fig 6e/6f) |

Each kind is a small pure function `route(inflow_pairs, outflow_ports) →
{port: [pair_ids]}`. A per-junction **override** (`routing_override`) can replace
the default — e.g. pick which pairs a plait takes, or which worker survives a
merge. Overrides persist in the `.blace` schema.

## 6. Count validation (first deliverable)

After routing, for every outflow into a **fixed-count** element
(plait 2, tally 2, bud, spider) check `len(assigned) == required`, and check the
junction balances (inflow total vs outflow capacity). On violation:
- **badge** at the junction position (overlay item, like the direction markers)
- entry in a **warnings list** (dockable panel:
  "Junction at (x, y): 4 pairs in, tally needs 2").

Variable-count elements (trail, cloth figure) are **never** flagged for count
changes — adds/cuts are legitimate there.

`pair-counts.blace` → junction at the tally's pin1 has 2 plait inflows (4 pairs)
+ 1 tally outflow (needs 2) → flagged. **This is the milestone-1 acceptance test.**

## 7. Mid-trail attachment (decision 2 — a tracer gap, not a new feature)

Drawing a connector onto a mid-trail pin already works. The gap is that the
Phase B tracer only matches connector endpoints against trail *endpoints*, so it
misses these attachments and hands the connector fresh pairs. Phase C closes the
gap: a connector endpoint coincident with a trail pin `P` (end OR mid-edge) forms
a junction at `P`. Semantics:
- The trail runs through `P` carrying its pairs (1 worker + passives as columns
  across the width).
- The connector claims the **two nearest pairs** to `P`'s side — geometrically,
  the two columns closest to the attachment edge.
- Those pairs **transfer**: a plait attached at trail-A `P1` and trail-B `P2`
  takes 2 pairs out of A at `P1`, through the plait, into B at `P2`.

Interaction to resolve during build (sub-question, §11): a transfer changes the
trail's local pair count, which is exactly what the **free-event / variable-width**
machinery already models (a cut at `P1`, an add at `P2`). Likely a connector
attachment should *generate* an implicit cut/add on the trail so width stays
consistent — but we must decide whether a branch-and-return plait should visually
narrow the trail or not.

## 8. True merge / split

- **Merge** (model (a), decision 4): an explicit operation on two roughly-parallel
  trails → one wider trail, pair count = sum (worker accounting via
  `trail_width = (pairs-1)·pair_width`). Mirrors Join. The freed worker becomes a
  passive (+1 pair-width wider than the sum).
- **Split**: 1 trail → N trails; each new trail promotes a passive to worker
  (−1 worker per extra outgoing). Needs a persistent representation (the inverse
  of merge isn't just "one element"), TBD when we build it.

## 9. Crossings — M3 (last junction kind)

The 4-pin crossing already exists geometrically (Phase B `crossings.py` +
`elements/crossing.py`): real trail–trail crossings are detected, the `Crossing`
element places pins, and `_apply_pin_suppression` hides the trail pins inside the
overlap.  M3 turns it into a **crossing-kind junction** in the pair-flow layer.

**Book model (Underwood Lesson 6, Pattern 6 "Border with crossing trails",
p.38–40).** Two methods; model the first.
- **Fig 6a** — equal-width trails crossing at ~90°. FOUR pins: **a** (top),
  **b** (left), **c** (right), **d** (bottom).  Both workers come to the top
  joint pin **a** (twist, cloth stitch, twist, pin a, cloth stitch), then each
  works back through the passives of its own side to the side pins **b** & **c**;
  the same happens at the bottom apex **d**.  So the two workers meet/wrap at the
  **top (a) and bottom (d) apex pins**; **b/c are side turning pins**.  This
  MATCHES the app's existing 4-pin crossing — **no centre pin is needed**
  (resolved 2026-08-12 from p.38).
- **Fig 6b** — older, trails of different widths at different angles; a worker
  can become a passive.  More versatile but "may end up with too many or too few
  pairs".  DEFER (model Fig 6a first).
- **Pair continuity: A→A, B→B.**  Passives "all change place" is the lateral
  weave inside the block; the geometry carries each trail's pairs to its OWN
  outgoing arm, so each trail is topologically continuous through the X and its
  colours flow straight along it (no A↔B swap).  Conservation is per trail; no
  count constraint (unlike merge/split), so crossing validation is minimal.

**Concrete steps.**
1. **Crossing as a junction (analysis).** Tag each `Crossing` as a
   `crossing`-kind junction; identify its four arms (A in/out, B in/out) with the
   routing rule A-in→A-out, B-in→B-out.
2. **Fix `worker_order` through the crossing (the core bug + deferred Phase B
   gap).** `worker_order` is baked at pin-placement, BEFORE crossings exist, so
   it still lists the pins that later get suppressed — the tracer then routes the
   worker THROUGH the suppressed overlap.  Rebuild the crossing stretch of each
   trail's `worker_order` to route via the apex pins (top **a** / bottom **d**),
   with **b/c** as the side turns.  Likely a post-process in `recompute_crossings`
   (canvas knows both the crossing pins and the trails).
3. **Route colours through the crossing (thread layer).** With `worker_order`
   fixed, `trace_pattern` replays each trail continuously; verify in the `W` view
   that both trails keep their colours across the X and the worker zig-zag is
   clean (no line through the dead overlap).
4. **(Optional / stretch) 2+2 interleave rendering** — draw the passives visibly
   weaving through each other in the block.  Cosmetic (pins/worker are what the
   pricking needs); defer unless wanted.
5. **Test.** New `crossing-test.blace` (two trails crossing at an angle) +
   existing `corner-trace.blace` (has crossings; 4 warnings today).  Press `W`,
   confirm colours interleave and the worker wraps the apex pins; regression on
   all patterns.

Steps 1–3 are the deliverable (correct pins + colours); Step 4 is polish.  Effort
is smaller in surface area than M2 (no new drawing tool — crossings auto-detect),
but Step 2's worker routing is the fiddly part.

**DONE 2026-08-13 (Steps 1–3).** `canvas._reroute_workers_through_crossings`
(called at the end of `recompute_crossings`, after `_apply_pin_suppression`):
for each crossing and each of its two trails, it replaces the trail's suppressed
worker run with the crossing's **4 shared pins**, ordered by projection onto that
trail's travel direction.  Both trails visit all 4 pins but in DIFFERENT zig-zag
orders (verified: trail-a C→D→A→B, trail-b C→A→D→B for the 90° test) — the
interweave.  Result: no worker line through the dead overlap, each trail keeps
its colour continuously across the X.  Idempotent (keys off suppressed pins,
which the apex pins aren't) and stable across repeated `recompute_crossings` /
`_on_undo_redo`.  Test file `crossing-test.blace` (two 6-pair trails crossing at
~90°, gitignored/local).  No regression on the 8 patterns.  Step 4 (draw the
passives visibly weaving) deferred — cosmetic; pins + worker path are correct.
Note: the no-`worker_order` fallback path (figure-8 / multi-piece trails) already
skips suppressed pins but does not weave through the crossing pins — minor, rare,
left as-is.

### 9a. Plait crossings (windmill / six-pair) — DERIVE, don't dictate

**Distinct from §9's TRAIL crossings.**  A **plait crossing** is where 2-pair
plaits (braids) meet at a point: two plaits meeting = 4 pairs = a **windmill**
(one centre support pin); three plaits = 6 pairs = a **six-pair crossing** (also
one centre pin).  This is *plait-junction* territory (closer to plaited grounds /
Phase D), NOT the cloth-stitch band crossing of §9.

**Decision (2026-08-13): do not program the crossing STYLE as a user choice —
derive it from the pair count and leave the bobbin technique to the lacemaker.**
Rationale:
- A pricking records **pin positions, not stitches** — real prickings leave the
  windmill/six-pair choice to the worker.  So for the printable deliverable we
  place the anchor pin at the meeting point; nothing about the crossing style is
  encoded.
- The type is **dictated by how many plaits converge** (Underwood: the "4-pair
  crossing" Fig 1d p.18 and "six-pair crossing" Fig 2d p.22 are named by count;
  each is "treat every pair as one thread, then work a cloth-stitch-type
  crossing").  So we'd never *ask* — at most **auto-label** the junction
  ("windmill" / "6-pair") derived from the count, as guidance.
- The only place a model is needed is the **thread-flow layer**, and there only
  **topological** routing (which pair exits where, pairs conserved) — NOT the
  exact over-under choreography, which would be almost purely cosmetic.

Tiers: (1) anchor pin at the meeting point [baseline]; (2) optional derived
label; (3) topological pair routing for the `W` view; (4) stitch-accurate woven
render [skip unless specifically wanted].  The lacemaker's experience owns the
actual bobbin work — the boundary a pricking is meant to draw.

## 10. Migration / build order

Milestone 1 — **junction model + count-flagging**:
- new `Junction` dataclass + clustering (replaces `conn`)
- generalised ports incl. trail pins (mid-edge)
- topological routing with the `connector attach` + `pass-through` kinds
- count-validation pass → warnings
- badge overlay item + warnings panel
- acceptance: `pair-counts.blace` flags correctly; existing Phase B patterns unchanged

Milestone 2 — **true merge / split** (explicit ops).
Milestone 3 — **crossings** as junctions; fix suppressed-pin routing.

`thread_tracer.trace_pattern` is the main rewrite; `_trace_trail` /
`_trace_two_pair` are reused. New rendering (badge + panel) and `.blace`
persistence for junction overrides.

## 11. Sub-questions

> **UPDATE 2026-08-02 — MERGE confirmed in-app + real-lace geometry landed;
> SPLIT is next.** Book-grounded in Underwood *20 Lessons* Lesson 12 ("dividing
> and re-joining trails", Figs 12a/12c/12d) and Lesson 11 (asymmetric join). Key
> finding: a join has the two trails run **side by side (adjacent) until a single
> join pin**, where the workers meet, one demotes to a passive, and the clothwork
> continues as one — **outer edges continuous, inner edges meet at one notch, no
> width jump**. The symmetric (L12) and asymmetric (L11) joins are the *same*
> construction (C = A+B, one worker demoted, (pairs−1) width); they differ only in
> hand-working sequence and leg widths, so ONE geometry pass serves both.
>
> **Merge geometry impl.** Each merge LEG's centreline is bent near the join
> (`Trail.merge_reshape`, a cubic-Hermite blend in `compute_geometry`) so it runs
> adjacent to the trunk, its outer edge landing on the trunk edge; driven by
> `canvas.recompute_merge_geometry()` (offset = trunk_half_width − leg_half_width
> along the trunk normal, arriving parallel to the trunk). To keep pins in sync
> with the reshaped edges, `trail_edge_pinholes` gained an optional `centerline=`
> override (`_rows_from_polyline`). `canvas._tidy_merge_notch()` then converges
> both inner edges to a single notch point and suppresses inner pins past it.
> Blend length = min(0.85·leg_len, max(6·delta, 18 mm)) for a physical-looking
> sweep. Two rounds of user review tuned out (a) a too-sharp bend and (b) a
> crossed inner-edge "lens". Residual: a tiny hook at the notch (minor).
> Also added: on-canvas pair-count labels (`trail_pair_count_item.py`,
> `Trail.pair_count_points`) — start count + running count after each manual
> add/cut. **Committed this session.**
>
> **SPLIT — the immediate next step.** Routing already works (`_split_slice`);
> the DIVIDE geometry (Fig 12b, the mirror of the merge) is NOT built:
> `recompute_merge_geometry` only handles 1-outflow junctions. Mirror it for
> 1-inflow / ≥2-outflow (bend the two OUTFLOW legs to run adjacent to the trunk as
> they leave), reuse `_tidy_merge_notch` for the divide notch, then test the split
> end-to-end in-app. Then `routing_override` persistence closes out M2.
>
> ---
> **UPDATE 2026-07-20 — M2 (merge/split) IMPLEMENTED; needs in-app test; NOT yet
> committed.** M1 (colour routing + auto-narrow) was confirmed working in-app on
> this date, completing M1.
>
> **Model corrected (supersedes decision 4's "side-by-side parallel" framing).**
> A merge is a **Y-junction**: two trails (A, B) arrive at a shared point from
> different directions and continue as one wider trail (C) that the user draws
> separately. A split is the inverse (one trail in, two out). Merge and split are
> the *same* junction — the trails' ▶ directions decide (an end whose ▶ *exits*
> at the point is an inflow; an end whose ▶ *enters* is an outflow). So merge =
> ≥2 inflow + 1 outflow, split = 1 inflow + ≥2 outflow.
>
> **Interaction — a Merge/Split tool** (`M` key + toolbar button), built to work
> "like add/cut pairs" (user's ask): click where trail ends meet → snaps to the
> nearest trail endpoint and drops a **document-level junction marker** (`{x,y}`,
> saved in `.blace` **version 2**, back-compatible); click a marker to remove.
> Undoable (`ToggleJunctionMarkerCommand`). Document-level (not on a trail)
> because C / the split arms may not be drawn yet when the user marks the point —
> whatever ends reach it later participate. Rendered as a small purple diamond
> (`app/junction_marker_item.py`), suppressed in print/export.
>
> **Pair routing** (`thread_tracer.py`): `_build_marker_junctions` groups trail
> ends around each marker; `trace_trail` sources a trail's inflow pairs from the
> junction's inflow trails (`trail_out_ids`), concatenating for a merge and
> `_split_slice`-ing for a split (worker stays; a merge demotes the extra worker
> to a passive; a split promotes a passive per new arm). Conservation:
> pairs-in = pairs-out.
>
> **Auto-set width (user asked).** A merge's OUTPUT trail count is DERIVED = sum
> of the arms' pairs (C = A+B — NOT A+B+1; the +1 the user first named is the
> *width*, already produced by the (pairs-1) rule since the demoted worker takes
> a column). Impl: `Trail.implicit_starting_pairs` (derived, not saved) +
> `effective_starting_pairs()`; `canvas.recompute_merge_pairs()` runs first in
> the recompute chain. A complete merge therefore never mismatches; the count
> warning (`junctions.marker_warnings`) fires only for a **split** whose arms
> don't sum to the trunk (arms stay user-set — dividing the trunk is a design
> choice).
>
> **Deferred:** closed trails; connector-in-a-marker; `routing_override`
> persistence (still TODO for M2 completeness). Verified headless (merge, split,
> mismatch, incomplete, save/load v2, undo/redo, auto-set follow + revert; no
> regression on existing patterns). Awaiting the user's interactive in-app test
> before commit.
>
> **UPDATE 2026-07-16 — auto-narrow RESUMED and reworked (commits `646fd31`,
> `fa65299`); needs in-app testing.** The 2026-06-28 pause (below) is lifted.
>
> - **Step 1 (`646fd31`)** brought the variable-width pin path up to quality: the
>   row-walk (`trail_edge_pinholes`) took an arc-varying `half_width_fn`, so a
>   variable-width trail now gets a proper `worker_order` (no more fan on curves)
>   + cusp apex pins. This was the prerequisite the pause named.
> - **Step 2 (`fa65299`)** re-added the connector-driven width change on top.
>
> **Rule (corrected — direction-BASED, NOT "always narrow / direction-independent").**
> The 2026-06-28 "always narrow, direction-independent" wording was a
> misremembering — the reverted code (`6483398`) was already direction-based, and
> the user reconfirmed the direction-based model on 2026-07-16: a plait/tally is a
> transfer; where its pairs **leave** a trail the trail **narrows** (−2), where
> they **arrive** it **widens** (+2), read from the connector's ▶ marker
> (connector endpoint 'entry' at a trail = pairs enter the connector = trail −2;
> 'exit' = trail +2). Deltas accumulate along the trail like manual free events.
> Only **mid-edge** attachments step; endpoint attachments are handoffs (no step).
>
> **One-sided (user feedback 2026-07-16).** The width change lands on the **edge**
> the connector attaches to; the opposite edge runs straight through. Manual
> `±N` events stay symmetric (no attaching edge). Implemented by tracking per-edge
> offsets `(oa, ob)` and building variable-width edges by per-point normal offset
> (matching the pins) — see project_state.md and the `fa65299` message. Closed
> trails still can't narrow (known-issues.md #2).

The decisions below were the 2026-06-23 design; the AUTO-NARROW and
PASSES-ONLY-direction parts are SUPERSEDED by the pause note above. Retained for
history.

- **Mid-trail transfer vs trail width → AUTO-NARROW (SUPERSEDED — paused).** A
  connector attachment is *count-changing* on the trail: it generates an
  **implicit cut** on the trail where the connector's pairs leave and an
  **implicit add** where they arrive, reusing the free-event / variable-width
  machinery. A trail therefore genuinely narrows after a plait leaves it and
  widens where a connector joins; a branch-and-return on one trail narrows only
  the span between the two attach pins. These implicit events are derived from
  the attachment (kept distinct from the user's manual +N/−N free events so they
  don't collide), and width stays physically consistent.
- **"Two nearest pairs" → PASSIVES ONLY, WORKER STAYS.** The worker (pair index 0)
  never leaves into a connector; it keeps weaving the trail. The connector claims
  the **two passive pairs whose columns are nearest the attaching edge** (the
  edge — 'a' or 'b' — that the attachment pin sits on, at that arc position).
  Implementation note: passives are an ordered list across the width, so "nearest
  the attaching edge" = the two passives at the end of that list corresponding to
  the attach edge.
- **Override persistence → DEFERRED to Milestone 2.** M1's acceptance
  (`pair-counts.blace` flags + default recolouring) needs only default routing.
  When overrides land, key them by a stable junction signature (sorted element
  ids + port locations), since junctions are derived each recompute.
- **Warnings panel UX → DONE** (committed `0dba222`): dockable bottom panel, live
  update via `warnings_changed`, click-to-flash to locate the junction.
