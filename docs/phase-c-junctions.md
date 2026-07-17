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

## 9. Crossings (last)

The 4-pin crossing already exists geometrically (Phase B `crossings.py`). Phase C
turns it into a crossing-kind junction: 2+2 pairs interleave per Fig 6e/6f.
Also fixes the deferred Phase B gap where `worker_order` routes through
crossing-suppressed pins.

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
