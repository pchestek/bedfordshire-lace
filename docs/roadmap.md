# Bedfordshire Lace Designer — Roadmap

A pricking designer for Bedfordshire bobbin lace: draw the pattern, get an exact
1:1 pin-prick pattern to print, and visualise how the threads (pairs of bobbins)
flow through the whole design.

Status legend: ✅ done · 🔵 in progress · ⏸ paused · ⬜ planned.

_Last updated 2026-06-28._

---

## 1. Foundation — ✅ done

The app and its core drawing/editing.

- **Stages 1–4** — application shell + the element tools: **Trail**, **Plait**,
  **Leaf Tally**.
- **Stages 5–7.5** — grid & rulers, undo/redo, rotate/scale handles, internal
  refactor.
- **Stages 8–9** — save / load, click-through selection.
- **Print / Export** — 1:1 PDF / SVG / print (the pricking must be physically
  exact).

## 2. Geometry correctness — ✅ done

Making the pin-holes land where lace actually requires.

- **Stage 10** — corner pin placement (apex pins, even spacing).
- **Stage 11** — trail crossings + self-crossing (figure-8) trails.

## 3. Thread / pair-flow layer — 🔵 in progress (the intellectual core)

Stage 12 (merged with the old Stage 15), in phases A–D. Models how pairs of
bobbins travel through the pattern.

- **Phase A — ✅** direction markers, manual add/cut of pairs, variable trail
  width.
- **Phase B — ✅** the thread layer: draw each worker's zig-zag path, colour the
  pairs.
- **Phase C — 🔵 junctions** (where elements meet) — _current work_:
  - **M1 — colour routing ✅ · auto-narrow ✅ (confirmed in-app 2026-07-20).**
    Pairs flow correctly through connectors; the trail narrows/widens one-sided
    where a connector leaves/joins (steps 1 & 2, committed `646fd31`+`fa65299`).
  - **M2 — merge ✅ · split ✅ (both confirmed in-app 2026-08).** A merge is a
    **Y-junction** — two trails arrive at a point and continue as one wider
    trail; split is the inverse. Marked with an explicit **Merge/Split tool**
    (`M`), a document-level point where trail ends meet. A merge's output count is
    **auto-set** to A+B (total pairs incl. the worker; the demoted worker adds a
    width column via the pairs−1 rule, not a pair); split arms are user-set and
    a mismatch flags. Pair counts show on-canvas and are **editable after drawing**
    (select a trail → Pairs box). **Geometry** matches real lace (Underwood
    Lesson 12): legs bent to run adjacent, outer edges continuous into the trunk,
    inner edges converging to one clean notch — no width pop; deleting a junction's
    trails auto-removes its marker. Still TODO: `routing_override` persistence.
  - **M3 — crossings as pair junctions ✅ (Steps 1–3, confirmed in-app 2026-08-13).**
    Each trail's worker now routes through the crossing's 4 shared pins instead of the
    suppressed inner pins; both trails visit the 4 pins in different zig-zag
    orders (the interweave — Underwood Fig 6a), each trail keeps its colour
    continuously across the X. Fixed the deferred Phase B `worker_order` bug
    (`canvas._reroute_workers_through_crossings`). Step 4 (2+2 passive interleave
    render) is optional/cosmetic — deferred; pins + worker path are what the
    pricking needs. See phase-c-junctions.md §9.
- **Phase D — ⬜** pair-flow rules for the deferred elements (bud, cloth figure,
  kiss stitch); lands _with_ those tools.

### Immediate plan inside Phase C (set 2026-06-28)

