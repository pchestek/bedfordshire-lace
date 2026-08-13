"""Draw text as filled glyph OUTLINES (a QPainterPath) rather than rasterised
glyphs.

On-screen annotations (pair-count labels, the warning badge, the +N/-N event
markers) are drawn in scene millimetres, so the view's zoom transform scales
them.  Rasterising glyphs under a large scaling transform can make Qt/FreeType
fail and segfault ("render glyph failed err=..."), which crashed the app when
zoomed in.  Building the glyph outlines into a QPainterPath once (at the nominal
font size) and filling that path sidesteps the glyph rasteriser entirely — the
path is filled by Qt's normal geometry rasteriser under the transform.
"""
from PySide6.QtGui import QPainterPath, QBrush
from PySide6.QtCore import Qt


def fill_text_centered(painter, font, text, rect, color):
    """Fill `text` centered within `rect` (scene coords)."""
    path = QPainterPath()
    path.addText(0.0, 0.0, font, text)
    br = path.boundingRect()
    painter.save()
    painter.translate(rect.center().x() - br.center().x(),
                      rect.center().y() - br.center().y())
    painter.setPen(Qt.PenStyle.NoPen)
    painter.fillPath(path, QBrush(color))
    painter.restore()


def fill_text_at(painter, font, text, x, y, color):
    """Fill `text` with its baseline start at (x, y) (scene coords)."""
    path = QPainterPath()
    path.addText(float(x), float(y), font, text)
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.fillPath(path, QBrush(color))
    painter.restore()
