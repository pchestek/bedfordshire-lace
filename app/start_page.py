"""Start page shown when no pattern is open: New Pattern / Open Pattern."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton


class StartPage(QWidget):
    new_requested = Signal()
    open_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("StartPage")
        self.setStyleSheet("""
            #StartPage { background: #d0d0d0; }
            QLabel#title { font-size: 22pt; color: #303030; }
            QLabel#sub   { font-size: 11pt; color: #505050; }
            QLabel#hint  { font-size: 9pt;  color: #606060; }
            QPushButton {
                font-size: 12pt; padding: 14px 28px; min-width: 170px;
                border: 1px solid #8aa8cc; border-radius: 4px; background: #f5f5f5;
            }
            QPushButton:hover   { background: #e8f0f8; }
            QPushButton:pressed { background: #c8ddf5; }
        """)

        title = QLabel("Bedfordshire Lace Designer")
        title.setObjectName("title")
        sub = QLabel("Start a new pricking, or open a saved pattern.")
        sub.setObjectName("sub")

        btn_new = QPushButton("New Pattern…")
        btn_new.setToolTip("Start a new pattern (you'll be asked for the thread)  —  Ctrl+N")
        btn_new.clicked.connect(self.new_requested)
        btn_open = QPushButton("Open Pattern…")
        btn_open.setToolTip("Open a saved .blace pattern  —  Ctrl+O")
        btn_open.clicked.connect(self.open_requested)

        hint = QLabel("Ctrl+N  ·  Ctrl+O")
        hint.setObjectName("hint")

        buttons = QHBoxLayout()
        buttons.setSpacing(24)
        buttons.addStretch(1)
        buttons.addWidget(btn_new)
        buttons.addWidget(btn_open)
        buttons.addStretch(1)

        lay = QVBoxLayout(self)
        lay.addStretch(2)
        for w in (title, sub):
            lay.addWidget(w, alignment=Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(32)
        lay.addLayout(buttons)
        lay.addSpacing(16)
        lay.addWidget(hint, alignment=Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(3)
        btn_new.setFocus()
