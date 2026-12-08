import os
import time
from PySide6.QtWidgets import (
    QWidget, QFrame, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QTextEdit,
    QPushButton, QGridLayout, QColorDialog, QGraphicsDropShadowEffect,
    QDialog, QCheckBox, QProgressBar, QApplication, QScrollArea
)
from PySide6.QtGui import QIcon, QIconEngine, QPixmap, QPainter, QPen, QColor, QCursor, QRadialGradient, QFontMetrics
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtCore import Qt, Signal, QByteArray, QTimer, QRectF, QPointF, QPoint, QSize, QEvent
from config.settings import ICONS_DIR, READING_PRESETS, LOGO_PATH, HIGHLIGHT_COLORS
from ui.theme import set_style, themed_hex, set_icon_label
from config.i18n import t
from services.tts_service import TTS_VOICES

FALLBACK_SVGS = {
    "more": '<svg viewBox="0 0 24 24" fill="currentColor"><circle cx="5" cy="12" r="1.7"/><circle cx="12" cy="12" r="1.7"/><circle cx="19" cy="12" r="1.7"/></svg>',
    "library": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>',
    "archive": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="21 8 21 21 3 21 3 8"/><rect x="1" y="3" width="22" height="5" rx="1"/><line x1="10" y1="12" x2="14" y2="12"/></svg>',
    "bar-chart": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/><line x1="2" y1="20" x2="22" y2="20"/></svg>',
    "image": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"/><circle cx="8.5" cy="8.5" r="1.5"/><polyline points="21 15 16 10 5 21"/></svg>',
    "layers": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/></svg>',
    "settings": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>',
    "headphones": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 18v-6a9 9 0 0 1 18 0v6"/><path d="M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3zM3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z"/></svg>',
    "play": '<svg viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" stroke-width="1.5"><polygon points="6 4 20 12 6 20 6 4"/></svg>',
    "pause": '<svg viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" stroke-width="1.5"><rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/></svg>',
    "stop": '<svg viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" stroke-width="1.5"><rect x="5" y="5" width="14" height="14" rx="2"/></svg>',
    "close": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>',
    "star": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>',
    "star-filled": '<svg viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" stroke-width="2"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>',
    "bookmark": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg>',
    "bookmark-filled": '<svg viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" stroke-width="2"><path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg>',
    "edit": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>',
    "copy": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>',
    "trash": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>',
    "clock": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>',
    "book-open": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/></svg>',
    "check-circle": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>',
    "folder": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>',
    "folder-plus": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/><line x1="12" y1="11" x2="12" y2="17"/><line x1="9" y1="14" x2="15" y2="14"/></svg>',
    "refresh": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="23 4 23 10 17 10"/><polyline points="1 20 1 14 7 14"/><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"/></svg>',
    "search": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>',
    "chevron-left": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="15 18 9 12 15 6"/></svg>',
    "chevron-right": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="9 18 15 12 9 6"/></svg>',
    "chevron-up": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="18 15 12 9 6 15"/></svg>',
    "chevron-down": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="6 9 12 15 18 9"/></svg>',
    "list": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="8" y1="6" x2="21" y2="6"/><line x1="8" y1="12" x2="21" y2="12"/><line x1="8" y1="18" x2="21" y2="18"/><line x1="3" y1="6" x2="3.01" y2="6"/><line x1="3" y1="12" x2="3.01" y2="12"/><line x1="3" y1="18" x2="3.01" y2="18"/></svg>',
    "sliders": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="17" y1="16" x2="23" y2="16"/></svg>',
    "columns": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="18" height="18" rx="2"/><line x1="12" y1="3" x2="12" y2="21"/></svg>',
    "maximize": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3"/></svg>',
    "minimize": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M8 3v3a2 2 0 0 1-2 2H3m18 0h-3a2 2 0 0 1-2-2V3m0 18v-3a2 2 0 0 1 2-2h3M3 16h3a2 2 0 0 1 2 2v3"/></svg>',
    "fit-page": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 12h6"/></svg>',
    "fit-width": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="3" y1="4" x2="3" y2="20"/><line x1="21" y1="4" x2="21" y2="20"/><polyline points="8 9 5 12 8 15"/><polyline points="16 9 19 12 16 15"/><line x1="5" y1="12" x2="19" y2="12"/></svg>',
    "plus": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg>',
    "minus": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="5" y1="12" x2="19" y2="12"/></svg>',
    "info": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>',
    "external-link": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>',
    "rotate-ccw": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="1 4 1 10 7 10"/><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/></svg>',
}

MODERN_CHECKBOX_QSS = """
QCheckBox {
    color: #E4E6EB;
    font-size: 12.5px;
    spacing: 8px;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 5px;
    border: 1px solid rgba(255, 255, 255, 0.18);
    background-color: #090A0F;
}
QCheckBox::indicator:hover {
    border: 1px solid #3B82F6;
}
QCheckBox::indicator:checked {
    background-color: #2563EB;
    border: 1px solid #60A5FA;
}
"""


class _ThemeIcon(QIconEngine):
    def __init__(self, svg, color):
        super().__init__()
        self.svg = svg
        self.color = color

    def clone(self):
        return _ThemeIcon(self.svg, self.color)

    def paint(self, painter, rect, mode, state):
        svg = self.svg.replace("currentColor", themed_hex(self.color))
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        painter.save()
        if mode == QIcon.Disabled:
            painter.setOpacity(0.45)
        renderer.render(painter, QRectF(rect))
        painter.restore()

    def pixmap(self, size, mode, state):
        pixmap = QPixmap(size)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        self.paint(painter, pixmap.rect(), mode, state)
        painter.end()
        return pixmap


def load_svg_icon(name, color="#E4E6EB", size=18) -> QIcon:
    svg_path = os.path.join(ICONS_DIR, f"{name}.svg")
    if os.path.exists(svg_path):
        with open(svg_path, "r", encoding="utf-8") as f:
            svg_text = f.read()
    else:
        svg_text = FALLBACK_SVGS.get(name, "")

    if not svg_text:
        return QIcon()

    return QIcon(_ThemeIcon(svg_text, color))


