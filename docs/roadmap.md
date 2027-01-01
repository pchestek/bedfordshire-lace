# Bedfordshire Lace Designer — Roadmap

A pricking designer for Bedfordshire bobbin lace: draw the pattern, get an exact
1:1 pin-prick pattern to print, and visualise how the threads (pairs of bobbins)
flow through the whole design.

Status legend: ✅ done · 🔵 in progress · ⏸ paused · ⬜ planned.

_Last updated 2026-12-31._  **New session? Read [Where we are now](#where-we-are-now-2026-12-31) at the bottom first, then [dev-notes.md](dev-notes.md) for how to run and test.**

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

## Recent work (2026-11 → 2026-12)

Not reflected in the older sections above:

- **Start Point** element (`.` key, `start_point_tool.py`) — one per pattern,
  saved. A closed loop with the Start Point on it is worked from there down
  BOTH sides at once (two trails of n pairs, label "n + n = 2n"), so loops can
  now narrow/widen — known issue #2 is fixed for loops with a Start Point.
  The thread layer traces two workers from the start, each with its own pool.
- **Narrowing at corners:** pairs leaving/joining at a corner change the width
  AT the corner pin; other steps are a short taper. Derived narrowing is saved
  in the file (`narrowing`) so reopening reproduces the layout exactly.
- **Pin gap fill** (`_fill_edge_gaps`) — same-edge gaps > 1.4 × spacing get
  extra pins.
- **Node tool junction handles** (move all ends meeting at a point together);
  select elements by touching their line; Shift = 15° steps for tallies and
  rotation; ruler units; start page; one-page cheat sheet
  (`lace-cheatsheet.html` — keep it updated when keys/behaviour change).
- **2026-12-30:**
  - **Sharp-corner pin spacing** (`pinholes._rebalance_corner`): the inner
    corner pin is used exactly twice (either side of the outer apex) and the
    pins either side are re-spaced (inner a little closer, outer a little
    wider) instead of the worker fanning from one inner pin to 4–5 outer pins.
    User-confirmed in-app. Notch + apex pins never move (connectors attach
    there). Falls back to the old fan when corners are crowded / no clean row.
  - **Pair Flow tool fixes** (`pair_flow_tool.py`): clicking on/around a pin
    selects it (only the outer half of a ▶ marker flips direction — the
    marker's base sits on the end pin); every edit is ONE whole-document undo
    step (`DocumentStateCommand` / `capture_document` in `undo_commands.py`),
    so undo restores narrowing + attached ends; the focus ring follows its pin
    when the trail re-lays out.
  - **Adding pairs:** each `+` adds ONE pair.  Where a tally/plait STARTS at
    the pin, added pairs go into it first (up to its 2) instead of being taken
    from the trail; more join the trail; `−` removes last-added first.  Stored
    per connector end as `new_pairs: {loc: n}` (saved; `+N` label drawn at the
    end; see `base_element.py`). Auto-narrow and the tracer honour it.
  - Fixed a segfault on opening (exception in a paint method — see
    dev-notes.md) and a sort crash in `_closed_width_fn`.
  - Pushed to GitHub `main` (commits e44448e, 68b5fbe, 9e3138d).
- **2026-12-31:**
  - User confirmed the 2026-12-30 Pair Flow changes work in-app.
  - **Tie-off** needs no new feature: Pair Flow `−` at the pin where a
    tally/plait's pairs arrive throws pairs out (the cut cancels the widening).
  - **Thread layer rework** (`thread_tracer.trace_pattern_full`): each
    trail's passives followed along it in working order (`_Lane`, per half
    of a Start Point loop); leaving connectors take edge passives, arriving
    pairs join at their edge, `+` adds to the middle, `−` throws out
    **centre** passives (user's lace rule) and records a `TieOff`, drawn as a
    coloured ✕ on the thread layer (prints with it).  Where a tally and
    plait meet and new ones leave, pairs **cross**: tally → next tally,
    plait → next plait (user's rule; `share_out`).  Net-zero pins are
    pass-throughs; cycles (loops with no Start Point) resolved by deferring.
    Known issues #4, #5 fixed.
  - Running pair-count labels on a Start Point loop now counted per half;
    a cut at a connector's pin counts after its pairs join; labels sit
    outside the trail.
  - **Scaling / moving** (known issue #6): ends put back on pins after
    scale/rotate; Start Point + merge/split markers carried with their
    trails on move/nudge/scale/rotate; one whole-document undo step;
    tallies keep their width/length proportion (user's call).
  - Pushed to GitHub `main` (commits 012415c, 953616b).

## Where we are now (2026-12-31)

Arcs 1–2 done; arc 3 (thread layer) Phase C M1–M3 done; arc 4 element types
all built.  The user is actively designing a real piece —
`leaf_tally_bookmark_2.blace` (closed 7+7 loop border with a Start Point,
leaf tallies + plaits inside; currently no added pairs or cuts on it — the
earlier +2 new pairs are gone).  Work is driven by what they hit while
making it.  Lace rules the user gave are in memory (cut = centre passive;
pairs cross at tally/plait junctions).

**Not yet confirmed in-app by the user** (tested headlessly only) — ask how
it went:
- Thread layer: blue/green pairs crossing down the bookmark's centre chain;
  ✕ tie-off marks after a `−` at a tally's arriving pin.
- Scaling: ends stay on pins, Start Point stays on the loop (border still
  narrows), tallies keep their shape, one undo per scale.

**Open threads / candidate next steps** (none started):
1. Shrinking a lot can put two pieces on neighbouring pins (2.4 mm); ends
   within 3 mm (`_CONN_SNAP_MM`) count as one joining point and merge —
   see known-issues #6.  Not raised by the user yet.
2. `+N` label drifts off its pin near corners — known-issues #3 (cosmetic).
3. Still TODO from Phase C: per-junction `routing_override` persistence.
4. Print output: "Working diagram" vs "Pricking" export modes (section 5) —
   today the thread layer prints when it's on, which is the working diagram.
5. Known issue #1 (beak cusps) still open.
6. Minor: a Python traceback ("LaceCanvas already deleted") prints when the
   app quits with the Select tool's handles showing — pre-existing, harmless.
