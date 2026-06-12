# Testing — Phase B (Thread Layer)

Toggle the thread layer with **`W`** for all of these.

Already confirmed: smooth-curve worker zigzag, trail join/merge, obtuse corner,
acute corner reuse. The items below are what's left before commit.

## Worker / pair paths
- [X] **Closed trail** — draw a closed oval/loop. Worker zigzag wraps around the
      seam continuously, no long diagonal where it closes.
- [X] **Plait** — draw a plait between two trail pins. **One line** runs from one
      endpoint to the other. (Correct: the plait's two pairs share the same path so
      their pair-paths overlap into one line — matching how a trail shows a single
      worker line. Confirmed 2026-06-11.)
- [X] **Leaf tally** — draw a tally between two pins. **One coloured line** runs from
      one pointed tip to the other, straight through the middle of the leaf (same as
      the plait — the two pairs overlap into one line).
- [X] **Unconnected elements** — several separate elements. Each gets its **own
      fresh colour**.

## Connections (colour carry-across)
- [X] **Two trails just touching** (drawn to meet, NOT joined) — keep **separate
      colours** regardless of direction. (Rule set 2026-06-11: trail↔trail proximity
      does not connect; use Join to make them one trail.)
- [X] **Two trails joined** via the Join button — become a single trail, so a single
      worker colour, one continuous line.
- [X] **Trail → plait/tally** connected at a shared pin — pair colour carries across
      the connection (plaits/tallies still attach by proximity).
- [ ] **Direction flip** — flip a ▶ direction marker; a lone trail's worker reverses;
      a trail+plait/tally chain's colours update sensibly.

## Layer behaviour
- [X] **Toggle** — `W` hides/shows the layer; the View-menu checkmark matches.
- [X] **Undo/redo** — add, then undo/redo elements; the thread layer recomputes
      correctly each step.
- [X] **Move/edit** — drag a trail and reshape a node; worker paths follow the new
      geometry.

## Output
- [X] **Print / Export PDF with `W` on** — coloured worker lines appear in the output.
- [X] **Print / Export with `W` off** — worker lines are **absent** (only the
      pricking prints).

## Regression (make sure nothing broke)
- [X] **Pricking unchanged with `W` off** — trails/plaits/tallies render exactly as
      before.
- [X] **Smooth curve + merge + corners** still good (already confirmed — spot-check
      only).

---

Note anything that looks off (screenshot or description). When all green: clean up
dead code + stray files, then commit Phase A + B + Merge UI + worker overhaul
together, then move to Phase C (junctions).