class _ModernComboPopup(QWidget):
    """Popup list with a transparent shadow margin."""
    item_chosen = Signal(int)
    popup_closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 10)
        outer.setSpacing(0)

        self.card = QFrame()
        self.card.setObjectName("ModernComboPopupCard")
        set_style(self.card, """
            QFrame#ModernComboPopupCard {
                background-color: #141722;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-top: 1px solid rgba(255, 255, 255, 0.18);
                border-radius: 10px;
            }
        """)

        shadow = QGraphicsDropShadowEffect(self.card)
        shadow.setBlurRadius(22)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 195))
        self.card.setGraphicsEffect(shadow)

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(5, 5, 5, 5)
        card_layout.setSpacing(0)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        set_style(self.scroll, "background: transparent; border: none;")

        self.list_host = QWidget()
        set_style(self.list_host, "background: transparent;")
        self.items_layout = QVBoxLayout(self.list_host)
        self.items_layout.setContentsMargins(0, 0, 0, 0)
        self.items_layout.setSpacing(2)

        self.scroll.setWidget(self.list_host)
        card_layout.addWidget(self.scroll)
        outer.addWidget(self.card)

    def populate(self, items: list, current_idx: int, min_card_width: int, max_card_width: int):
        while self.items_layout.count():
            child = self.items_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        row_h = 32
        max_text_w = 0
        for idx, (label, _) in enumerate(items):
            is_selected = (idx == current_idx)
            btn = QPushButton()
            btn.setCursor(QCursor(Qt.PointingHandCursor))
            btn.setFixedHeight(row_h)

            row_layout = QHBoxLayout(btn)
            row_layout.setContentsMargins(10, 0, 10, 0)
            row_layout.setSpacing(8)

            lbl_txt = QLabel(label)
            lbl_txt.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            set_style(lbl_txt,
                f"color: {'#93C5FD' if is_selected else '#CBD5E1'}; "
                f"font-size: 12.5px; font-weight: {'600' if is_selected else '500'};"
            )
            fm = QFontMetrics(lbl_txt.font())
            max_text_w = max(max_text_w, fm.horizontalAdvance(label))
            lbl_txt.setText(fm.elidedText(label, Qt.ElideMiddle, max(48, max_card_width - 52)))
            btn.setAccessibleName(label)
            btn.setToolTip(label)

            lbl_check = QLabel("✓" if is_selected else "")
            lbl_check.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            lbl_check.setFixedWidth(14)
            lbl_check.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            set_style(lbl_check, "color: #60A5FA; font-size: 12px; font-weight: 700;")

            row_layout.addWidget(lbl_txt, 1)
            row_layout.addWidget(lbl_check)

            if is_selected:
                set_style(btn, """
                    QPushButton {
                        background-color: rgba(59, 130, 246, 0.16);
                        border: 1px solid rgba(59, 130, 246, 0.25);
                        border-radius: 6px;
                    }
                    QPushButton:hover {
                        background-color: rgba(59, 130, 246, 0.24);
                    }
                """)
            else:
                set_style(btn, """
                    QPushButton {
                        background-color: transparent;
                        border: 1px solid transparent;
                        border-radius: 6px;
                    }
                    QPushButton:hover {
                        background-color: rgba(255, 255, 255, 0.06);
                    }
                """)

            btn.clicked.connect(lambda checked=False, i=idx: self._select_and_close(i))
            self.items_layout.addWidget(btn)

        count = max(1, len(items))
        visible_rows = min(count, 8)
        content_h = visible_rows * row_h + max(0, visible_rows - 1) * 2
        card_w = min(max_card_width, max(min_card_width, max_text_w + 52))
        card_h = content_h + 12

        self.scroll.setFixedHeight(content_h)
        self.card.setFixedSize(card_w, card_h)
        self.setFixedSize(card_w + 12, card_h + 16)

    def _select_and_close(self, idx: int):
        self.hide()
        self.item_chosen.emit(idx)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.popup_closed.emit()


