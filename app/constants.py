MM_PER_INCH = 25.4
SCREEN_DPI = 96
PX_PER_MM = SCREEN_DPI / MM_PER_INCH  # ~3.7795 px/mm

SNAP_RADIUS_MM = 3.0
PIN_SNAP_RADIUS_MM = 4.0   # snap radius for pinhole-to-pinhole connections (moving an element onto a pin)
DEFAULT_CANVAS_WIDTH_MM = 215.9   # 8.5 inches
DEFAULT_CANVAS_HEIGHT_MM = 279.4  # 11 inches
PIN_SPACING_MM = 25.4 / 10.0  # 2.54 mm — temporary tighter spacing (Finca 30 chart value was visually too wide; revisit when Stage 14 makes spacing per-trail)
PINHOLE_RADIUS_MM = 0.3   # visual radius of pinhole dots
TRAIL_LINE_WIDTH_MM = 0.15  # edge-line pen width
PICOT_RADIUS_MM = 0.5     # visual radius of picot circles
SELECTION_COLOR = "#1a6fc4"  # blue stroke color for selected elements

ZOOM_MIN = 0.1
ZOOM_MAX = 50.0
ZOOM_STEP = 1.15
ARROW_KEY_SCROLL_PX = 20
