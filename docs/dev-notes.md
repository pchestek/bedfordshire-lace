# Developer notes — running and testing

Practical notes for picking the work up in a new session.  Status and plans
live in [roadmap.md](roadmap.md); open defects in [known-issues.md](known-issues.md).

## Running

- The user launches the app with `lace` — a script at `~/.local/bin/lace`
  (outside the repo) that does `cd ~/Projects/bedfordshire-lace && exec
  .venv/bin/python3 main.py`.  (Capital-P `Projects`; a lowercase path in it
  broke the launcher once.)
- `main.py` **ignores command-line arguments** — it always opens the start
  page.  Patterns are opened from the start page / File ▸ Open.
- Stack: Fedora, Python 3.15, PySide6 6.12 in `.venv`, Wayland.  The
  `qt.qpa.wayland.textinput … disableSurface` lines on the console are harmless.
- `.blace` pattern files in the repo root are git-ignored (the user's designs
  and test patterns).  `leaf_tally_bookmark_2.blace` is the user's live design
  — don't overwrite it; copy it to the scratchpad to experiment.

## Testing — there are no automated tests

Test by scripts run headlessly with `QT_QPA_PLATFORM=offscreen`:

```python
import sys, json, os
sys.path.insert(0, os.getcwd())
from PySide6.QtWidgets import QApplication
app = QApplication(['x'])
import app.canvas as C            # the canvas class is the one with load_document
Canvas = [v for v in vars(C).values() if isinstance(v, type) and hasattr(v, 'load_document')][0]
cv = Canvas(); cv.load_document(json.load(open('leaf_tally_bookmark_2.blace')))
# trails: [e for e, _ in cv._elements if isinstance(e, Trail)]; pins: trail.pin_positions;
# worker path: trail.worker_order; tools: cv.set_tool_by_name('pair_flow');
# cv._current_tool.mouse_press(QPointF(x, y), ev) / .key_press(QKeyEvent(...))
```

**Always also force a real paint.**  With this PySide/Python, a Python
exception inside a Qt virtual override (`paint`, `boundingRect`, `shape`,
`keyPressEvent`, …) **segfaults the whole app** with no traceback, instead of
printing the error.  Geometry-only scripts never call `paint` and will miss it
(this happened 2026-12-30: `self.element()` on a property).  Paint check:

```python
import faulthandler; faulthandler.enable()   # gives a Python-level trace on segfault
from app.main_window import MainWindow
w = MainWindow(); w.resize(1400, 900); w.show(); app.processEvents()
w._canvas.load_document(data); w._set_document_open(True); w._canvas.fit_page()
for _ in range(5): app.processEvents(); w._canvas.viewport().grab()
```

Do this for every `.blace` file, with the thread layer on (`w._toggle_thread_layer()`)
and off.  If the user reports a bare "Segmentation fault", `coredumpctl info
<pid>` shows the C stack.

Useful regression checks used so far (rebuild as needed):
- per trail: number of pins, max times one pin appears in `worker_order`
  (should be ≤ 2), min/max same-side spacing / pin spacing;
- connector ends still on trail pins after load (distance to nearest pin);
- Pair Flow: click each connector-end pin → focuses (no flip); `+`/`−`
  sequences; undo all → every element state + pins identical to before.

## Things that are easy to get wrong

- On graphics items, `element` is a **`@property`** (TrailItem, LeafTallyItem,
  PlaitItem, RectTallyItem) — `item.element`, not `item.element()`.
- A trail's `get_state()` is also what gets **saved**, and it does NOT include
  the derived narrowing (`implicit_events`).  Undo steps that change narrowing
  must snapshot it too — use `capture_document` / `DocumentStateCommand`.
- Pushing an undo command runs `redo()` and then the canvas re-derives
  everything (`indexChanged` → `recompute_derived`), so the layout after a push
  can differ slightly from the one computed just before it.  Anything that
  depends on final pin positions (e.g. the Pair Flow focus ring) goes after
  the push.
- Corner pins: a corner pin's `arc` shifts with the trail width, so don't
  re-find a corner pin by arc — use the nearest corner pin on the same side,
  or follow the connector end on it.
- Keep `lace-cheatsheet.html` in step with key/behaviour changes.
