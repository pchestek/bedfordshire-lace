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
  - **M1 — colour routing ✅ · auto-narrow ✅ (needs in-app test).** Pairs flow
    correctly through connectors; the trail now narrows/widens one-sided where a
    connector leaves/joins (steps 1 & 2 below done, committed `646fd31`+`fa65299`).
  - **M2 — true merge / split** ⬜ (two trails become one wider trail; a trail
    splits).
  - **M3 — crossings as pair junctions** ⬜ (the 2+2 interleave at an X).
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
3. **M2 — true merge / split** + per-junction routing-override persistence.
   (Also depends on step 1: a merged trail is variable-width.)
4. **M3 — crossings-as-junctions** + fix `worker_order` routing through
   crossing-suppressed pins.

> Design detail for Phase C lives in [phase-c-junctions.md](phase-c-junctions.md).

## 4. More element types — ⬜ planned

The rest of the Bedfordshire vocabulary.

- **Stage 16** Circle trail · **17** Rect tally · **18** Bud · **19** Cloth
  figure.
- Backlog: tally variants (raised / overlaid / rolled); **kiss stitch** (footside
  joins).

## 5. Production & workflow — ⬜ planned

Making it a real working tool.

- **Stage 13** — image layer (trace a pattern over a scanned pricking / photo).
- **Stage 14** — thread database → per-trail pin spacing (pick a thread, spacing
  follows).
- **Stage 20** — grouping & alignment.
- **Stage 21** — polish (properties panel, edit tally width after drawing, etc.).

---

**Where we are now:** arcs 1–2 complete; deep in arc 3 (the thread layer), at
Phase C junctions. The immediate fork is the **variable-width pin pipeline**
(step 1 above) — it unblocks the paused auto-narrow and Phase C's merge/split.
