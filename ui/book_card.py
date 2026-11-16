from PySide6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QLabel, QProgressBar,
    QGraphicsDropShadowEffect, QPushButton, QMenu
)
from PySide6.QtGui import QColor, QCursor, QPixmap
from PySide6.QtCore import Qt, Signal
from ui.components import load_svg_icon


class BookCard(QFrame):
    clicked = Signal(str)
    favorite_toggled = Signal(str)

    def __init__(self, meta: dict, cover_pixmap: QPixmap, book_state: dict, is_favorite: bool = False):
        super().__init__()
        self.meta = meta
        self.file_path = meta["file_path"]
        self.book_state = book_state
        self.is_favorite = is_favorite

        self.setObjectName("BookCard")
        self.setFixedSize(196, 330)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self._build_ui(cover_pixmap)
        self.update_state(book_state)
        self.set_favorite(is_favorite)

    def _build_ui(self, cover_pixmap: QPixmap):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 14)
        layout.setSpacing(10)

        # Kapak Alanı
        cover_box = QFrame()
        cover_box.setObjectName("CoverContainer")
        cover_box.setFixedSize(172, 232)
        cover_layout = QVBoxLayout(cover_box)
        cover_layout.setContentsMargins(0, 0, 0, 0)
        cover_layout.setSpacing(0)

        lbl_cover = QLabel()
        lbl_cover.setAlignment(Qt.AlignCenter)
        lbl_cover.setStyleSheet("background: transparent;")
        if not cover_pixmap.isNull():
            scaled = cover_pixmap.scaled(172, 228, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            lbl_cover.setPixmap(scaled)
        else:
            lbl_cover.setText("PDF")
            lbl_cover.setStyleSheet("color: #71717A; font-weight: 700; font-size: 18px;")

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(18)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 140))
        cover_box.setGraphicsEffect(shadow)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(3)
        self.progress.setObjectName("CardProgress")

        cover_layout.addWidget(lbl_cover, 1)
        cover_layout.addWidget(self.progress)

        # Sağ Üst Yüzen Favori Yıldız Butonu
        self.btn_fav = QPushButton(cover_box)
        self.btn_fav.setObjectName("CardFavBtn")
        self.btn_fav.setGeometry(138, 8, 26, 26)
        self.btn_fav.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_fav.clicked.connect(lambda: self.favorite_toggled.emit(self.file_path))
        self.btn_fav.raise_()

        # Başlık ve Alt Bilgi
        title = self.meta.get("title", "")
        lbl_title = QLabel(title)
        lbl_title.setWordWrap(True)
        lbl_title.setMaximumHeight(36)
        lbl_title.setObjectName("CardTitle")
        lbl_title.setToolTip(title)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)

        self.lbl_badge = QLabel()
        total = max(1, self.meta.get("total_pages", 1))
        lbl_pages = QLabel(f"{total} s.")
        lbl_pages.setStyleSheet("color: #71717A; font-size: 11px;")

        footer.addWidget(self.lbl_badge)
        footer.addStretch()
        footer.addWidget(lbl_pages)

        layout.addWidget(cover_box)
        layout.addWidget(lbl_title)
        layout.addStretch()
        layout.addLayout(footer)

    def set_favorite(self, is_favorite: bool):
        self.is_favorite = is_favorite
        if is_favorite:
            self.btn_fav.setIcon(load_svg_icon("star-filled", "#FBBF24", 14))
            self.btn_fav.setToolTip("Favorilerden çıkar")
        else:
            self.btn_fav.setIcon(load_svg_icon("star", "#D4D4D8", 14))
            self.btn_fav.setToolTip("Favorilere ekle")

    def update_state(self, book_state: dict):
        self.book_state = book_state
        total = max(1, self.meta.get("total_pages", 1))
        page = book_state.get("page", 0)
        percent = int(((page + 1) / total) * 100) if page > 0 else 0
        if page >= total - 1 and total > 1:
            percent = 100

        self.progress.setValue(percent)

        if percent == 100:
            self.lbl_badge.setText("Tamamlandı")
            self.lbl_badge.setStyleSheet("color: #34D399; font-weight: 600; font-size: 11px;")
        elif page > 0:
            self.lbl_badge.setText(f"%{percent} • S.{page + 1}")
            self.lbl_badge.setStyleSheet("color: #60A5FA; font-weight: 600; font-size: 11px;")
        else:
            self.lbl_badge.setText("Yeni")
            self.lbl_badge.setStyleSheet("color: #A1A1AA; font-size: 11px;")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.file_path)

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        action_text = "Favorilerden Çıkar" if self.is_favorite else "Favorilere Ekle"
        action = menu.addAction(action_text)
        chosen = menu.exec(event.globalPos())
        if chosen == action:
            self.favorite_toggled.emit(self.file_path)