1. **Variable-width pin pipeline** ✅ — _foundation repair, its own step_
   (committed `646fd31`, 2026-07-16; under testing). Previously a trail that
   changed width rendered wrongly: it fell onto the multi-piece pin path which
   produced pins only — no `worker_order` (weave fanned on curves) and no cusp
   apex pin. Fixed by giving the row-walk an optional arc-varying half-width
   (`half_width_fn`) so the same algorithm serves variable-width trails, yielding
   a correct `worker_order` + cusp apex pins. Constant-width path unchanged. This
   is a foundation, not a feature — it unblocks steps 2 **and** 3, plus the
   existing Phase A manual-width case. Note it does **not** re-enable narrowing;
   that is step 2. Two related gaps surfaced during testing and are logged in
   [known-issues.md](known-issues.md): closed-trail cusp pinpricks (#1) and
   closed trails not supporting width change at all (#2 — bigger than step 2).
2. **Auto-narrow (resume)** ✅ — committed `fa65299` (2026-07-16); implemented,
   **not yet interactively tested in-app**. Re-added narrowing on the fixed
   pipeline. **Rule = direction-BASED** (correcting the earlier "always narrow /
   direction-independent" idea, which the reverted code never actually did): a
   plait/tally is a transfer — where its pairs *leave* a trail it **narrows**,
   where they *arrive* it **widens**, read from the connector's ▶ marker; deltas
   accumulate along the trail. **One-sided:** the change lands on the *edge* the
   connector attaches to, opposite edge straight through (manual `±N` stay
   symmetric). Only mid-edge attachments step; endpoints are handoffs. Finishes
   **M1** once tested.
3. **M2 — merge / split.** Explicit **Merge/Split tool** (`M` key + toolbar):
   click where trail ends meet → a document-level junction marker (saved,
   `.blace` version 2). The trails' ▶ directions decide merge (≥2 in, 1 out) vs
   split (1 in, ≥2 out); the tracer routes pairs trail→trail (conservation,
   worker accounting), a merge **auto-sets** its output trail's pair count = sum
   of the arms, and counts show on-canvas. Count mismatches flag in warnings.
   - **Merge ✅ & Split ✅ confirmed in-app 2026-08**, incl. real-lace geometry
     (legs bent adjacent, continuous outer edges, one clean V notch — Underwood
     Lesson 12), edit-after-draw pair counts, orphaned-marker cleanup, and a
     text-rendering crash fix (glyphs drawn as vector outlines).
   - **Still TODO:** per-junction `routing_override` persistence.
4. **M3 — crossings-as-junctions** (thread-layer; geometry already done).
   Model Underwood Fig 6a (p.38, 4 pins a/b/c/d — no centre pin; workers wrap
   the top/bottom apex pins; each trail continuous A→A/B→B). Core work: fix
   `worker_order` routing through crossing-suppressed pins so the worker wraps
   the apex pins, then colours flow across the X. Full step breakdown in
   phase-c-junctions.md §9.

> Design detail for Phase C lives in [phase-c-junctions.md](phase-c-junctions.md).

## 4. More element types — ⬜ planned

The rest of the Bedfordshire vocabulary.

- **Stage 16** Circle trail ✅ (confirmed in-app 2026-09-05; constant width —
  variable width around the ring still gated by closed-trail fix #2) ·
  **17** Rect tally ✅ (confirmed in-app 2026-09-05)
  · **18** Bud ✅ (confirmed in-app 2026-09-05; capture + ring-scaling + balance
  flag; half-stitch texture deferred) · **19** Cloth figure ✅ (2026-09-05,
  outline+node-editing confirmed in-app; arbitrary outline + fill + boundary
  pins + **pinned/twist veins** — pinned prints a row of pinholes, twist is an
  on-screen guide. Deferred: row-based pin layout, clothwork texture, pair-flow).

**Arc 4 (element types) — all five built:** rect tally · windmill · bud · circle
trail · cloth figure. Cloth-figure veins pending final in-app confirm.
- **Windmill / plait crossing ✅ (confirmed in-app 2026-09-05)** — a
  centre pin auto-rendered where drawn plait bodies cross, kind derived from the
  count (2 plaits = windmill, 3 = six-pair). Model 2 (mirrors M3 trail crossings):
  draw plaits between the figures, a pin appears where they cross. Derived, not
  saved. Deferred: topological pair routing through the node (thread layer just
  shows the plaits' lines crossing for now).
- Backlog: tally variants (raised / overlaid / rolled); **kiss stitch** (footside
  joins).

### Suggested order & dependencies (set 2026-08-13)

Recommended sequence — quick reuse-heavy wins first, hardest capstone last:

1. **Rect / square tally (17)** — smallest; a variant of the existing leaf tally
   (same 2-pair woven block, pair-flow already solved). Warm-up.
2. **Windmill / plait crossing** ✅ confirmed in-app 2026-09-05 — centre pin
   auto-rendered at plait-body crossings, kind derived from count.
   Deferred: topological pair routing through the node.
3. **Bud (18)** — self-contained filling motif (spider/bud grounds); builds
   new-element muscle.
4. **Circle trail (16)** — ⚠️ GATED by the **closed-trail width fix**
   ([known-issues.md](known-issues.md) #2): a circle is a closed trail, and
   closed trails can't yet change width. Either do that fix first (for a true
   varying-width ring) OR build the circle as a **divide/rejoin ring** using the
   M2 split+merge already shipped (open-trail arms, sidesteps #2).
5. **Cloth figure (19)** — capstone, hardest (2D solid clothwork, veins, shaped
   by add/remove pairs). Do last.

**Two DISTINCT geometry prerequisites — don't conflate them:**
- **Circle trail** depends on the **closed-trail width fix (#2)** — the *closed
  ring* path (`_compute_closed_edges`) ignores width events.
- **Cloth figure** does NOT depend on #2 (a solid leaf is naturally an **open**
  variable-width band worked tip-to-tip — the open pipeline already handles
  that). Its real prerequisite is the **sibling pinch/point issue (#1 family)**:
  where a *wide band's two sides converge to a point*, offset-from-centreline
  pushes pins across the centreline into the interior. Cloth figures come to
  points at their tips and vary width heavily, so mature **wide-band pinch
  handling at points** before tackling them. (#2 would only bite a cloth figure
  if modeled as a *closed filled region* — a ring/holed motif — not the ordinary
  solid leaf.) Open Stage-19 design question: shape by centreline + width-events
  (reuses existing pipeline) vs. draw the outline and derive the weave.

## 5. Production & workflow — ⬜ planned

Making it a real working tool.

- **Stage 13** — image layer (trace a pattern over a scanned pricking / photo).
- **Stage 14** — thread database → per-trail pin spacing (pick a thread, spacing
  follows).
- **Stage 20** — grouping & alignment.
- **Stage 21** — polish (properties panel, edit tally width after drawing, etc.).
- **Interaction gestures/tools (requested 2026-09-07):** pinch-to-zoom;
  one-finger/trackpad pan (without the H tool); Shift-constrained rotate to
  absolute 15/30/45° angles; flip horizontally / vertically. (Element move-snap
  is handled separately.)

### Print output — working diagram + pricking (goal, noted 2026-09-05/06)

**Core goal: every thread/pair is traced so the lacemaker has no guesswork** —
and that must reach the printed output, not just the on-screen view.

**Two printable artifacts wanted:**
1. **Working diagram (reference)** — the full design with ALL information for
   reference while working: outlines, pins, ▶ direction markers, pair counts
   (trail start + running), traced thread colours, veins, junction/windmill/bud
   labels. The rich view, printed.
2. **Pricking (stripped)** — just the pinholes to pin to the pillow, no extra
   markings.

Implication: the single output mode (`render_state.output_rendering`) becomes
two export modes — "Working diagram" vs "Pricking" — for Print / PDF / SVG.

Supporting pieces:
- **Print pair counts for trails.** The on-screen labels (`trail_pair_count_item`
  / `recompute_pair_labels`) are print-suppressed today; show them in the working
  diagram output.
- **Cloth figures need pair-flow too** — they render pins only (pair routing
  deferred). Decide how a cloth figure's pairs are traced and shown/printed.
  Ties into the thread layer and Stage 14.

---

**Where we are now:** arcs 1–2 complete; deep in arc 3 (the thread layer), at
Phase C junctions. The immediate fork is the **variable-width pin pipeline**
(step 1 above) — it unblocks the paused auto-narrow and Phase C's merge/split.
