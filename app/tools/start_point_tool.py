"""Start Point tool — mark where the lace begins.

Click a trail pin to place the pattern's Start Point there (one per pattern:
placing it again moves it).  Click the existing Start Point to remove it.
Undoable.

On a closed loop the Start Point gives the loop a beginning: the work runs from
it down both sides at once, meeting half-way round, so plaits/tallies taking
pairs out and bringing them back narrow and widen the loop between them.
"""
import math

from PySide6.QtCore import Qt

from app.elements.trail import TrailItem
from app.tools.base_tool import BaseTool
from app.undo_commands import SetStartPointCommand

_PIN_HIT_MM = 3.0


class StartPointTool(BaseTool):
    def activate(self):
        self._canvas.setCursor(Qt.CursorShape.PointingHandCursor)

    def deactivate(self):
        self._canvas.setCursor(Qt.CursorShape.ArrowCursor)

    def mouse_press(self, scene_pos, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        x, y = scene_pos.x(), scene_pos.y()
        cur = self._canvas.start_point()
        if cur is not None and math.hypot(cur['x'] - x, cur['y'] - y) <= _PIN_HIT_MM:
            self._canvas.undo_stack().push(
                SetStartPointCommand(self._canvas, cur, None))
            return
        pin = self._nearest_trail_pin(x, y)
        if pin is None:
            return
        self._canvas.undo_stack().push(
            SetStartPointCommand(self._canvas, cur, {'x': pin[0], 'y': pin[1]}))

    def mouse_move(self, scene_pos, event):
        pass

    def mouse_release(self, scene_pos, event):
        pass

    def _nearest_trail_pin(self, x, y):
        best, best_d = None, _PIN_HIT_MM
        for _, item in self._canvas.trails():
            if not isinstance(item, TrailItem):
                continue
            for p in item.element.pin_positions:
                d = math.hypot(p['x'] - x, p['y'] - y)
                if d <= best_d:
                    best_d, best = d, (float(p['x']), float(p['y']))
        return best
