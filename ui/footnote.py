from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QVBoxLayout,
)

from config.i18n import t
from ui.components import load_svg_icon


class FootnotePopup(QFrame):
    follow = Signal(object)

    def __init__(self, parent):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setObjectName("AppearancePopover")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 14)
        row = QHBoxLayout()
        self.title = QLabel()
        self.title.setTextFormat(Qt.PlainText)
        self.title.setObjectName("SettingsSectionTitle")
        row.addWidget(self.title, 1)
        close = QPushButton()
        close.setObjectName("IconToolBtn")
        close.setFixedSize(30, 30)
        close.setIcon(load_svg_icon("close"))
        close.clicked.connect(self.hide)
        self.close_button = close
        row.addWidget(close)
        layout.addLayout(row)
        self.body = QTextBrowser()
        self.body.setFrameShape(QFrame.NoFrame)
        self.body.setOpenLinks(False)
        layout.addWidget(self.body, 1)
        buttons = QHBoxLayout()
        self.copy = QPushButton()
        self.copy.clicked.connect(self._copy)
        self.go = QPushButton()
        self.go.setObjectName("PrimaryBtn")
        self.go.clicked.connect(self._follow)
        buttons.addWidget(self.copy)
        buttons.addStretch()
        buttons.addWidget(self.go)
        layout.addLayout(buttons)

    def show_note(self, link, text, pos, fg, bg):
        self.link = link
        screen = (QApplication.screenAt(pos) or self.screen()).availableGeometry().adjusted(10, 10, -10, -10)
        width = min(420, screen.width())
        self.title.setText(t("note.title") + "  " + link["marker"][:16])
        self.close_button.setAccessibleName(t("appearance.close"))
        self.copy.setText(t("note.copy"))
        self.go.setText(t("note.goto"))
        self.body.setStyleSheet(f"background: #{bg:06x}; color: #{fg:06x}; padding: 8px; font-size: 14px; border-radius: 7px;")
        self.body.setPlainText(text)
        self.body.document().setTextWidth(width - 80)
        height = min(380, screen.height(), max(185, int(self.body.document().size().height()) + 140))
        x = min(max(screen.left(), pos.x() - width // 2), screen.right() - width + 1)
        y = pos.y() + 16
        if y + height > screen.bottom():
            y = max(screen.top(), pos.y() - height - 16)
        self.setStyleSheet(f"QFrame#AppearancePopover {{background: #{bg:06x}; border: 1px solid #{fg:06x};}}"
                           f"QLabel#SettingsSectionTitle {{color: #{fg:06x};}}")
        self.setGeometry(x, y, width, height)
        self.show()
        self.body.verticalScrollBar().setValue(0)
        self.body.setFocus()

    def _copy(self):
        QApplication.clipboard().setText(self.body.toPlainText())
        self.copy.setText(t("note.copied"))

    def _follow(self):
        self.hide()
        self.follow.emit(self.link)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(event)
