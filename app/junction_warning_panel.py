"""Dockable panel listing junction pair-count warnings (Phase C, Milestone 1).

Pairs with the on-canvas "!" badges: same warnings, shown as a clickable list.
Clicking an entry centres the canvas view on that junction.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDockWidget, QListWidget, QListWidgetItem


class JunctionWarningPanel(QDockWidget):
    def __init__(self, canvas, parent=None):
        super().__init__("Warnings", parent)
        self._canvas = canvas
        self.setObjectName("JunctionWarningPanel")
        self.setAllowedAreas(
            Qt.DockWidgetArea.BottomDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)

        self._list = QListWidget()
        self._list.itemActivated.connect(self._on_item)
        self._list.itemClicked.connect(self._on_item)
        self.setWidget(self._list)

        self.set_warnings([])

    def set_warnings(self, warnings):
        self._list.clear()
        for w in warnings:
            item = QListWidgetItem(f"⚠  {w['message']}")
            item.setData(Qt.ItemDataRole.UserRole, (w['x'], w['y']))
            self._list.addItem(item)
        n = len(warnings)
        self.setWindowTitle("Warnings" if n == 0 else f"Warnings ({n})")
        if n == 0:
            placeholder = QListWidgetItem("No pair-count problems")
            placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
            self._list.addItem(placeholder)

    def _on_item(self, item):
        pos = item.data(Qt.ItemDataRole.UserRole)
        if pos is not None:
            self._canvas.flash_junction(pos[0], pos[1])