class ModernComboBox(QPushButton):
    """Dropdown control that keeps its popup within the available screen."""
    currentIndexChanged = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items = []  # [(text, user_data), ...]
        self._current_index = -1
        self._is_open = False
        self._last_closed_ts = 0.0

        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setMinimumHeight(34)
        self._popup = _ModernComboPopup(self)
        self._popup.item_chosen.connect(self._on_popup_chosen)
        self._popup.popup_closed.connect(self._on_popup_closed)
        self.clicked.connect(self._toggle_popup)
        self._sync_button_style()

    def _sync_button_style(self):
        border_css = (
            "1px solid rgba(59, 130, 246, 0.65)"
            if self._is_open
            else "1px solid rgba(255, 255, 255, 0.07)"
        )
        top_border_css = (
            "1px solid rgba(59, 130, 246, 0.65)"
            if self._is_open
            else "1px solid rgba(255, 255, 255, 0.11)"
        )
        bg_css = "#161922" if self._is_open else "#12141C"
        set_style(self, f"""
            QPushButton {{
                background-color: {bg_css};
                color: #F4F4F5;
                border: {border_css};
                border-top: {top_border_css};
                border-radius: 8px;
                padding: 7px 32px 7px 13px;
                font-size: 12.5px;
                font-weight: 500;
                text-align: left;
            }}
            QPushButton:hover {{
                background-color: #171A24;
                border: 1px solid rgba(255, 255, 255, 0.15);
            }}
        """)

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        max_w = 90
        for label, _ in self._items:
            max_w = max(max_w, fm.horizontalAdvance(label))
        return QSize(max_w + 52, 34)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def addItem(self, text: str, userData=None):
        self._items.append((text, userData))
        if self._current_index == -1:
            self._current_index = 0
            self._refresh_display_text()
        self.updateGeometry()

    def clear(self):
        self._items.clear()
        self._current_index = -1
        self.setText("")
        self.updateGeometry()

    def count(self) -> int:
        return len(self._items)

    def currentIndex(self) -> int:
        return self._current_index

    def currentData(self):
        if 0 <= self._current_index < len(self._items):
            return self._items[self._current_index][1]
        return None

    def currentText(self) -> str:
        if 0 <= self._current_index < len(self._items):
            return self._items[self._current_index][0]
        return ""

    def findData(self, data) -> int:
        for idx, (_, item_data) in enumerate(self._items):
            if item_data == data:
                return idx
        return -1

    def setItemText(self, index: int, text: str):
        if 0 <= index < len(self._items):
            _, data = self._items[index]
            self._items[index] = (text, data)
            if index == self._current_index:
                self._refresh_display_text()
            self.updateGeometry()

    def setCurrentIndex(self, index: int):
        if 0 <= index < len(self._items) and index != self._current_index:
            self._current_index = index
            self._refresh_display_text()
            self.currentIndexChanged.emit(index)
        elif 0 <= index < len(self._items):
            self._refresh_display_text()

    def _refresh_display_text(self):
        raw = self.currentText()
        avail = max(40, self.width() - 45) if self.width() > 60 else 220
        fm = QFontMetrics(self.font())
        self.setText(fm.elidedText(raw, Qt.ElideRight, avail))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._refresh_display_text()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Up, Qt.Key_Down) and self._items:
            step = -1 if event.key() == Qt.Key_Up else 1
            self.setCurrentIndex(max(0, min(len(self._items) - 1, self._current_index + step)))
            event.accept()
            return
        super().keyPressEvent(event)

    def _toggle_popup(self):
        if self._is_open:
            self._popup.hide()
            return
        if (time.monotonic() - self._last_closed_ts) < 0.18:
            return
        if not self._items:
            return

        global_tl = self.mapToGlobal(QPoint(0, 0))
        screen = QApplication.screenAt(global_tl) or QApplication.primaryScreen()
        avail_geo = screen.availableGeometry() if screen else QRectF(0, 0, 1920, 1080).toRect()
        self._popup.populate(self._items, self._current_index, self.width(), avail_geo.width() - 22)

        # The popup reserves a 6 px margin for the shadow.
        margin_l = 6
        margin_t = 6
        popup_w = self._popup.width()
        popup_h = self._popup.height()

        target_x = global_tl.x() - margin_l
        if target_x + popup_w > avail_geo.right() - 4:
            target_x = avail_geo.right() - popup_w - 4
        target_x = max(avail_geo.left() + 4, target_x)

        below_y = global_tl.y() + self.height() + 4 - margin_t
        if below_y + popup_h <= avail_geo.bottom() - 4:
            target_y = below_y
        else:
            target_y = max(avail_geo.top() + 4, global_tl.y() - popup_h + 6)

        self._is_open = True
        self._sync_button_style()
        self._popup.move(target_x, target_y)
        self._popup.show()
        self._popup.raise_()
        self.update()

    def _on_popup_chosen(self, idx: int):
        self.setCurrentIndex(idx)

    def _on_popup_closed(self):
        self._is_open = False
        self._last_closed_ts = time.monotonic()
        self._sync_button_style()
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        chevron_color = QColor("#60A5FA") if self._is_open else QColor("#94A3B8")
        pen = QPen(chevron_color, 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(pen)

        cx = self.width() - 16.0
        cy = self.height() / 2.0
        if self._is_open:
            painter.drawPolyline([
                QPointF(cx - 4.0, cy + 2.0),
                QPointF(cx, cy - 2.0),
                QPointF(cx + 4.0, cy + 2.0),
            ])
        else:
            painter.drawPolyline([
                QPointF(cx - 4.0, cy - 2.0),
                QPointF(cx, cy + 2.0),
                QPointF(cx + 4.0, cy - 2.0),
            ])
        painter.end()


def load_brand_pixmap(size: int) -> QPixmap:
    if not os.path.exists(LOGO_PATH):
        return QPixmap()
    src = QPixmap(LOGO_PATH)
    if src.isNull():
        return QPixmap()
    px = size * 2
    scaled = src.scaled(px, px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    scaled.setDevicePixelRatio(2.0)
    return scaled


class SpinnerRing(QWidget):
    def __init__(self, size=62, thickness=3.5, color="#3B82F6", parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.thickness = thickness
        self.color = QColor(color)
        self.angle = 0
        self.logo_px = load_brand_pixmap(int(size * 0.46))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    def start(self):
        if not self.timer.isActive():
            self.timer.start(16)

    def stop(self):
        self.timer.stop()

    def _tick(self):
        self.angle = (self.angle + 7) % 360
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)

        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        glow = QRadialGradient(center, self.width() / 2.0)
        glow.setColorAt(0.0, QColor(59, 130, 246, 38))
        glow.setColorAt(1.0, QColor(59, 130, 246, 0))
        painter.fillRect(self.rect(), glow)

        pad = self.thickness + 3
        rect = QRectF(pad, pad, self.width() - 2 * pad, self.height() - 2 * pad)

        track_pen = QPen(QColor(255, 255, 255, 18), self.thickness, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(track_pen)
        painter.drawEllipse(rect)

        arc_pen = QPen(self.color, self.thickness, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(arc_pen)
        painter.drawArc(rect, -self.angle * 16, -115 * 16)

        if not self.logo_px.isNull():
            lw = self.logo_px.width() / self.logo_px.devicePixelRatio()
            lh = self.logo_px.height() / self.logo_px.devicePixelRatio()
            x = int((self.width() - lw) / 2)
            y = int((self.height() - lh) / 2)
            painter.drawPixmap(x, y, self.logo_px)


class BufferingView(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("BufferingCard")
        self._lib_context = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 64, 40, 64)
        layout.setSpacing(14)
        layout.setAlignment(Qt.AlignCenter)

        self.spinner = SpinnerRing(size=62, thickness=3.5, color="#3B82F6")
        self.lbl_title = QLabel(t("buffering.title"))
        self.lbl_title.setAlignment(Qt.AlignCenter)
        set_style(self.lbl_title, "font-size: 16.5px; font-weight: 700; color: #F4F4F5;")

        self.lbl_detail = QLabel(t("buffering.init"))
        self.lbl_detail.setAlignment(Qt.AlignCenter)
        set_style(self.lbl_detail, "font-size: 12.5px; color: #94A3B8;")

        layout.addWidget(self.spinner, 0, Qt.AlignCenter)
        layout.addSpacing(4)
        layout.addWidget(self.lbl_title)
        layout.addWidget(self.lbl_detail)

    def start(self):
        self._lib_context = None
        self.lbl_title.setText(t("buffering.title"))
        self.lbl_detail.setText(t("buffering.preparing"))
        self.show()
        self.spinner.start()

    def set_library_context(self, lib_idx: int, lib_total: int, lib_name: str):
        if lib_total > 1:
            self._lib_context = (lib_idx, lib_total, lib_name)
        else:
            self._lib_context = None

    def update_progress(self, current, total, file_name):
        if self._lib_context:
            lib_idx, lib_total, lib_name = self._lib_context
            self.lbl_detail.setText(
                t(
                    "buffering.multi_progress",
                    lib_idx=lib_idx,
                    lib_total=lib_total,
                    lib_name=lib_name,
                    current=current,
                    total=total,
                )
            )
        else:
            short_name = file_name if len(file_name) <= 38 else file_name[:35] + "..."
            self.lbl_detail.setText(t("buffering.progress", current=current, total=total, name=short_name))

    def stop(self):
        self._lib_context = None
        self.spinner.stop()
        self.hide()


class SearchOverlayBar(QFrame):
    """Floating search controls for the active PDF."""
    query_changed = Signal(str)
    next_clicked = Signal()
    prev_clicked = Signal()
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("SelectionToolbar")
        self.hide()

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(26)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(0, 0, 0, 190))
        self.setGraphicsEffect(shadow)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 7, 10, 7)
        layout.setSpacing(6)

        lbl_ico = QLabel()
        lbl_ico.setFixedSize(16, 16)
        lbl_ico.setAlignment(Qt.AlignCenter)
        set_icon_label(lbl_ico, load_svg_icon("search", "#60A5FA", 15), 15)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(t("reader.search_placeholder"))
        self.search_input.setFixedWidth(190)
        set_style(self.search_input, """
            QLineEdit {
                background-color: transparent;
                color: #F8FAFC;
                border: none;
                font-size: 12.5px;
                padding: 2px 4px;
            }
        """)
        self.search_input.textChanged.connect(self.query_changed.emit)
        self.search_input.installEventFilter(self)

        self.lbl_count = QLabel("")
        self.lbl_count.setMinimumWidth(58)
        self.lbl_count.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        set_style(self.lbl_count, "color: #94A3B8; font-size: 11.5px; font-weight: 600;")

        sep = QFrame()
        sep.setObjectName("TopBarSeparator")
        sep.setFixedSize(1, 18)

        self.btn_prev = QPushButton()
        self.btn_prev.setIcon(load_svg_icon("chevron-up", "#E4E6EB", 14))
        self.btn_prev.setObjectName("IconToolBtn")
        self.btn_prev.setFixedSize(26, 26)
        self.btn_prev.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_prev.clicked.connect(self.prev_clicked.emit)

        self.btn_next = QPushButton()
        self.btn_next.setIcon(load_svg_icon("chevron-down", "#E4E6EB", 14))
        self.btn_next.setObjectName("IconToolBtn")
        self.btn_next.setFixedSize(26, 26)
        self.btn_next.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_next.clicked.connect(self.next_clicked.emit)

        self.btn_close = QPushButton()
        self.btn_close.setIcon(load_svg_icon("close", "#A1A1AA", 14))
        self.btn_close.setObjectName("IconToolBtn")
        self.btn_close.setFixedSize(26, 26)
        self.btn_close.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_close.clicked.connect(self._handle_close)

        layout.addWidget(lbl_ico)
        layout.addWidget(self.search_input)
        layout.addWidget(self.lbl_count)
        layout.addWidget(sep)
        layout.addWidget(self.btn_prev)
        layout.addWidget(self.btn_next)
        layout.addWidget(self.btn_close)

    def eventFilter(self, watched, event):
        if watched == self.search_input and event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_Escape:
                self._handle_close()
                return True
            if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                if event.modifiers() & Qt.ShiftModifier:
                    self.prev_clicked.emit()
                else:
                    self.next_clicked.emit()
                return True
        return super().eventFilter(watched, event)

    def open_and_focus(self):
        self.show()
        self.raise_()
        self.search_input.setFocus()
        self.search_input.selectAll()

    def _handle_close(self):
        self.hide()
        self.closed.emit()

    def set_match_status(self, current_1based: int, total: int, has_query: bool):
        if not has_query:
            self.lbl_count.setText("")
            self.btn_prev.setEnabled(False)
            self.btn_next.setEnabled(False)
            return

        if total == 0:
            self.lbl_count.setText(t("reader.search_no_result"))
            set_style(self.lbl_count, "color: #F87171; font-size: 11.5px; font-weight: 600;")
            self.btn_prev.setEnabled(False)
            self.btn_next.setEnabled(False)
        else:
            self.lbl_count.setText(t("reader.search_result_count", current=current_1based, total=total))
            set_style(self.lbl_count, "color: #93C5FD; font-size: 11.5px; font-weight: 600;")
            self.btn_prev.setEnabled(True)
            self.btn_next.setEnabled(True)

    def retranslate_ui(self):
        self.search_input.setPlaceholderText(t("reader.search_placeholder"))


class AnnotationCard(QFrame):
    """Editable note card for the reader drawer."""
    jump_requested = Signal(int)
    edit_requested = Signal(str, object)
    delete_requested = Signal(str, object)

    def __init__(self, page_0based: int, kind: str, obj: dict, parent=None):
        super().__init__(parent)
        self.page_0based = page_0based
        self.kind = kind
        self.obj = obj
        self.setCursor(QCursor(Qt.PointingHandCursor))

        accent = obj.get("color", "#FACC15") if kind == "highlight" else "#3B82F6"
        set_style(self, f"""
            AnnotationCard {{
                background-color: #131620;
                border: 1px solid rgba(255, 255, 255, 0.06);
                border-left: 3px solid {accent};
                border-radius: 8px;
            }}
            AnnotationCard:hover {{
                background-color: #181C29;
                border-color: rgba(255, 255, 255, 0.12);
                border-left: 3px solid {accent};
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 8, 9)
        layout.setSpacing(6)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(4)

        hdr_text = (
            t("drawer.highlight_header", page=page_0based + 1)
            if kind == "highlight"
            else t("drawer.page_note_header", page=page_0based + 1)
        )
        lbl_page = QLabel(hdr_text)
        set_style(lbl_page, f"color: {accent}; font-size: 11px; font-weight: 700;")
        top_row.addWidget(lbl_page)
        top_row.addStretch()

        if kind == "highlight":
            btn_edit = QPushButton()
            btn_edit.setIcon(load_svg_icon("edit", "#94A3B8", 13))
            btn_edit.setToolTip(t("drawer.note.edit"))
            btn_edit.setObjectName("IconToolBtn")
            btn_edit.setFixedSize(22, 22)
            btn_edit.setCursor(QCursor(Qt.PointingHandCursor))
            btn_edit.clicked.connect(lambda: self.edit_requested.emit(self.kind, self.obj))
            top_row.addWidget(btn_edit)

        btn_del = QPushButton()
        btn_del.setIcon(load_svg_icon("trash", "#94A3B8", 13))
        btn_del.setToolTip(t("drawer.note.delete"))
        btn_del.setObjectName("IconToolBtn")
        btn_del.setFixedSize(22, 22)
        btn_del.setCursor(QCursor(Qt.PointingHandCursor))
        btn_del.clicked.connect(lambda: self.delete_requested.emit(self.kind, self.obj))
        top_row.addWidget(btn_del)

        layout.addLayout(top_row)

        if kind == "highlight":
            snippet = obj.get("text", "").replace("\n", " ").strip()
            if len(snippet) > 120:
                snippet = snippet[:117] + "..."
            lbl_quote = QLabel(f"“{snippet}”")
            lbl_quote.setWordWrap(True)
            set_style(lbl_quote, "color: #CBD5E1; font-size: 12px; font-style: italic;")
            layout.addWidget(lbl_quote)

            note_txt = (obj.get("note") or "").strip()
            if note_txt:
                lbl_note = QLabel(note_txt)
                lbl_note.setWordWrap(True)
                set_style(lbl_note,
                    "background-color: rgba(255, 255, 255, 0.04); "
                    "color: #F8FAFC; "
                    "border-radius: 5px; "
                    "padding: 5px 7px; "
                    "font-size: 12px;"
                )
                layout.addWidget(lbl_note)
        else:
            lbl_note = QLabel((obj.get("text") or "").strip())
            lbl_note.setWordWrap(True)
            set_style(lbl_note, "color: #F1F5F9; font-size: 12.5px;")
            layout.addWidget(lbl_note)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.jump_requested.emit(self.page_0based)
        super().mousePressEvent(event)


class TtsPlayerBar(QFrame):
    """Playback controls for read-aloud mode."""
    play_pause_clicked = Signal()
    stop_clicked = Signal()
    voice_changed = Signal(str)
    speed_changed = Signal(float)
    auto_next_toggled = Signal(bool)
    word_track_toggled = Signal(bool)

    SPEEDS = [0.75, 0.9, 1.0, 1.15, 1.25, 1.5, 1.75, 2.0]

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setObjectName("TtsPlayerBar")
        self.setFixedHeight(58)
        self.hide()
        self._build_ui()

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 0, 20, 0)
        layout.setSpacing(12)

        self.btn_play_pause = QPushButton()
        self.btn_play_pause.setIcon(load_svg_icon("play", "#FFFFFF", 15))
        self.btn_play_pause.setFixedSize(36, 36)
        self.btn_play_pause.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_play_pause.setObjectName("TtsPlayBtn")
        self.btn_play_pause.setToolTip(t("tts.play_tooltip"))
        self.btn_play_pause.clicked.connect(self.play_pause_clicked.emit)

        play_shadow = QGraphicsDropShadowEffect(self)
        play_shadow.setBlurRadius(14)
        play_shadow.setOffset(0, 2)
        play_shadow.setColor(QColor(37, 99, 235, 130))
        self.btn_play_pause.setGraphicsEffect(play_shadow)

        self.btn_stop = QPushButton()
        self.btn_stop.setIcon(load_svg_icon("stop", "#E4E6EB", 14))
        self.btn_stop.setFixedSize(32, 32)
        self.btn_stop.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_stop.setObjectName("IconToolBtn")
        self.btn_stop.setToolTip(t("tts.stop_tooltip"))
        self.btn_stop.clicked.connect(self.stop_clicked.emit)

        status_col = QVBoxLayout()
        status_col.setContentsMargins(2, 8, 4, 8)
        status_col.setSpacing(5)

        self.lbl_status = QLabel(t("tts.synthesizing"))
        set_style(self.lbl_status, "font-size: 12px; font-weight: 600; color: #F4F4F5;")

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.progress.setObjectName("CardProgress")

        status_col.addWidget(self.lbl_status)
        status_col.addWidget(self.progress)

        self.voice_combo = ModernComboBox()
        self.voice_combo.setFixedWidth(182)
        for v in TTS_VOICES:
            self.voice_combo.addItem(v["label"], v["id"])
        cur_v = self.voice_combo.findData(self.settings.get("tts_voice", "tr-TR-EmelNeural"))
        if cur_v >= 0:
            self.voice_combo.setCurrentIndex(cur_v)
        self.voice_combo.currentIndexChanged.connect(
            lambda: self.voice_changed.emit(self.voice_combo.currentData())
        )

        self.speed_combo = ModernComboBox()
        self.speed_combo.setFixedWidth(88)
        for sp in self.SPEEDS:
            self.speed_combo.addItem(f"{sp:.2f}x".rstrip("0").rstrip(".") + "x", sp)
        cur_s = self.speed_combo.findData(self.settings.get("tts_speed", 1.0))
        if cur_s >= 0:
            self.speed_combo.setCurrentIndex(cur_s)
        self.speed_combo.currentIndexChanged.connect(
            lambda: self.speed_changed.emit(float(self.speed_combo.currentData()))
        )

        pill_toggle_qss = """
            QPushButton {
                background-color: rgba(255, 255, 255, 0.03);
                color: #A1A1AA;
                border: 1px solid rgba(255, 255, 255, 0.06);
                border-radius: 8px;
                padding: 5px 11px;
                font-size: 11.5px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: rgba(255, 255, 255, 0.07);
                color: #E4E6EB;
            }
            QPushButton:checked {
                background-color: rgba(59, 130, 246, 0.16);
                color: #93C5FD;
                border: 1px solid rgba(59, 130, 246, 0.35);
            }
        """

        self.btn_word_track = QPushButton(t("tts.word_track"))
        self.btn_word_track.setCheckable(True)
        self.btn_word_track.setChecked(self.settings.get("tts_word_highlight", True))
        self.btn_word_track.setCursor(QCursor(Qt.PointingHandCursor))
        set_style(self.btn_word_track, pill_toggle_qss)
        self.btn_word_track.setToolTip(t("tts.word_track_tooltip"))
        self.btn_word_track.clicked.connect(
            lambda: self.word_track_toggled.emit(self.btn_word_track.isChecked())
        )

        self.btn_auto_next = QPushButton(t("tts.auto_next"))
        self.btn_auto_next.setCheckable(True)
        self.btn_auto_next.setChecked(self.settings.get("tts_auto_next", True))
        self.btn_auto_next.setCursor(QCursor(Qt.PointingHandCursor))
        set_style(self.btn_auto_next, pill_toggle_qss)
        self.btn_auto_next.setToolTip(t("tts.auto_next_tooltip"))
        self.btn_auto_next.clicked.connect(
            lambda: self.auto_next_toggled.emit(self.btn_auto_next.isChecked())
        )

        layout.addWidget(self.btn_play_pause)
        layout.addWidget(self.btn_stop)
        layout.addLayout(status_col, 1)
        layout.addWidget(self.voice_combo)
        layout.addWidget(self.speed_combo)
        layout.addWidget(self.btn_word_track)
        layout.addWidget(self.btn_auto_next)

    def set_playing_state(self, is_playing: bool):
        icon_name = "pause" if is_playing else "play"
        self.btn_play_pause.setIcon(load_svg_icon(icon_name, "#FFFFFF", 15))

    def set_status(self, text: str, loading: bool = False):
        self.lbl_status.setText(text)
        if loading:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 100)

    def set_progress(self, pos_ms: int, dur_ms: int):
        if dur_ms > 0:
            self.progress.setRange(0, 100)
            self.progress.setValue(int((pos_ms / dur_ms) * 100))

    def retranslate_ui(self):
        self.btn_play_pause.setToolTip(t("tts.play_tooltip"))
        self.btn_stop.setToolTip(t("tts.stop_tooltip"))
        self.btn_word_track.setText(t("tts.word_track"))
        self.btn_word_track.setToolTip(t("tts.word_track_tooltip"))
        self.btn_auto_next.setText(t("tts.auto_next"))
        self.btn_auto_next.setToolTip(t("tts.auto_next_tooltip"))


class AddLibraryDialog(QDialog):
    """Add one folder or several subfolders as separate libraries."""

    def __init__(self, folder_path: str, parent=None):
        super().__init__(parent)
        self.folder_path = folder_path
        self.root_name = os.path.basename(folder_path) or folder_path
        self.setWindowTitle(t("dialog.add_lib.window"))
        self.setFixedWidth(490)
        self.setObjectName("StyledDialog")

        self.detected_subfolders = self._find_pdf_subfolders(folder_path)
        self.root_pdf_count = self._count_direct_pdfs(folder_path)
        self.mode = "subfolders" if self.detected_subfolders else "single"

        self._build_ui()
        self._sync_mode_ui()

    @staticmethod
    def _contains_any_pdf(dir_path: str) -> bool:
        try:
            for _, _, files in os.walk(dir_path):
                if any(f.lower().endswith(".pdf") for f in files):
                    return True
        except Exception:
            pass
        return False

    def _find_pdf_subfolders(self, parent_dir: str) -> list:
        found = []
        try:
            entries = sorted(os.listdir(parent_dir), key=lambda s: s.lower())
            for entry in entries:
                full = os.path.join(parent_dir, entry)
                if os.path.isdir(full) and not entry.startswith("."):
                    if self._contains_any_pdf(full):
                        found.append((entry, full))
        except Exception:
            pass
        return found

    @staticmethod
    def _count_direct_pdfs(dir_path: str) -> int:
        try:
            return sum(
                1 for f in os.listdir(dir_path)
                if f.lower().endswith(".pdf") and os.path.isfile(os.path.join(dir_path, f))
            )
        except Exception:
            return 0

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(10)
        lbl_ico = QLabel()
        lbl_ico.setFixedSize(32, 32)
        lbl_ico.setAlignment(Qt.AlignCenter)
        set_style(lbl_ico,
            "background-color: rgba(59, 130, 246, 0.14); "
            "border: 1px solid rgba(59, 130, 246, 0.25); border-radius: 8px;"
        )
        set_icon_label(lbl_ico, load_svg_icon("folder-plus", "#60A5FA", 16), 16)

        lbl_title = QLabel(t("dialog.add_lib.title"))
        set_style(lbl_title, "font-size: 16.5px; font-weight: 700; color: #FAFAFA;")
        hdr_row.addWidget(lbl_ico)
        hdr_row.addWidget(lbl_title)
        hdr_row.addStretch()

        lbl_path = QLabel(self.folder_path)
        lbl_path.setWordWrap(True)
        set_style(lbl_path,
            "background-color: #090A0F; color: #94A3B8; border: 1px solid rgba(255,255,255,0.06); "
            "border-radius: 8px; padding: 9px 12px; font-size: 12px;"
        )

        lbl_mode = QLabel(t("dialog.add_lib.mode_label"))
        lbl_mode.setObjectName("PopoverSectionTitle")

        self.seg_mode = SegmentedControl([
            ("subfolders", t("dialog.add_lib.mode_subfolders")),
            ("single", t("dialog.add_lib.mode_single")),
        ])
        self.seg_mode.set_value(self.mode)
        self.seg_mode.changed.connect(self._on_mode_changed)

        self.subfolders_panel = QFrame()
        set_style(self.subfolders_panel,
            "background-color: #090A0F; border: 1px solid rgba(255,255,255,0.06); border-radius: 10px;"
        )
        sp_layout = QVBoxLayout(self.subfolders_panel)
        sp_layout.setContentsMargins(14, 12, 14, 12)
        sp_layout.setSpacing(8)

        if self.detected_subfolders:
            lbl_found = QLabel(t("dialog.add_lib.subfolders_found", count=len(self.detected_subfolders)))
            set_style(lbl_found, "font-size: 12.5px; font-weight: 600; color: #93C5FD;")
            names_preview = ", ".join(name for name, _ in self.detected_subfolders[:14])
            if len(self.detected_subfolders) > 14:
                names_preview += f" (+{len(self.detected_subfolders) - 14})"
            lbl_list = QLabel(names_preview)
            lbl_list.setWordWrap(True)
            set_style(lbl_list, "font-size: 12px; color: #CBD5E1; line-height: 1.4;")
            sp_layout.addWidget(lbl_found)
            sp_layout.addWidget(lbl_list)
        else:
            lbl_none = QLabel(t("dialog.add_lib.no_subfolders"))
            lbl_none.setWordWrap(True)
            set_style(lbl_none, "font-size: 12px; color: #71717A;")
            sp_layout.addWidget(lbl_none)

        self.chk_include_root = QCheckBox(
            t("dialog.add_lib.include_root_pdfs", count=self.root_pdf_count, name=self.root_name)
        )
        self.chk_include_root.setChecked(self.root_pdf_count > 0)
        self.chk_include_root.setVisible(self.root_pdf_count > 0)
        set_style(self.chk_include_root, MODERN_CHECKBOX_QSS + "QCheckBox { padding-top: 4px; }")
        sp_layout.addWidget(self.chk_include_root)

        self.single_panel = QWidget()
        sg_layout = QVBoxLayout(self.single_panel)
        sg_layout.setContentsMargins(0, 0, 0, 0)
        sg_layout.setSpacing(10)

        lbl_name = QLabel(t("dialog.add_lib.name"))
        set_style(lbl_name, "font-size: 12px; font-weight: 600; color: #D4D4D8;")

        self.name_input = QLineEdit(self.root_name)
        self.name_input.setObjectName("SearchInput")

        self.chk_subfolders = QCheckBox(t("dialog.add_lib.subfolders"))
        self.chk_subfolders.setChecked(bool(self.detected_subfolders))
        set_style(self.chk_subfolders, MODERN_CHECKBOX_QSS)

        sg_layout.addWidget(lbl_name)
        sg_layout.addWidget(self.name_input)
        sg_layout.addWidget(self.chk_subfolders)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch()
        btn_cancel = QPushButton(t("dialog.cancel"))
        btn_cancel.setObjectName("GhostBtn")
        btn_cancel.setCursor(QCursor(Qt.PointingHandCursor))
        btn_cancel.clicked.connect(self.reject)

        self.btn_ok = QPushButton(t("dialog.add_lib.submit"))
        self.btn_ok.setObjectName("PrimaryBtn")
        self.btn_ok.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_ok.clicked.connect(self.accept)

        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(self.btn_ok)

        layout.addLayout(hdr_row)
        layout.addWidget(lbl_path)
        layout.addWidget(lbl_mode)
        layout.addWidget(self.seg_mode)
        layout.addWidget(self.subfolders_panel)
        layout.addWidget(self.single_panel)
        layout.addSpacing(4)
        layout.addLayout(btn_row)

    def _on_mode_changed(self, new_mode: str):
        self.mode = new_mode
        self._sync_mode_ui()

    def _sync_mode_ui(self):
        is_sub = (self.mode == "subfolders")
        self.subfolders_panel.setVisible(is_sub)
        self.single_panel.setVisible(not is_sub)
        can_submit = bool(self.detected_subfolders or self.root_pdf_count > 0) if is_sub else True
        self.btn_ok.setEnabled(can_submit)
        self.adjustSize()

    def get_libraries_to_add(self) -> list:
        if self.mode == "subfolders":
            items = []
            for sub_name, sub_path in self.detected_subfolders:
                items.append({
                    "name": sub_name,
                    "folder_path": sub_path,
                    "include_subfolders": True,
                })
            if self.root_pdf_count > 0 and self.chk_include_root.isChecked():
                items.append({
                    "name": self.root_name,
                    "folder_path": self.folder_path,
                    "include_subfolders": False,
                })
            return items

        return [{
            "name": self.name_input.text().strip() or self.root_name,
            "folder_path": self.folder_path,
            "include_subfolders": self.chk_subfolders.isChecked(),
        }]


class RenameLibraryDialog(QDialog):
    def __init__(self, current_name: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("dialog.rename_lib.title"))
        self.setFixedWidth(400)
        self.setObjectName("StyledDialog")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)

        lbl = QLabel(t("dialog.rename_lib.label"))
        set_style(lbl, "font-size: 14px; font-weight: 700; color: #FAFAFA;")

        self.name_input = QLineEdit(current_name)
        self.name_input.setObjectName("SearchInput")
        self.name_input.selectAll()

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch()
        btn_cancel = QPushButton(t("dialog.cancel"))
        btn_cancel.setObjectName("GhostBtn")
        btn_cancel.setCursor(QCursor(Qt.PointingHandCursor))
        btn_cancel.clicked.connect(self.reject)

        btn_save = QPushButton(t("dialog.save"))
        btn_save.setObjectName("PrimaryBtn")
        btn_save.setCursor(QCursor(Qt.PointingHandCursor))
        btn_save.clicked.connect(self.accept)

        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)

        layout.addWidget(lbl)
        layout.addWidget(self.name_input)
        layout.addLayout(btn_row)

    @property
    def new_name(self) -> str:
        return self.name_input.text().strip()


class RemoveBookDialog(QDialog):
    """Remove a library entry, with optional file deletion."""

    def __init__(self, book_title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("dialog.remove_book.title"))
        self.setFixedWidth(450)
        self.setObjectName("StyledDialog")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(10)
        lbl_ico = QLabel()
        lbl_ico.setFixedSize(32, 32)
        lbl_ico.setAlignment(Qt.AlignCenter)
        set_style(lbl_ico,
            "background-color: rgba(239, 68, 68, 0.14); "
            "border: 1px solid rgba(239, 68, 68, 0.28); border-radius: 8px;"
        )
        set_icon_label(lbl_ico, load_svg_icon("trash", "#F87171", 16), 16)

        lbl_title = QLabel(t("dialog.remove_book.title"))
        set_style(lbl_title, "font-size: 16px; font-weight: 700; color: #FAFAFA;")
        hdr_row.addWidget(lbl_ico)
        hdr_row.addWidget(lbl_title)
        hdr_row.addStretch()

        lbl_desc = QLabel(t("dialog.remove_book.desc", name=book_title))
        lbl_desc.setWordWrap(True)
        set_style(lbl_desc, "font-size: 13px; color: #CBD5E1; line-height: 1.4;")

        self.chk_delete_disk = QCheckBox(t("dialog.remove_book.delete_disk"))
        set_style(self.chk_delete_disk, MODERN_CHECKBOX_QSS)
        self.chk_delete_disk.toggled.connect(self._on_delete_toggled)

        self.lbl_warn = QLabel(t("dialog.remove_book.delete_warn"))
        self.lbl_warn.setWordWrap(True)
        set_style(self.lbl_warn,
            "background-color: rgba(239, 68, 68, 0.10); "
            "color: #FCA5A5; "
            "border: 1px solid rgba(239, 68, 68, 0.25); "
            "border-radius: 8px; "
            "padding: 9px 12px; "
            "font-size: 12px;"
        )
        self.lbl_warn.hide()

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch()

        btn_cancel = QPushButton(t("dialog.cancel"))
        btn_cancel.setObjectName("GhostBtn")
        btn_cancel.setCursor(QCursor(Qt.PointingHandCursor))
        btn_cancel.clicked.connect(self.reject)

        self.btn_confirm = QPushButton(t("dialog.remove_book.confirm"))
        self.btn_confirm.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_confirm.clicked.connect(self.accept)

        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(self.btn_confirm)

        layout.addLayout(hdr_row)
        layout.addWidget(lbl_desc)
        layout.addWidget(self.chk_delete_disk)
        layout.addWidget(self.lbl_warn)
        layout.addSpacing(4)
        layout.addLayout(btn_row)

        self._sync_confirm_style(False)

    def _sync_confirm_style(self, danger: bool):
        if danger:
            set_style(self.btn_confirm, """
                QPushButton {
                    background-color: #DC2626;
                    color: #FFFFFF;
                    border: none;
                    border-top: 1px solid rgba(255, 255, 255, 0.2);
                    border-radius: 8px;
                    padding: 8px 16px;
                    font-size: 13px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background-color: #EF4444;
                }
            """)
        else:
            set_style(self.btn_confirm, """
                QPushButton {
                    background-color: #2563EB;
                    color: #FFFFFF;
                    border: none;
                    border-top: 1px solid rgba(255, 255, 255, 0.2);
                    border-radius: 8px;
                    padding: 8px 16px;
                    font-size: 13px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background-color: #3B82F6;
                }
            """)

    def _on_delete_toggled(self, checked: bool):
        self.lbl_warn.setVisible(checked)
        self.btn_confirm.setText(
            t("dialog.remove_book.confirm_delete") if checked else t("dialog.remove_book.confirm")
        )
        self._sync_confirm_style(checked)
        self.adjustSize()

    @property
    def delete_from_disk(self) -> bool:
        return self.chk_delete_disk.isChecked()


class NoteDialog(QDialog):
    def __init__(self, title: str, initial_text: str = "", quote_text: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setFixedWidth(460)
        self.setObjectName("StyledDialog")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)

        lbl_title = QLabel(title)
        set_style(lbl_title, "font-size: 16px; font-weight: 700; color: #FAFAFA;")
        layout.addWidget(lbl_title)

        if quote_text:
            short_q = quote_text.strip()
            if len(short_q) > 220:
                short_q = short_q[:217] + "..."
            lbl_quote = QLabel(f"“{short_q}”")
            lbl_quote.setWordWrap(True)
            set_style(lbl_quote,
                "background-color: #090A0F; color: #94A3B8; border-left: 3px solid #3B82F6; "
                "border-radius: 6px; padding: 10px 12px; font-size: 12px; font-style: italic;"
            )
            layout.addWidget(lbl_quote)

        self.text_edit = QTextEdit()
        self.text_edit.setPlainText(initial_text)
        self.text_edit.setPlaceholderText(t("dialog.note.placeholder"))
        self.text_edit.setFixedHeight(125)
        set_style(self.text_edit, """
            QTextEdit {
                background-color: #090A0F;
                color: #F4F4F5;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 8px;
                padding: 10px;
                font-size: 13px;
            }
            QTextEdit:focus {
                border: 1px solid #3B82F6;
            }
        """)
        layout.addWidget(self.text_edit)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch()
        btn_cancel = QPushButton(t("dialog.cancel"))
        btn_cancel.setObjectName("GhostBtn")
        btn_cancel.setCursor(QCursor(Qt.PointingHandCursor))
        btn_cancel.clicked.connect(self.reject)

        btn_save = QPushButton(t("dialog.save"))
        btn_save.setObjectName("PrimaryBtn")
        btn_save.setCursor(QCursor(Qt.PointingHandCursor))
        btn_save.clicked.connect(self.accept)

        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        layout.addLayout(btn_row)

        self.text_edit.setFocus()

    @property
    def note_text(self) -> str:
        return self.text_edit.toPlainText().strip()


class SelectionToolbar(QFrame):
    listen_clicked = Signal()
    copy_clicked = Signal()
    highlight_clicked = Signal(str)
    note_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("SelectionToolbar")
        self.hide()

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(26)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(0, 0, 0, 190))
        self.setGraphicsEffect(shadow)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(6)

        self.btn_listen = QPushButton(f" {t('selection.listen')}")
        self.btn_listen.setIcon(load_svg_icon("headphones", "#60A5FA", 14))
        self.btn_listen.setObjectName("ClusterBtn")
        self.btn_listen.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_listen.clicked.connect(self.listen_clicked.emit)
        layout.addWidget(self.btn_listen)

        sep0 = QFrame()
        sep0.setObjectName("TopBarSeparator")
        sep0.setFixedSize(1, 18)
        layout.addWidget(sep0)

        self.btn_copy = QPushButton(f" {t('selection.copy')}")
        self.btn_copy.setIcon(load_svg_icon("copy", "#E4E6EB", 14))
        self.btn_copy.setObjectName("ClusterBtn")
        self.btn_copy.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_copy.clicked.connect(self.copy_clicked.emit)
        layout.addWidget(self.btn_copy)

        sep = QFrame()
        sep.setObjectName("TopBarSeparator")
        sep.setFixedSize(1, 18)
        layout.addWidget(sep)

        self.color_dots = []
        for item in HIGHLIGHT_COLORS:
            dot = QPushButton()
            dot.setFixedSize(20, 20)
            dot.setCursor(QCursor(Qt.PointingHandCursor))
            set_style(dot, f"""
                QPushButton {{
                    background-color: {item['hex']};
                    border: 2px solid rgba(255, 255, 255, 0.22);
                    border-radius: 10px;
                    padding: 0px;
                }}
                QPushButton:hover {{
                    border: 2px solid #FFFFFF;
                }}
            """)
            dot.clicked.connect(lambda checked=False, c=item["hex"]: self.highlight_clicked.emit(c))
            layout.addWidget(dot)
            self.color_dots.append((dot, item["key"]))

        sep2 = QFrame()
        sep2.setObjectName("TopBarSeparator")
        sep2.setFixedSize(1, 18)
        layout.addWidget(sep2)

        self.btn_note = QPushButton(f" {t('selection.add_note')}")
        self.btn_note.setIcon(load_svg_icon("edit", "#E4E6EB", 14))
        self.btn_note.setObjectName("ClusterBtn")
        self.btn_note.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_note.clicked.connect(self.note_clicked.emit)
        layout.addWidget(self.btn_note)

        self.retranslate_ui()

    def retranslate_ui(self):
        self.btn_listen.setText(f" {t('selection.listen')}")
        self.btn_copy.setText(f" {t('selection.copy')}")
        self.btn_note.setText(f" {t('selection.add_note')}")
        for dot, ckey in self.color_dots:
            dot.setToolTip(t("selection.highlight_tip", color=t(f"color.{ckey}")))
        self.adjustSize()


class SegmentedControl(QFrame):
    changed = Signal(str)

    def __init__(self, options):
        super().__init__()
        self.setObjectName("SegmentedControl")
        self.buttons = {}
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(3)

        for key, label in options:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setCursor(QCursor(Qt.PointingHandCursor))
            btn.setObjectName("SegmentBtn")
            btn.clicked.connect(lambda checked=False, k=key: self._select(k, emit=True))
            self.buttons[key] = btn
            layout.addWidget(btn)

    def _select(self, key, emit=False):
        for k, btn in self.buttons.items():
            btn.setChecked(k == key)
        if emit:
            self.changed.emit(key)

    def set_value(self, key):
        self._select(key, emit=False)

    def set_labels(self, labels_map: dict):
        for k, text in labels_map.items():
            if k in self.buttons:
                self.buttons[k].setText(text)


class AppearancePopover(QFrame):
    theme_changed = Signal(int, int)
    layout_changed = Signal(bool)
    cover_page_changed = Signal(bool)
    preserve_images_changed = Signal(bool)
    fit_mode_changed = Signal(str)
    zoom_step = Signal(float)

    def __init__(self, settings, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.settings = settings
        self.setObjectName("AppearancePopover")
        self.setFixedWidth(322)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(32)
        shadow.setOffset(0, 12)
        shadow.setColor(QColor(0, 0, 0, 185))
        self.setGraphicsEffect(shadow)

        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 18)
        layout.setSpacing(13)

        self.lbl_layout = QLabel(t("popover.layout"))
        self.lbl_layout.setObjectName("PopoverSectionTitle")
        self.seg_layout = SegmentedControl([
            ("single", t("popover.single")),
            ("dual", t("popover.dual"))
        ])
        self.seg_layout.set_value("dual" if self.settings.get("dual_page") else "single")
        self.seg_layout.changed.connect(lambda k: self.layout_changed.emit(k == "dual"))

        self.chk_cover_single = QCheckBox(t("popover.cover_single"))
        self.chk_cover_single.setCursor(QCursor(Qt.PointingHandCursor))
        set_style(self.chk_cover_single, MODERN_CHECKBOX_QSS)
        self.chk_cover_single.setChecked(bool(self.settings.get("dual_cover_page", True)))
        self.chk_cover_single.setVisible(bool(self.settings.get("dual_page", False)))
        self.chk_cover_single.toggled.connect(self.cover_page_changed.emit)

        self.lbl_zoom = QLabel(t("popover.scaling"))
        self.lbl_zoom.setObjectName("PopoverSectionTitle")

        fit_btn_qss = """
            QPushButton {
                background-color: #090A0F;
                color: #A1A1AA;
                border: 1px solid rgba(255, 255, 255, 0.06);
                border-radius: 8px;
                padding: 7px 10px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: rgba(255, 255, 255, 0.06);
                color: #F4F4F5;
            }
            QPushButton:checked {
                background-color: rgba(37, 99, 235, 0.18);
                color: #93C5FD;
                border: 1px solid rgba(59, 130, 246, 0.45);
            }
        """

        fit_row = QHBoxLayout()
        fit_row.setSpacing(6)
        self.btn_fit_page = QPushButton(f" {t('popover.fit_page')}")
        self.btn_fit_page.setIcon(load_svg_icon("fit-page", "#E4E6EB", 15))
        self.btn_fit_page.setCheckable(True)
        set_style(self.btn_fit_page, fit_btn_qss)
        self.btn_fit_page.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_fit_page.clicked.connect(lambda: self.fit_mode_changed.emit("fit_page"))

        self.btn_fit_width = QPushButton(f" {t('popover.fit_width')}")
        self.btn_fit_width.setIcon(load_svg_icon("fit-width", "#E4E6EB", 15))
        self.btn_fit_width.setCheckable(True)
        set_style(self.btn_fit_width, fit_btn_qss)
        self.btn_fit_width.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_fit_width.clicked.connect(lambda: self.fit_mode_changed.emit("fit_width"))

        fit_row.addWidget(self.btn_fit_page)
        fit_row.addWidget(self.btn_fit_width)

        zoom_wrap = QFrame()
        set_style(zoom_wrap,
            "background-color: #090A0F; border: 1px solid rgba(255,255,255,0.05); border-radius: 8px;"
        )
        zoom_row = QHBoxLayout(zoom_wrap)
        zoom_row.setContentsMargins(4, 3, 4, 3)
        zoom_row.setSpacing(6)

        self.btn_minus = QPushButton()
        self.btn_minus.setIcon(load_svg_icon("minus", "#E4E6EB", 15))
        self.btn_minus.setObjectName("IconToolBtn")
        self.btn_minus.setToolTip(t("popover.zoom_out"))
        self.btn_minus.setFixedSize(34, 28)
        self.btn_minus.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_minus.clicked.connect(lambda: self.zoom_step.emit(-0.05))

        self.lbl_zoom_val = QLabel("%135")
        self.lbl_zoom_val.setAlignment(Qt.AlignCenter)
        set_style(self.lbl_zoom_val, "font-weight: 700; font-size: 13px; color: #F4F4F5;")

        self.btn_plus = QPushButton()
        self.btn_plus.setIcon(load_svg_icon("plus", "#E4E6EB", 15))
        self.btn_plus.setObjectName("IconToolBtn")
        self.btn_plus.setToolTip(t("popover.zoom_in"))
        self.btn_plus.setFixedSize(34, 28)
        self.btn_plus.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_plus.clicked.connect(lambda: self.zoom_step.emit(0.05))

        zoom_row.addWidget(self.btn_minus)
        zoom_row.addWidget(self.lbl_zoom_val, 1)
        zoom_row.addWidget(self.btn_plus)

        self.lbl_themes = QLabel(t("popover.themes"))
        self.lbl_themes.setObjectName("PopoverSectionTitle")

        grid = QGridLayout()
        grid.setSpacing(8)
        self.preset_buttons = []
        for idx, preset in enumerate(READING_PRESETS):
            btn = QPushButton(f"Aa  {t('preset.' + preset['key'])}")
            btn.setCursor(QCursor(Qt.PointingHandCursor))
            btn.clicked.connect(
                lambda checked=False, fg=preset["fg"], bg=preset["bg"]: self.theme_changed.emit(fg, bg)
            )
            grid.addWidget(btn, idx // 2, idx % 2)
            self.preset_buttons.append((btn, preset))

        self.chk_preserve_images = QCheckBox(t("popover.preserve_images"))
        self.chk_preserve_images.setToolTip(t("popover.preserve_images_tip"))
        self.chk_preserve_images.setCursor(QCursor(Qt.PointingHandCursor))
        set_style(self.chk_preserve_images, MODERN_CHECKBOX_QSS)
        self.chk_preserve_images.setChecked(bool(self.settings.get("preserve_images", True)))
        self.chk_preserve_images.toggled.connect(self.preserve_images_changed.emit)

        self.lbl_custom = QLabel(t("popover.custom_colors"))
        self.lbl_custom.setObjectName("PopoverSectionTitle")

        custom_row = QHBoxLayout()
        custom_row.setSpacing(8)
        self.btn_bg_color = QPushButton(t("popover.bg_color"))
        self.btn_bg_color.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_bg_color.clicked.connect(self._pick_bg)

        self.btn_fg_color = QPushButton(t("popover.fg_color"))
        self.btn_fg_color.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_fg_color.clicked.connect(self._pick_fg)

        custom_row.addWidget(self.btn_bg_color)
        custom_row.addWidget(self.btn_fg_color)

        layout.addWidget(self.lbl_layout)
        layout.addWidget(self.seg_layout)
        layout.addWidget(self.chk_cover_single)
        layout.addWidget(self.lbl_zoom)
        layout.addLayout(fit_row)
        layout.addWidget(zoom_wrap)
        layout.addWidget(self.lbl_themes)
        layout.addLayout(grid)
        layout.addWidget(self.chk_preserve_images)
        layout.addWidget(self.lbl_custom)
        layout.addLayout(custom_row)

        self.sync_state()

    def _sync_preset_styles(self):
        cur_bg = self.settings.get("bg_color")
        cur_fg = self.settings.get("text_color")
        for btn, preset in self.preset_buttons:
            bg_hex = f"#{preset['bg']:06x}"
            fg_hex = f"#{preset['fg']:06x}"
            is_active = (cur_bg == preset["bg"] and cur_fg == preset["fg"])
            label_base = t("preset." + preset["key"])
            btn.setText(f"✓ {label_base}" if is_active else f"Aa  {label_base}")
            border_css = "2px solid #3B82F6" if is_active else "1px solid rgba(255, 255, 255, 0.14)"
            set_style(btn, f"""
                QPushButton {{
                    background-color: {bg_hex};
                    color: {fg_hex};
                    border: {border_css};
                    border-radius: 8px;
                    padding: 8px 6px;
                    font-weight: 600;
                    font-size: 12px;
                }}
                QPushButton:hover {{
                    border: 1.5px solid #60A5FA;
                }}
            """, literal_colors=(bg_hex, fg_hex))

    def retranslate_ui(self):
        self.lbl_layout.setText(t("popover.layout"))
        self.seg_layout.set_labels({"single": t("popover.single"), "dual": t("popover.dual")})
        self.chk_cover_single.setText(t("popover.cover_single"))
        self.lbl_zoom.setText(t("popover.scaling"))
        self.btn_fit_page.setText(f" {t('popover.fit_page')}")
        self.btn_fit_width.setText(f" {t('popover.fit_width')}")
        self.btn_minus.setToolTip(t("popover.zoom_out"))
        self.btn_plus.setToolTip(t("popover.zoom_in"))
        self.lbl_themes.setText(t("popover.themes"))
        self._sync_preset_styles()
        self.chk_preserve_images.setText(t("popover.preserve_images"))
        self.chk_preserve_images.setToolTip(t("popover.preserve_images_tip"))
        self.lbl_custom.setText(t("popover.custom_colors"))
        self.btn_bg_color.setText(t("popover.bg_color"))
        self.btn_fg_color.setText(t("popover.fg_color"))

    def sync_state(self):
        fit = self.settings.get("fit_mode")
        is_dual = bool(self.settings.get("dual_page", False))
        self.btn_fit_page.setChecked(fit == "fit_page")
        self.btn_fit_width.setChecked(fit == "fit_width")
        self.seg_layout.set_value("dual" if is_dual else "single")

        self.chk_cover_single.blockSignals(True)
        self.chk_cover_single.setChecked(bool(self.settings.get("dual_cover_page", True)))
        self.chk_cover_single.setVisible(is_dual)
        self.chk_cover_single.blockSignals(False)

        self.chk_preserve_images.blockSignals(True)
        self.chk_preserve_images.setChecked(bool(self.settings.get("preserve_images", True)))
        self.chk_preserve_images.blockSignals(False)

        self.lbl_zoom_val.setText(f"%{round(self.settings.get('zoom', 1.35) * 100)}")
        self._sync_preset_styles()

        bg_hex = f"#{self.settings.get('bg_color'):06x}"
        fg_hex = f"#{self.settings.get('text_color'):06x}"
        swatch_qss = """
            QPushButton {{
                background-color: #090A0F;
                color: #E4E6EB;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-left: 16px solid {swatch};
                border-radius: 8px;
                padding: 7px 10px;
                font-size: 12px;
                font-weight: 500;
                text-align: left;
            }}
            QPushButton:hover {{
                background-color: rgba(255, 255, 255, 0.05);
                border-color: rgba(59, 130, 246, 0.45);
            }}
        """
        set_style(self.btn_bg_color, swatch_qss.format(swatch=bg_hex), literal_colors=(bg_hex,))
        set_style(self.btn_fg_color, swatch_qss.format(swatch=fg_hex), literal_colors=(fg_hex,))
        if self.isVisible():
            self.adjustSize()

    def _pick_bg(self):
        cur = QColor(f"#{self.settings.get('bg_color'):06x}")
        color = QColorDialog.getColor(cur, self, t("popover.pick_bg"))
        if color.isValid():
            bg = int(color.name().lstrip("#"), 16)
            self.theme_changed.emit(self.settings.get("text_color"), bg)

    def _pick_fg(self):
        cur = QColor(f"#{self.settings.get('text_color'):06x}")
        color = QColorDialog.getColor(cur, self, t("popover.pick_fg"))
        if color.isValid():
            fg = int(color.name().lstrip("#"), 16)
            self.theme_changed.emit(fg, self.settings.get("bg_color"))
